"""Sign-in and roles: Supabase is mocked; the database parts run in a temporary schema (skipped without one)."""

import os
import uuid

import psycopg
import pytest
from fastapi.testclient import TestClient

from backend import accounts, auth, db
from backend.api import app

client = TestClient(app)
URL = os.environ.get("TEST_DATABASE_URL") or db.database_url()  # read before conftest clears DATABASE_URL
ALICE = {"id": str(uuid.uuid4()), "email": "Alice@Example.com", "user_metadata": {"full_name": "Alice"}}
BOB = {"id": str(uuid.uuid4()), "email": "bob@example.com", "user_metadata": {}}


@pytest.fixture
def signin(monkeypatch):
    """Sign-in on, with two known tokens."""
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_test")
    monkeypatch.setenv("ADMIN_EMAILS", "alice@example.com")
    monkeypatch.setattr(auth, "_cache", {})
    monkeypatch.setattr(auth, "fetch_supabase_user", lambda t: {"alice": ALICE, "bob": BOB}.get(t))


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def test_config_is_off_without_settings(monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    assert client.get("/api/auth/config").json()["enabled"] is False


def test_me_needs_a_valid_token(signin):
    assert client.get("/api/me").status_code == 401
    assert client.get("/api/me", headers=bearer("forged")).status_code == 401


def test_roles_come_from_the_server_not_the_browser(signin):
    me = client.get("/api/me", headers=bearer("alice")).json()
    assert me["role"] == "admin" and me["email"] == "alice@example.com" and me["questions_per_hour"] == 300
    bob = client.get("/api/me", headers={**bearer("bob"), "X-Role": "admin"}).json()
    assert bob["role"] == "analyst"


def test_admin_pages_are_admin_only(signin):
    assert client.get("/api/admin/users", headers=bearer("bob")).status_code == 403
    assert client.get("/api/admin/users").status_code == 401


def test_signed_in_users_are_limited_per_account(signin, monkeypatch):
    from backend import agent, limits
    monkeypatch.setattr(limits, "_memory", {})
    monkeypatch.setitem(limits.ROLE_QUESTIONS_PER_HOUR, "analyst", 1)
    monkeypatch.setattr(agent, "chat", lambda history: {"reply": "ok", "tool_calls": []})
    ask = {"messages": [{"role": "user", "content": "Top airports?"}]}
    assert client.post("/api/chat", json=ask, headers=bearer("bob")).status_code == 200
    assert client.post("/api/chat", json=ask, headers=bearer("bob")).status_code == 429
    assert client.post("/api/chat", json=ask).status_code == 200  # a visitor has their own counter


@pytest.fixture
def conn():
    if not URL:
        pytest.skip("No DATABASE_URL")
    try:
        c = psycopg.connect(URL, connect_timeout=2, autocommit=True)
    except psycopg.OperationalError:
        pytest.skip("Database not reachable")
    schema = f"test_{uuid.uuid4().hex[:8]}"
    c.execute(f"CREATE SCHEMA {schema}")
    c.execute(f"SET search_path TO {schema}, public")
    db.init_schema(c)
    yield c
    c.execute(f"DROP SCHEMA {schema} CASCADE")
    c.close()


def test_users_only_reach_their_own_conversations(conn):
    a = accounts.upsert_user(conn, ALICE["id"], "alice@example.com", "Alice", admin=True)
    b = accounts.upsert_user(conn, BOB["id"], "bob@example.com", None, admin=False)
    assert (a.role, b.role) == ("admin", "analyst")
    cid = accounts.save_turn(conn, b.id, None, "Rank Texas airports", "DFW first.", {"model": "m"})
    assert accounts.save_turn(conn, b.id, cid, "Why?", "Runway use.", {}) == cid
    assert accounts.save_turn(conn, a.id, cid, "Hijack", "x", {}) != cid  # not hers: starts a new one
    assert [c["title"] for c in accounts.list_conversations(conn, b.id)] == ["Rank Texas airports"]
    assert len(accounts.get_conversation(conn, b.id, cid)["messages"]) == 4
    assert accounts.get_conversation(conn, a.id, cid) is None
    assert accounts.delete_conversations(conn, a.id, cid) == 0
    assert accounts.delete_conversations(conn, b.id) == 1


def test_role_changes_and_disabled_users(conn):
    b = accounts.upsert_user(conn, BOB["id"], "bob@example.com", None, admin=False)
    assert accounts.update_user(conn, b.id, role="viewer")["after"]["role"] == "viewer"
    assert accounts.upsert_user(conn, b.id, "bob@example.com", None, admin=False).role == "viewer"  # kept on sign-in
    accounts.update_user(conn, b.id, disabled=True)
    assert accounts.upsert_user(conn, b.id, "bob@example.com", None, admin=False).disabled
    with pytest.raises(ValueError):
        accounts.update_user(conn, b.id, role="owner")
    assert accounts.update_user(conn, str(uuid.uuid4()), role="viewer") is None
