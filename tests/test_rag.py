"""RAG: chunking, the method-search tool, and search against PostgreSQL (fake embeddings)."""

import pytest

from backend import rag, tools
from tests.test_db import conn  # noqa: F401  (throwaway-schema fixture; skips without a DB)


def test_chunks_follow_headings_and_size():
    text = "# Title\n\nIntro.\n\n## Capacity\n\n" + "\n\n".join(["word " * 100] * 5) + "\n\n## Demand\n\nTAF forecast."
    chunks = rag.chunk_markdown(text)
    assert {h for h, _ in chunks} == {"Title", "Capacity", "Demand"}
    assert all(len(t) <= rag.MAX_CHARS + 600 for _, t in chunks)
    assert sum(h == "Capacity" for h, _ in chunks) > 1  # long section split at paragraphs


def test_method_search_is_offered_only_with_a_database():
    assert "search_methodology" not in [t["function"]["name"] for t in tools.tool_schemas()]
    assert "needs the database" in tools.call_tool("search_methodology", {"query": "capacity"})["error"]


def fake_embed(texts, kind):
    """Deterministic 768-d vectors: one dimension per keyword, so similar words match."""
    words = ["capacity", "runway", "forecast", "iata", "trigger"]
    out = []
    for t in texts:
        v = [0.0] * 768
        for i, w in enumerate(words):
            v[i] = float(t.lower().count(w))
        v[767] = 0.01  # never all zero
        out.append(v)
    return out


def test_load_and_search_return_the_closest_passage(conn, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(rag, "embed", fake_embed)
    monkeypatch.setattr(rag, "ROOT", tmp_path)
    (tmp_path / "doc.md").write_text("# Runway capacity\n\nRunway capacity from the runway layout.\n\n"
                                     "# Forecast\n\nThe TAF forecast gives growth.")
    doc = rag.Doc("doc", "Doc", "https://example.org/doc", path="doc.md")
    assert rag.load(conn, [doc]) == 2
    assert rag.load(conn, [doc]) == 2  # reload replaces, not appends
    hits = rag.search(conn, "how is runway capacity estimated?", k=1)
    assert hits[0]["section"] == "Runway capacity" and hits[0]["url"] == "https://example.org/doc"
    assert conn.execute("SELECT count(*) FROM doc_chunks").fetchone()[0] == 2
