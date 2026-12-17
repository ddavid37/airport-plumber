"""Audit log: append-only in the database, every question logged, governance numbers."""

import psycopg
import pytest
from fastapi.testclient import TestClient

from backend import audit
from backend.api import app
from tests.test_auth import bearer, conn, signin  # noqa: F401  (fixtures)

client = TestClient(app)


def test_every_question_is_logged_with_its_outcome(monkeypatch, signin):
    from backend import agent, limits
    seen = []
    monkeypatch.setattr(audit, "record", lambda kind, **kw: seen.append((kind, kw)))
    monkeypatch.setattr(limits, "_memory", {})
    monkeypatch.setattr(agent, "chat", lambda history: {"reply": "DFW scores 92.0.", "tool_calls": [{"name": "rank_airports", "args": {}}],
                                                       "model": "m", "tokens": 120, "trace_id": "t1"})
    client.post("/api/chat", json={"messages": [{"role": "user", "content": "Top airports?"}]}, headers=bearer("bob"))
    kind, kw = seen[-1]
    assert kind == "question" and kw["status"] == "answered" and kw["actor"] == "bob@example.com"
    assert kw["detail"]["tools"][0]["name"] == "rank_airports" and kw["detail"]["tokens"] == 120 and kw["detail"]["trace_id"] == "t1"
    client.post("/api/chat", json={"messages": [{"role": "user", "content": "Hi"}]})
    assert seen[-1][1]["actor"].startswith("visitor:") and seen[-1][1]["actor_id"] is None


def test_governance_is_admin_only(signin):
    assert client.get("/api/admin/governance", headers=bearer("bob")).status_code == 403


def test_audit_log_is_append_only(conn):  # noqa: F811
    audit.record("question", actor="a@example.com", status="answered", detail={"tokens": 5, "unverified_numbers": [], "fallbacks": []}, conn=conn)
    with pytest.raises(psycopg.errors.RaiseException):
        conn.execute("UPDATE audit_log SET status = 'x'")
    with pytest.raises(psycopg.errors.RaiseException):
        conn.execute("DELETE FROM audit_log")
    with pytest.raises(psycopg.errors.RaiseException):
        conn.execute("TRUNCATE audit_log")
    assert conn.execute("SELECT count(*) FROM audit_log").fetchone()[0] == 1


def test_governance_summary_counts(conn):  # noqa: F811
    base = {"unverified_numbers": [], "fallbacks": []}
    audit.record("question", actor="a", status="answered", detail={**base, "tokens": 100}, conn=conn)
    audit.record("question", actor="a", status="answered", detail={**base, "tokens": 50, "unverified_numbers": ["12.3"]}, conn=conn)
    audit.record("question", actor="visitor:x", status="blocked", detail=base, conn=conn)
    audit.record("question", actor="b", status="answered", detail={**base, "fallbacks": ["groq"]}, conn=conn)
    day = audit.summary(conn, 7)["per_day"][0]
    assert (day["questions"], day["answered"], day["blocked"], day["flagged"], day["fallbacks"], day["tokens"], day["people"]) == (4, 3, 1, 1, 1, 150, 3)
