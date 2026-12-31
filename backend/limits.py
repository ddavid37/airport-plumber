"""Usage limits for the public chat: questions per visitor per hour, and model tokens per day.

Counters live in PostgreSQL (table usage_counters) when DATABASE_URL is set, so every serverless
instance sees the same counts; otherwise in memory (local runs and tests).
Visitors are keyed by an HMAC of their IP address, so no IP is stored.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import time
from datetime import datetime, timezone

from backend import db

QUESTIONS_PER_HOUR = int(os.environ.get("CHAT_QUESTIONS_PER_HOUR", "20"))
TOKENS_PER_DAY = int(os.environ.get("CHAT_TOKENS_PER_DAY", "2000000"))
MCP_CALLS_PER_HOUR = int(os.environ.get("MCP_CALLS_PER_HOUR", "300"))  # MCP requests: no LLM, cheap
# Signed-in users are counted by account; visitors and viewers get QUESTIONS_PER_HOUR.
ROLE_QUESTIONS_PER_HOUR = {
    "analyst": int(os.environ.get("CHAT_ANALYST_QUESTIONS_PER_HOUR", "60")),
    "admin": int(os.environ.get("CHAT_ADMIN_QUESTIONS_PER_HOUR", "300")),
}
# Must be the same on every server instance, or one visitor gets a new key per instance.
# The database URL is already a secret shared by all instances; without either, a per-process salt.
_SALT = (os.environ.get("LIMITS_SALT") or db.database_url() or secrets.token_hex(16)).encode()
_memory: dict[tuple[str, str], int] = {}
CLEANUP_SECONDS = 3600
_last_cleanup: float | None = None

class LimitReached(Exception):
    """The visitor or the site is over a limit; the message is safe to show."""


def visitor_key(ip: str | None) -> str:
    return "visitor:" + hmac.new(_SALT, (ip or "unknown").encode(), hashlib.sha256).hexdigest()[:20]


def _windows(now: datetime) -> tuple[str, str]:
    return now.strftime("%Y-%m-%dT%H"), now.strftime("%Y-%m-%d")


def _add(*updates: tuple[str, str, int]) -> list[int]:
    """Add to counters (bucket, window, amount) in one round trip; return their new values."""
    if not db.database_url():
        for bucket, window, amount in updates:
            _memory[(bucket, window)] = _memory.get((bucket, window), 0) + amount
        return [_memory[(b, w)] for b, w, _ in updates]
    def write(conn) -> list[int]:  # table: usage_counters in backend/db/schema.sql
        values = [int(conn.execute(
            "INSERT INTO usage_counters (bucket, window_, count) VALUES (%s, %s, %s) "
            "ON CONFLICT (bucket, window_) DO UPDATE SET count = usage_counters.count + EXCLUDED.count, updated = now() "
            "RETURNING count", u).fetchone()[0]) for u in updates]
        if _cleanup_due():
            conn.execute("DELETE FROM usage_counters WHERE updated < now() - interval '2 days'")
        return values
    return db.with_shared(write)


def _cleanup_due(now: float | None = None) -> bool:
    """True at most once per CLEANUP_SECONDS per instance: old counters need no deleting on every request."""
    global _last_cleanup
    now = time.monotonic() if now is None else now
    if _last_cleanup is not None and now - _last_cleanup < CLEANUP_SECONDS:
        return False
    _last_cleanup = now
    return True


def question_limit(role: str | None) -> int:
    return ROLE_QUESTIONS_PER_HOUR.get(role or "", QUESTIONS_PER_HOUR)


def check_question(ip: str | None, now: datetime | None = None, user_id: str | None = None, role: str | None = None) -> None:
    """Count one question; raise LimitReached when the visitor (or account) or the day is over its limit."""
    hour, day = _windows(now or datetime.now(timezone.utc))
    bucket = f"user:{user_id}" if user_id else visitor_key(ip)
    limit = question_limit(role if user_id else None)
    tokens_today, asked_this_hour = _add(("tokens", day, 0), (bucket, hour, 1))
    if tokens_today >= TOKENS_PER_DAY:
        raise LimitReached("The daily question budget is used up. Please try again tomorrow.")
    if asked_this_hour > limit:
        raise LimitReached(f"You have asked {limit} questions this hour. Please try again later.")


def record_tokens(tokens: int, now: datetime | None = None) -> None:
    if tokens > 0:
        _add(("tokens", _windows(now or datetime.now(timezone.utc))[1], tokens))


def check_mcp_call(ip: str | None, now: datetime | None = None) -> None:
    """Count one MCP request; raise LimitReached over MCP_CALLS_PER_HOUR for this visitor."""
    hour = _windows(now or datetime.now(timezone.utc))[0]
    if _add(("mcp:" + visitor_key(ip), hour, 1))[0] > MCP_CALLS_PER_HOUR:
        raise LimitReached(f"More than {MCP_CALLS_PER_HOUR} MCP requests this hour. Please try again later.")
