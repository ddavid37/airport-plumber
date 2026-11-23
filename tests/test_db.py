"""Round trip and rollback against PostgreSQL. Skipped when no database is reachable.

Each test works in its own throwaway schema, so the real snapshot is never touched.
"""

import copy
import json
import os
import uuid

import psycopg
import pytest

from backend import db
from backend.pipeline import build

# Read before the conftest fixture clears DATABASE_URL for the other tests.
URL = os.environ.get("TEST_DATABASE_URL") or db.database_url()
SNAPSHOT = json.loads(build.OUTPUT.read_text())


@pytest.fixture
def conn():
    if not URL:
        pytest.skip("No DATABASE_URL")
    try:
        c = psycopg.connect(URL, connect_timeout=2, autocommit=True)
    except psycopg.OperationalError:
        pytest.skip("Database not reachable")
    c.execute("SET extra_float_digits = 3")  # as db.connect does (Supabase's pooler defaults to 0)
    schema = f"test_{uuid.uuid4().hex[:8]}"
    c.execute(f"CREATE SCHEMA {schema}")
    c.execute(f"SET search_path TO {schema}, public")  # public holds the vector type
    db.init_schema(c)
    yield c
    c.execute(f"DROP SCHEMA {schema} CASCADE")
    c.close()


def small(generated_at="2026-01-01T00:00:00Z"):
    a = SNAPSHOT["airports"][0]
    return {**copy.deepcopy(SNAPSHOT), "generated_at": generated_at, "scope": [a["code"]], "airports": [copy.deepcopy(a)]}


def snapshot_count(conn):
    return conn.execute("SELECT count(*) FROM snapshots").fetchone()[0]


def test_round_trip_equals_json(conn):
    db.save_snapshot(conn, SNAPSHOT)
    # Compare serialized JSON so a changed type (True -> 1.0, 9 -> 9.0) fails too.
    assert json.dumps(db.load_current(conn), sort_keys=True) == json.dumps(SNAPSHOT, sort_keys=True)


def test_new_snapshot_becomes_the_only_current(conn):
    db.save_snapshot(conn, small("2026-01-01T00:00:00Z"))
    db.save_snapshot(conn, small("2026-02-01T00:00:00Z"))
    assert db.load_current(conn)["generated_at"] == "2026-02-01T00:00:00Z"
    assert conn.execute("SELECT count(*) FROM snapshots WHERE is_current").fetchone()[0] == 1


def test_failed_write_rolls_back_and_old_snapshot_stays_current(conn):
    old = small()
    db.save_snapshot(conn, old)
    bad = small("2026-02-01T00:00:00Z")
    next(iter(bad["airports"][0]["metrics"].values()))["unit"] = None  # NOT NULL fails after the airport rows
    with pytest.raises(psycopg.errors.NotNullViolation):
        db.save_snapshot(conn, bad)
    assert snapshot_count(conn) == 1
    assert db.load_current(conn) == old


def test_failed_checks_write_nothing(conn, monkeypatch, tmp_path):
    old = small()
    db.save_snapshot(conn, old)
    bad = small("2026-02-01T00:00:00Z")
    bad["scope"].append("ZZZ")  # in scope but missing: fails the completeness check
    monkeypatch.setattr(build, "build", lambda codes: bad)
    monkeypatch.setattr(build, "OUTPUT", tmp_path / "airports.json")
    monkeypatch.setattr(build.db, "database_url", lambda: URL)
    monkeypatch.setattr("sys.argv", ["build"])
    with pytest.raises(SystemExit, match="Data checks failed"):
        build.main()
    assert snapshot_count(conn) == 1
    assert db.load_current(conn) == old
    assert not (tmp_path / "airports.json").exists()
