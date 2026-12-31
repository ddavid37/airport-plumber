"""The kept database connection (db.with_shared) and the occasional counter cleanup (limits._cleanup_due)."""

import psycopg
import pytest

from backend import db, limits


class FakeConn:
    def __init__(self, fail: int = 0):
        self.closed, self.autocommit, self.fail, self.calls = False, False, fail, 0

    def close(self):
        self.closed = True


@pytest.fixture
def opened(monkeypatch):
    conns: list[FakeConn] = []

    def fake_connect(url=None):
        conns.append(FakeConn())
        return conns[-1]

    monkeypatch.setattr(db, "connect", fake_connect)
    monkeypatch.setattr(db, "_shared", None)
    return conns


def test_connection_is_opened_once_and_reused(opened):
    assert db.with_shared(lambda c: id(c)) == db.with_shared(lambda c: id(c))
    assert len(opened) == 1 and opened[0].autocommit


def test_dropped_connection_is_reopened_and_retried_once(opened):
    def flaky(conn):
        conn.calls += 1
        if conn is opened[0]:
            raise psycopg.OperationalError("server closed the connection")
        return "ok"

    assert db.with_shared(flaky) == "ok"
    assert len(opened) == 2 and opened[0].closed and not opened[1].closed


def test_second_failure_is_raised(opened):
    def down(conn):
        raise psycopg.OperationalError("down")

    with pytest.raises(psycopg.OperationalError):
        db.with_shared(down)
    assert len(opened) == 2 and db._shared is None


def test_other_errors_keep_the_connection(opened):
    with pytest.raises(ValueError):
        db.with_shared(lambda c: (_ for _ in ()).throw(ValueError("bad row")))
    db.with_shared(lambda c: None)
    assert len(opened) == 1


def test_counter_cleanup_runs_at_most_once_an_hour(monkeypatch):
    monkeypatch.setattr(limits, "_last_cleanup", None)
    assert limits._cleanup_due(100.0)
    assert not limits._cleanup_due(100.0 + limits.CLEANUP_SECONDS - 1)
    assert limits._cleanup_due(100.0 + limits.CLEANUP_SECONDS)
