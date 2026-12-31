"""PostgreSQL storage for the snapshot (schema: schema.sql).

save_snapshot() writes a snapshot in one transaction and only then marks it
current; load_current() returns the same dict shape as data/airports.json, so
scoring and the tools don't know where the data came from.
"""

from __future__ import annotations

import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, TypeVar

import psycopg
from psycopg.types.json import Jsonb

SCHEMA = Path(__file__).with_name("schema.sql")
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
AIRPORT_FIELDS = ["code", "name", "city", "state", "hub", "lat", "lon", "country", "iata"]
METRIC_FIELDS = ["unit", "source", "as_of", "confidence", "reason", "note"]
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
T = TypeVar("T")


def database_url() -> str | None:
    """DATABASE_URL from the environment, else from .env; None when unset or empty."""
    url = os.environ.get("DATABASE_URL")
    if url is None and ENV_FILE.exists():
        for line in ENV_FILE.read_text().splitlines():
            if line.startswith("DATABASE_URL="):
                url = line.split("=", 1)[1].strip()
    return url or None


def connect(url: str | None = None) -> psycopg.Connection:
    url = url or database_url()
    if not url:
        raise RuntimeError("DATABASE_URL is not set")
    conn = psycopg.connect(url)
    # Supabase's pooler sets extra_float_digits=0, which rounds floats on read; ask for exact values.
    conn.execute("SET extra_float_digits = 3")
    conn.commit()
    return conn


# One connection kept per server instance for the small writes made on every request (usage counters,
# audit log). Opening a new one costs a TLS handshake and a sign-in, several round trips to the database.
_shared: psycopg.Connection | None = None
_shared_lock = threading.Lock()


def with_shared(fn: Callable[[psycopg.Connection], T]) -> T:
    """Run fn on this instance's kept connection (autocommit), opening it the first time.

    psycopg connections are thread-safe, so requests on other threads can share it. If the connection
    has dropped (the pooler closes idle ones), it is reopened and fn runs once more.
    """
    global _shared
    for attempt in (1, 2):
        with _shared_lock:
            if _shared is None or _shared.closed:
                _shared = connect()
                _shared.autocommit = True
            conn = _shared
        try:
            return fn(conn)
        except (psycopg.OperationalError, psycopg.InterfaceError):
            with _shared_lock:
                if _shared is conn:
                    _shared = None
            conn.close()
            if attempt == 2:
                raise
    raise AssertionError("unreachable")


def init_schema(conn: psycopg.Connection) -> None:
    with conn.transaction():
        conn.execute(SCHEMA.read_text())


def _value_columns(value: Any) -> tuple[float | None, str | None, str | None]:
    """(value_num, value_text, value_type) for one metric value."""
    if value is None:
        return None, None, None
    if isinstance(value, bool):  # before int: bool is a subclass of int
        return float(value), None, "bool"
    if isinstance(value, int):
        return float(value), None, "int"
    if isinstance(value, float):
        return value, None, "float"
    return None, str(value), "str"


def _value(num: float | None, text: str | None, kind: str | None) -> Any:
    if kind == "bool":
        return bool(num)
    if kind == "int":
        return int(num)
    if kind == "float":
        return num
    if kind == "str":
        return text
    return None


def save_snapshot(conn: psycopg.Connection, snapshot: dict[str, Any]) -> int:
    """Write the snapshot and make it current, all in one transaction. Returns its id.

    On any error nothing is written and the previous snapshot stays current.
    """
    generated_at = datetime.strptime(snapshot["generated_at"], TIME_FORMAT).replace(tzinfo=timezone.utc)
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("INSERT INTO snapshots (generated_at, scope, sources) VALUES (%s, %s, %s) RETURNING id",
                    (generated_at, Jsonb(snapshot["scope"]), Jsonb(snapshot["sources"])))
        snapshot_id = cur.fetchone()[0]
        cur.executemany(
            f"INSERT INTO airports (snapshot_id, {', '.join(AIRPORT_FIELDS)}) VALUES (%s{', %s' * len(AIRPORT_FIELDS)})",
            [(snapshot_id, *(a.get(f) for f in AIRPORT_FIELDS)) for a in snapshot["airports"]])
        cur.executemany(
            "INSERT INTO metrics (snapshot_id, code, key, value_num, value_text, value_type, "
            f"{', '.join(METRIC_FIELDS)}) VALUES (%s, %s, %s, %s, %s, %s{', %s' * len(METRIC_FIELDS)})",
            [(snapshot_id, a["code"], key, *_value_columns(m["value"]), *(m.get(f) for f in METRIC_FIELDS))
             for a in snapshot["airports"] for key, m in a["metrics"].items()])
        cur.execute("UPDATE snapshots SET is_current = false WHERE is_current")
        cur.execute("UPDATE snapshots SET is_current = true WHERE id = %s", (snapshot_id,))
    return snapshot_id


def load_current(conn: psycopg.Connection) -> dict[str, Any]:
    """The current snapshot, in the same shape as data/airports.json."""
    row = conn.execute("SELECT id, generated_at, scope, sources FROM snapshots WHERE is_current").fetchone()
    if row is None:
        raise LookupError("No current snapshot in the database: run python -m backend.db.load_json")
    snapshot_id, generated_at, scope, sources = row
    airports = {r[0]: {**dict(zip(AIRPORT_FIELDS, r)), "metrics": {}} for r in conn.execute(
        f"SELECT {', '.join(AIRPORT_FIELDS)} FROM airports WHERE snapshot_id = %s ORDER BY code", (snapshot_id,))}
    for code, key, num, text, kind, *rest in conn.execute(
            f"SELECT code, key, value_num, value_text, value_type, {', '.join(METRIC_FIELDS)} "
            "FROM metrics WHERE snapshot_id = %s ORDER BY code, key", (snapshot_id,)):
        m: dict[str, Any] = {"value": _value(num, text, kind)}
        m.update({f: v for f, v in zip(METRIC_FIELDS, rest) if v is not None or f not in ("reason", "note")})
        airports[code]["metrics"][key] = m
    conn.rollback()  # end the read-only transaction psycopg opened
    return {"generated_at": generated_at.astimezone(timezone.utc).strftime(TIME_FORMAT),
            "scope": scope, "sources": sources, "airports": list(airports.values())}
