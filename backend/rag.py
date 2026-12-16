"""RAG over the method documents: what the scores mean and where they come from.

Passages from our own method docs and the public sources they cite are embedded
and stored in PostgreSQL (pgvector). The embedding model is Azure OpenAI
(text-embedding-3-small, 768 dimensions) when AZURE_OPENAI_EMBED_DEPLOYMENT is
set, so it also runs on the deployed site; otherwise local Ollama
(nomic-embed-text). Passages and questions must use the same model: reload
after switching. search() returns the closest passages with their source, for the
search_methodology tool. Passages explain the method; airport numbers still
come only from the data tools.

Load or reload the passages from the repo root (needs Ollama and DATABASE_URL):
    python -m backend.rag
(needs DATABASE_URL, and the Azure settings or a running Ollama)
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psycopg
import requests

from backend import db

ROOT = Path(__file__).resolve().parents[1]
EMBED_MODEL = "nomic-embed-text"  # local, via Ollama
EMBED_DIMENSIONS = 768  # the doc_chunks.embedding column; Azure models are asked for this size
MAX_CHARS = 1_200  # per passage: a few paragraphs
TOP_K = 4
EMBED_BATCH = 16  # passages per request, so a slow laptop stays within the timeout


@dataclass(frozen=True)
class Doc:
    source: str
    title: str
    url: str
    path: str | None = None  # a file in the repo
    pdf_url: str | None = None  # or a public PDF, downloaded once into data/raw/


GITHUB = "https://github.com/ddavid37/airport-plumber/blob/main/"
DOCS = [
    Doc("design", "DESIGN.md: architecture and scoring methodology", GITHUB + "DESIGN.md", path="DESIGN.md"),
    Doc("data", "DATA.md: data sources, assumptions and limits", GITHUB + "DATA.md", path="DATA.md"),
    Doc("iata_demand_triggers", "IATA, Demand Triggers for Airport Investments",
        "https://www.iata.org/contentassets/d1d4d535bf1c4ba695f43e9beff8294f/demand-triggers-for-airport-investments.pdf",
        pdf_url="https://www.iata.org/contentassets/d1d4d535bf1c4ba695f43e9beff8294f/demand-triggers-for-airport-investments.pdf"),
]


def _ollama_url() -> str:
    return (os.environ.get("OLLAMA_BASE_URL") or "http://localhost:11434").rstrip("/")


def azure_embeddings() -> tuple[str, str, str] | None:
    """(base URL, key, deployment) when Azure embeddings are configured, else None (use Ollama)."""
    deployment = os.environ.get("AZURE_OPENAI_EMBED_DEPLOYMENT", "").strip()
    endpoint = os.environ.get("AZURE_OPENAI_ENDPOINT", "").strip()
    key = os.environ.get("AZURE_OPENAI_API_KEY", "").strip()
    if not (deployment and endpoint and key):
        return None
    base = endpoint.rstrip("/")
    if not base.endswith("/openai/v1"):
        base += "/openai/v1"
    return base, key, deployment


def embed(texts: list[str], kind: str) -> list[list[float]]:
    """One EMBED_DIMENSIONS-long vector per text. kind is "document" or "query" (Ollama's nomic task prefixes)."""
    azure = azure_embeddings()
    out: list[list[float]] = []
    for i in range(0, len(texts), EMBED_BATCH):
        batch = texts[i:i + EMBED_BATCH]
        if azure:
            base, key, deployment = azure
            r = requests.post(f"{base}/embeddings", timeout=60, headers={"api-key": key}, json={
                "model": deployment, "input": batch, "dimensions": EMBED_DIMENSIONS})
            r.raise_for_status()
            out += [d["embedding"] for d in sorted(r.json()["data"], key=lambda d: d["index"])]
        else:
            r = requests.post(f"{_ollama_url()}/api/embed", timeout=300, json={
                "model": EMBED_MODEL, "input": [f"search_{kind}: {t}" for t in batch]})
            r.raise_for_status()
            out += r.json()["embeddings"]
    return out


def chunk_markdown(text: str) -> list[tuple[str, str]]:
    """(section heading, passage) pairs: split at headings, then at paragraphs up to MAX_CHARS."""
    out: list[tuple[str, str]] = []
    for part in re.split(r"\n(?=#{1,3} )", text):
        lines = part.strip().splitlines()
        if not lines:
            continue
        heading = lines[0].lstrip("#").strip() if lines[0].startswith("#") else ""
        current = ""
        for para in re.split(r"\n\s*\n", part.strip()):
            if current and len(current) + len(para) > MAX_CHARS:
                out.append((heading, current.strip()))
                current = ""
            current += para + "\n\n"
        if current.strip() and current.strip() != lines[0].strip():
            out.append((heading, current.strip()))
    return out


def _pdf_text(url: str, name: str) -> str:
    from pypdf import PdfReader  # only needed when loading (requirements-dev.txt)

    from backend.pipeline import sources

    reader = PdfReader(sources.download(url, name))
    text = "\n\n".join(p.extract_text() or "" for p in reader.pages)
    return re.sub(r"[ \t]+\n", "\n", text)


def passages(doc: Doc) -> list[tuple[str, str]]:
    if doc.path:
        return chunk_markdown((ROOT / doc.path).read_text())
    text = _pdf_text(doc.pdf_url or doc.url, f"{doc.source}.pdf")
    # PDFs have no Markdown headings: fixed-size passages, cut at line ends.
    out, current = [], ""
    for line in text.splitlines():
        if len(current) + len(line) > MAX_CHARS:
            out.append(("", current.strip()))
            current = ""
        current += line + "\n"
    if current.strip():
        out.append(("", current.strip()))
    return out


def _vector(values: list[float]) -> str:
    return "[" + ",".join(f"{v:.6f}" for v in values) + "]"


def load(conn: psycopg.Connection, docs: list[Doc] = DOCS) -> int:
    """Replace all passages in one transaction. Returns how many were stored."""
    rows = [(d, section, text) for d in docs for section, text in passages(d)]
    vectors = embed([text for _, _, text in rows], "document")
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("DELETE FROM doc_chunks")
        cur.executemany(
            "INSERT INTO doc_chunks (source, title, url, section, text, embedding) VALUES (%s, %s, %s, %s, %s, %s::vector)",
            [(d.source, d.title, d.url, section, text, _vector(v)) for (d, section, text), v in zip(rows, vectors)])
    return len(rows)


def search(conn: psycopg.Connection, query: str, k: int = TOP_K) -> list[dict[str, Any]]:
    """The k passages closest to the query (cosine similarity), with their source."""
    (q,) = embed([query], "query")
    rows = conn.execute(
        "SELECT source, title, url, section, text, 1 - (embedding <=> %s::vector) AS similarity "
        "FROM doc_chunks ORDER BY embedding <=> %s::vector LIMIT %s", (_vector(q), _vector(q), k)).fetchall()
    conn.rollback()
    return [{"source": s, "title": t, "url": u, "section": sec, "text": txt, "similarity": round(sim, 3)}
            for s, t, u, sec, txt, sim in rows]


def main() -> None:
    with db.connect() as conn:
        db.init_schema(conn)
        print(f"Stored {load(conn)} passages from {len(DOCS)} documents")


if __name__ == "__main__":
    main()
