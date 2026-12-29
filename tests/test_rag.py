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


class FakeResponse:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


AZURE = {"AZURE_OPENAI_EMBED_DEPLOYMENT": "text-embedding-3-small",
         "AZURE_OPENAI_ENDPOINT": "https://example.openai.azure.com/", "AZURE_OPENAI_API_KEY": "test-key"}


def test_embed_uses_azure_when_configured(monkeypatch):
    for k, v in AZURE.items():
        monkeypatch.setenv(k, v)
    calls = []

    def post(url, **kw):
        calls.append((url, kw))
        n = len(kw["json"]["input"])
        return FakeResponse({"data": [{"index": i, "embedding": [float(i)] * 768} for i in reversed(range(n))]})

    monkeypatch.setattr(rag.requests, "post", post)
    vectors = rag.embed(["a", "b"], "query")
    url, kw = calls[0]
    assert url == "https://example.openai.azure.com/openai/v1/embeddings"
    assert kw["json"]["model"] == "text-embedding-3-small" and kw["json"]["dimensions"] == 768
    assert kw["json"]["input"] == ["a", "b"]  # no Ollama task prefix
    assert [v[0] for v in vectors] == [0.0, 1.0]  # back in input order


def test_embed_falls_back_to_ollama(monkeypatch):
    monkeypatch.delenv("AZURE_OPENAI_EMBED_DEPLOYMENT", raising=False)
    calls = []
    monkeypatch.setattr(rag.requests, "post", lambda url, **kw: calls.append((url, kw)) or FakeResponse(
        {"embeddings": [[0.0] * 768]}))
    rag.embed(["a"], "query")
    assert calls[0][0].endswith("/api/embed") and calls[0][1]["json"]["input"] == ["search_query: a"]


def test_method_search_is_offered_on_vercel_with_azure_embeddings(monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    monkeypatch.setattr(tools.db, "database_url", lambda: "postgresql://example")
    names = lambda: [t["function"]["name"] for t in tools.tool_schemas()]  # noqa: E731
    monkeypatch.delenv("AZURE_OPENAI_EMBED_DEPLOYMENT", raising=False)
    assert "search_methodology" not in names()
    for k, v in AZURE.items():
        monkeypatch.setenv(k, v)
    assert "search_methodology" in names()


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


def test_rrf_rewards_passages_both_lists_agree_on():
    # a is 2nd in both lists, b is 1st in one only, c is 1st in the other only.
    fused = rag.rrf([["b", "a"], ["c", "a"]], k=60)
    assert fused[0] == ("a", pytest.approx(2 / 62))
    assert {key for key, _ in fused[1:]} == {"b", "c"}
    assert rag.rrf([[], []]) == []


def test_rrf_keeps_a_passage_found_by_one_list_only():
    fused = dict(rag.rrf([["x"], []], k=60))
    assert fused == {"x": pytest.approx(1 / 61)}


def test_search_rejects_an_unknown_mode():
    with pytest.raises(ValueError):
        rag.search(None, "capacity", mode="magic")


def _load_two(conn, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(rag, "embed", fake_embed)
    monkeypatch.setattr(rag, "ROOT", tmp_path)
    (tmp_path / "doc.md").write_text("# Runway capacity\n\nRunway capacity from the runway layout.\n\n"
                                     "# Forecast\n\nThe TAF forecast gives growth.")
    rag.load(conn, [rag.Doc("doc", "Doc", "https://example.org/doc", path="doc.md")])


def test_keyword_search_finds_an_exact_acronym(conn, monkeypatch, tmp_path):  # noqa: F811
    _load_two(conn, monkeypatch, tmp_path)
    # "come" is in no passage: words are ORed, so one matching word is enough.
    hits = rag.search(conn, "Where does TAF come from?", k=2, mode="keyword")
    assert [h["section"] for h in hits] == ["Forecast"]  # only the passage with the word
    assert rag.search(conn, "the of and", k=2, mode="keyword") == []  # stop words only
    assert hits[0]["found_by"] == ["keyword"] and hits[0]["url"] == "https://example.org/doc"


def test_hybrid_merges_both_and_says_who_found_each(conn, monkeypatch, tmp_path):  # noqa: F811
    _load_two(conn, monkeypatch, tmp_path)
    hits = rag.search(conn, "runway capacity", k=2)  # hybrid is the default
    assert hits[0]["section"] == "Runway capacity"
    assert hits[0]["found_by"] == ["keyword", "semantic"]
    assert all("score" in h for h in hits)
