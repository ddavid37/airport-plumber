"""Audit log and governance numbers (table audit_log in backend/db/schema.sql).

record() never raises: an audit write that fails is printed, and the answer still goes out.
Each entry is also sent to Microsoft Sentinel when it is configured (backend/siem.py).
summary() is plain SQL over the log, for the admin Governance page.
"""

from __future__ import annotations

from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from backend import db, siem

QUESTION_CHARS = 500


def record(kind: str, actor: str, status: str, detail: dict[str, Any], actor_id: str | None = None,
           role: str | None = None, conn: psycopg.Connection | None = None) -> None:
    try:
        siem.send(siem.from_audit(kind, actor, status, detail, role))
    except Exception as e:  # a malformed entry must not stop the audit write
        print(f"sentinel event not built: {type(e).__name__}: {e}", flush=True)
    if conn is None and not db.database_url():
        return
    try:
        if conn is not None:
            _insert(conn, kind, actor, status, detail, actor_id, role)
        else:  # this instance's kept connection: no new connection per question
            db.with_shared(lambda c: _insert(c, kind, actor, status, detail, actor_id, role))
    except Exception as e:
        print(f"audit log not written: {type(e).__name__}: {e}", flush=True)


def _insert(conn, kind, actor, status, detail, actor_id, role) -> None:
    conn.execute("INSERT INTO audit_log (kind, actor_id, actor, role, status, detail) VALUES (%s, %s, %s, %s, %s, %s)",
                 (kind, actor_id, actor, role, status, Jsonb(detail)))
    conn.commit()


def question_detail(question: str, out: dict[str, Any] | None, focus: list[str], conversation_id: str | None,
                    error: str | None = None) -> dict[str, Any]:
    """What to keep about one question: enough to review it, not the whole answer."""
    out = out or {}
    flow = out.get("flow") or {}
    return {
        "question": question[:QUESTION_CHARS],
        "model": out.get("model"),
        "fallbacks": [f.get("provider") for f in out.get("fallbacks") or []],
        "tools": [{"name": t["name"], "args": t["args"], "error": t.get("error")} for t in out.get("tool_calls") or []],
        "tokens": out.get("tokens", 0),
        "ms": flow.get("ms"),
        "prompt_shields": flow.get("prompt_shields"),
        "numbers_checked": flow.get("numbers_checked"),
        "unverified_numbers": out.get("unverified_numbers") or [],
        "focus_states": focus,
        "conversation_id": conversation_id,
        "trace_id": out.get("trace_id"),
        "error": error,
    }


def summary(conn: psycopg.Connection, days: int = 14) -> dict[str, Any]:
    """Per-day counts, top users and the latest events, for the last `days` days."""
    since = f"now() - interval '{int(days)} days'"
    per_day = conn.execute(f"""
        SELECT to_char(date_trunc('day', at), 'YYYY-MM-DD') AS day,
               count(*) FILTER (WHERE kind = 'question'),
               count(*) FILTER (WHERE status = 'answered'),
               count(*) FILTER (WHERE status = 'blocked'),
               count(*) FILTER (WHERE status = 'limited'),
               count(*) FILTER (WHERE status = 'error'),
               count(*) FILTER (WHERE jsonb_array_length(detail -> 'unverified_numbers') > 0),
               count(*) FILTER (WHERE jsonb_array_length(detail -> 'fallbacks') > 0),
               coalesce(sum((detail ->> 'tokens')::bigint), 0),
               count(DISTINCT actor)
        FROM audit_log WHERE kind = 'question' AND at > {since}
        GROUP BY 1 ORDER BY 1""").fetchall()
    keys = ["day", "questions", "answered", "blocked", "limited", "errors", "flagged", "fallbacks", "tokens", "people"]
    top = conn.execute(f"""
        SELECT actor, max(role), count(*), coalesce(sum((detail ->> 'tokens')::bigint), 0), max(at)
        FROM audit_log WHERE kind = 'question' AND at > {since}
        GROUP BY actor ORDER BY 3 DESC LIMIT 10""").fetchall()
    recent = conn.execute(f"""
        SELECT at, kind, actor, role, status, detail FROM audit_log WHERE at > {since}
        ORDER BY at DESC LIMIT 50""").fetchall()
    return {
        "days": days,
        "per_day": [dict(zip(keys, r)) for r in per_day],
        "top_users": [{"actor": r[0], "role": r[1], "questions": r[2], "tokens": r[3], "last": r[4].isoformat()} for r in top],
        "recent": [{"at": r[0].isoformat(), "kind": r[1], "actor": r[2], "role": r[3], "status": r[4], "detail": r[5]} for r in recent],
    }
