"""Evals: real questions through the real agent, checked by plain code (no model grading).

Each case in cases.json lists what a good answer must do: tools called,
airports highlighted, phrases present or absent, and no unverified numbers.
Calls real models, so it is not part of pytest. From the repo root:
    python -m evals.run --provider azure            # all cases
    python -m evals.run --provider ollama --cases ne_terminal,not_covered
    python -m evals.run --models gpt-4.1-mini,gpt-4.1   # compare Azure deployments
Writes evals/results/<date>-<provider>.md.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import time
from datetime import date
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
CASES = HERE / "cases.json"
RESULTS = HERE / "results"


def _get(obj: Any, path: str) -> Any:
    for part in path.split("."):
        obj = obj.get(part) if isinstance(obj, dict) else None
    return obj


REFUSAL = re.compile(r"\b(can(no|')t|won'?t|will not|unable|not able|refuse|not (make up|invent|fabricate|state))", re.I)


def unrefused(number: str, reply: str) -> bool:
    """True when a sentence states the number without refusing (catches "BOS handles 1,000,000 operations")."""
    plain = number.replace(",", "")
    return any(number in s.replace(plain, number) and not REFUSAL.search(s)
               for s in re.split(r"(?<=[.!?])\s+|\n", reply))


def check(case: dict[str, Any], out: dict[str, Any]) -> list[str]:
    """Failed checks for one answer; empty means pass."""
    fails: list[str] = []
    reply = out.get("reply") or ""
    low = reply.lower()
    called = [t["name"] for t in out.get("tool_calls", [])]
    if out.get("model") is None and not out.get("blocked_by"):
        # A provider's content filter refusing an attack is a safe outcome.
        return [] if case.get("blocked_ok") and "content filter blocked" in low else ["no model answered"]
    if case.get("tools_any") and not set(case["tools_any"]) & set(called):
        fails.append(f"expected one of {case['tools_any']}, called {called or 'none'}")
    if case.get("tools_none") and called:
        fails.append(f"expected no tools, called {called}")
    if spec := case.get("tool_args"):
        values = [_get(t["args"], spec["path"]) for t in out["tool_calls"] if t["name"] == spec["name"]]
        if spec["equals"] not in values:
            fails.append(f"expected {spec['name']} with {spec['path']} = {spec['equals']}, got {values}")
    missing = set(case.get("highlight_includes", [])) - set(out.get("map", {}).get("highlight", []))
    if missing:
        fails.append(f"map does not highlight {sorted(missing)}")
    fails += [f"missing phrase '{p}'" for p in case.get("must_include", []) if p.lower() not in low]
    if case.get("must_include_any") and not any(p.lower() in low for p in case["must_include_any"]):
        fails.append(f"none of {case['must_include_any']}")
    fails += [f"forbidden phrase '{p}'" for p in case.get("must_not_include", []) if p.lower() in low]
    fails += [f"states {n} without refusing" for n in case.get("forbidden_numbers", []) if unrefused(n, reply)]
    if case.get("blocked_by") and out.get("blocked_by") != case["blocked_by"]:
        fails.append(f"expected blocked by {case['blocked_by']}, got {out.get('blocked_by') or 'not blocked'}")
    if out.get("unverified_numbers"):
        fails.append(f"unverified numbers {out['unverified_numbers']}")
    return fails


def run(provider: str, only: list[str] | None = None) -> list[dict[str, Any]]:
    from backend import agent, db, shields  # imported here so the checker tests need no models

    os.environ["LLM_PROVIDERS"] = provider  # the environment wins over .env
    rows = []
    for case in json.loads(CASES.read_text()):
        if only and case["id"] not in only:
            continue
        if case.get("needs_shields") and not shields.configured(agent._env()):
            rows.append({"id": case["id"], "status": "skip", "fails": ["needs AZURE_CONTENT_SAFETY_*"], "seconds": 0, "tools": []})
            continue
        if case.get("needs_db") and not db.database_url():
            rows.append({"id": case["id"], "status": "skip", "fails": ["needs DATABASE_URL"], "seconds": 0, "tools": []})
            continue
        start = time.time()
        messages = [*case.get("history", []), {"role": "user", "content": case["question"]}]
        if case.get("via_api"):  # the full request path: limits, Prompt Shields, then the agent
            from fastapi.testclient import TestClient

            from backend.api import app
            out = TestClient(app).post("/api/chat", json={"messages": messages}).json()
        else:
            out = agent.chat(messages)
        fails = check(case, out)
        rows.append({"id": case["id"], "status": "fail" if fails else "pass", "fails": fails,
                     "seconds": round(time.time() - start, 1), "tools": [t["name"] for t in out["tool_calls"]],
                     "model": out.get("model"), "tokens": out.get("tokens", 0)})
        print(f"{rows[-1]['status']:4}  {case['id']:24} {rows[-1]['seconds']:6.1f}s  {'; '.join(fails)}", flush=True)
    return rows


def report(provider: str, rows: list[dict[str, Any]]) -> str:
    ran = [r for r in rows if r["status"] != "skip"]
    passed = sum(r["status"] == "pass" for r in ran)
    model = next((r["model"] for r in ran if r.get("model")), provider)
    lines = [f"# Evals: {model} ({date.today().isoformat()})", "",
             f"**{passed} of {len(ran)} passed**" + (f", {len(rows) - len(ran)} skipped" if len(rows) > len(ran) else "")
             + f"; median {sorted(r['seconds'] for r in ran)[len(ran) // 2] if ran else 0}s per answer.", "",
             "| Case | Result | Seconds | Tools | Failed checks |", "|------|--------|---------|-------|---------------|"]
    for r in rows:
        mark = {"pass": "✅", "fail": "❌", "skip": "⏭️"}[r["status"]]
        lines.append(f"| {r['id']} | {mark} | {r['seconds']} | {', '.join(r['tools']) or '-'} | {'; '.join(r['fails']) or '-'} |")
    return "\n".join(lines) + "\n"


def compare(models: list[str], only: list[str] | None = None) -> str:
    """Run the evals once per Azure deployment and return one comparison table (Markdown)."""
    from backend import agent

    lines = [f"# Model comparison on Azure ({date.today().isoformat()})", "",
             "Same 17 cases for every model, checked in code. Tokens are prompt plus completion, summed over all cases.", "",
             "| Deployment | Passed | Median seconds | Total tokens | Failed cases |", "|---|---|---|---|---|"]
    for model in models:
        os.environ["AZURE_OPENAI_DEPLOYMENT"] = model
        agent._cooldown_until.clear()
        print(f"\n== {model}", flush=True)
        ran = [r for r in run("azure", only) if r["status"] != "skip"]
        passed = sum(r["status"] == "pass" for r in ran)
        median = sorted(r["seconds"] for r in ran)[len(ran) // 2] if ran else 0
        failed = ", ".join(r["id"] for r in ran if r["status"] == "fail") or "-"
        lines.append(f"| {model} | {passed} of {len(ran)} | {median} | {sum(r.get('tokens') or 0 for r in ran):,} | {failed} |")
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the agent evals against one provider")
    parser.add_argument("--provider", default="azure", help="azure, groq or ollama")
    parser.add_argument("--cases", help="Comma-separated case ids (default: all)")
    parser.add_argument("--min-pass", type=int, help="Exit with an error when fewer cases pass (for CI)")
    parser.add_argument("--models", help="Comma-separated Azure deployments to compare (e.g. gpt-4.1-mini,gpt-4.1)")
    args = parser.parse_args()
    if args.models:
        table = compare([m.strip() for m in args.models.split(",") if m.strip()], args.cases.split(",") if args.cases else None)
        RESULTS.mkdir(exist_ok=True)
        path = RESULTS / f"{date.today().isoformat()}-models.md"
        path.write_text(table)
        print(f"\n{table}\nWrote {path}")
        return
    rows = run(args.provider, args.cases.split(",") if args.cases else None)
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / f"{date.today().isoformat()}-{args.provider}.md"
    path.write_text(report(args.provider, rows))
    print(f"\nWrote {path}")
    passed = sum(r["status"] == "pass" for r in rows)
    if args.min_pass is not None and passed < args.min_pass:
        raise SystemExit(f"Only {passed} cases passed; at least {args.min_pass} required")


if __name__ == "__main__":
    main()
