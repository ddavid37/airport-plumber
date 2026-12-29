"""Retrieval eval: keyword vs semantic vs hybrid search over the method passages.

Each case in retrieval_cases.json is a question with the passages that answer it
(hand-labelled). For each mode it measures, over the top 4 passages:
- hit@4: the share of questions with at least one answer passage in the top 4;
- MRR@4: mean of 1/rank of the first answer passage (0 if none in the top 4);
- latency: p50 and p95 of one search call, embedding request included.
Uses the passages already in the database (DATABASE_URL) and the configured
embeddings (Azure or Ollama), so it is not part of pytest. From the repo root:
    .venv/bin/python -m evals.retrieval
Writes evals/results/<date>-retrieval.md.
"""

from __future__ import annotations

import json
import os
import statistics
import time
from datetime import date
from pathlib import Path
from typing import Any

from backend import db, rag

HERE = Path(__file__).resolve().parent
CASES = HERE / "retrieval_cases.json"
RESULTS = HERE / "results"
K = rag.TOP_K


def _norm(text: str) -> str:
    return " ".join(text.split()).casefold()


def is_answer(passage: dict[str, Any], answers: list[dict[str, str]]) -> bool:
    return any(passage["source"] == a["source"] and _norm(a["contains"]) in _norm(passage["text"]) for a in answers)


def first_rank(passages: list[dict[str, Any]], answers: list[dict[str, str]]) -> int | None:
    """1-based rank of the first answer passage, or None."""
    return next((i for i, p in enumerate(passages, start=1) if is_answer(p, answers)), None)


def summarize(ranks: list[int | None], seconds: list[float]) -> dict[str, float]:
    ms = sorted(s * 1000 for s in seconds)
    return {"n": len(ranks), "hit": sum(r is not None for r in ranks) / len(ranks),
            "mrr": sum(1 / r for r in ranks if r) / len(ranks),
            "p50_ms": statistics.median(ms), "p95_ms": ms[min(len(ms) - 1, round(0.95 * (len(ms) - 1)))]}


def check_labels(conn, cases: list[dict[str, Any]]) -> None:
    """Every label must match a loaded passage, so a typo can't pass as a miss."""
    rows = conn.execute("SELECT source, text FROM doc_chunks").fetchall()
    conn.rollback()
    loaded = [{"source": s, "text": t} for s, t in rows]
    for c in cases:
        for a in c["answers"]:
            if not any(is_answer(p, [a]) for p in loaded):
                raise SystemExit(f"Label in {c['id']} matches no loaded passage: {a}")


def run() -> tuple[dict[str, Any], list[dict[str, Any]]]:
    cases = json.loads(CASES.read_text())["cases"]
    per_case: list[dict[str, Any]] = []
    with db.connect() as conn:
        check_labels(conn, cases)
        n_passages = conn.execute("SELECT count(*) FROM doc_chunks").fetchone()[0]
        conn.rollback()
        rag.search(conn, "warm up", mode="hybrid")  # first connection and embedding call are slower
        for c in cases:
            row = {"id": c["id"], "kind": c["kind"], "q": c["q"]}
            for mode in rag.MODES:
                t0 = time.perf_counter()
                found = rag.search(conn, c["q"], k=K, mode=mode)
                row[mode] = {"rank": first_rank(found, c["answers"]), "s": time.perf_counter() - t0}
            per_case.append(row)
    summary: dict[str, Any] = {"passages": n_passages, "cases": len(cases), "k": K, "modes": {}}
    for mode in rag.MODES:
        groups = {"all": per_case, **{k: [r for r in per_case if r["kind"] == k] for k in ("exact", "mixed", "paraphrase")}}
        summary["modes"][mode] = {g: summarize([r[mode]["rank"] for r in rows], [r[mode]["s"] for r in rows])
                                  for g, rows in groups.items() if rows}
    return summary, per_case


def report(summary: dict[str, Any], per_case: list[dict[str, Any]]) -> str:
    embed = "Azure text-embedding-3-small" if rag.azure_embeddings() else f"Ollama {rag.EMBED_MODEL}"
    lines = [f"# Retrieval eval, {date.today().isoformat()}", "",
             f"{summary['cases']} hand-labelled questions, {summary['passages']} passages, top {summary['k']}. "
             f"Embeddings: {embed}. Latency is one search call, embedding request included.", "",
             "| Mode | hit@4 | MRR@4 | p50 ms | p95 ms | hit@4 exact | hit@4 mixed | hit@4 paraphrase |",
             "|------|-------|-------|--------|--------|-------------|-------------|------------------|"]
    for mode, g in summary["modes"].items():
        a = g["all"]
        kinds = " | ".join(f"{g[k]['hit']:.0%} ({g[k]['n']})" if k in g else "-" for k in ("exact", "mixed", "paraphrase"))
        lines.append(f"| {mode} | {a['hit']:.0%} | {a['mrr']:.2f} | {a['p50_ms']:.0f} | {a['p95_ms']:.0f} | {kinds} |")
    lines += ["", "Rank of the first answer passage (- = not in the top 4):", "",
              "| Case | Kind | keyword | semantic | hybrid |", "|------|------|---------|----------|--------|"]
    for r in per_case:
        lines.append(f"| {r['id']} | {r['kind']} | " + " | ".join(str(r[m]["rank"] or "-") for m in rag.MODES) + " |")
    return "\n".join(lines) + "\n"


def load_env() -> None:
    """Settings from .env for anything not already in the environment (as backend/agent.py does)."""
    env = HERE.parent / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip())


def main() -> None:
    load_env()
    summary, per_case = run()
    text = report(summary, per_case)
    RESULTS.mkdir(exist_ok=True)
    out = RESULTS / f"{date.today().isoformat()}-retrieval.md"
    out.write_text(text)
    print(text)
    print(f"Wrote {out.relative_to(HERE.parent)}")


if __name__ == "__main__":
    main()
