"""Tracing (Langfuse) and error tracking (Sentry). Each is off unless its keys are set,
in the environment or in .env:

    LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY (and LANGFUSE_BASE_URL or LANGFUSE_HOST for a region or own server)
    SENTRY_DSN

Langfuse gets one trace per answer: every model call and tool call, with tokens and timing.
Sentry gets unhandled errors, without request bodies or IPs.
"""

from __future__ import annotations

import contextvars
import os
from functools import lru_cache
from typing import Any

import sentry_sdk
from langfuse import Langfuse
from langfuse.langchain import CallbackHandler


@lru_cache(maxsize=1)
def _langfuse(public_key: str, secret_key: str, host: str | None) -> Langfuse:
    return Langfuse(public_key=public_key, secret_key=secret_key, host=host,
                    environment=os.environ.get("VERCEL_ENV", "local"))


# Who asked: set by the API for the current request, added to the Langfuse trace (user, conversation, role).
_trace_context: contextvars.ContextVar[dict[str, Any]] = contextvars.ContextVar("trace_context", default={})


def set_trace_context(user_id: str | None = None, session_id: str | None = None, tags: list[str] | None = None) -> None:
    _trace_context.set({k: v for k, v in {"langfuse_user_id": user_id, "langfuse_session_id": session_id,
                                           "langfuse_tags": tags}.items() if v})


def trace_metadata() -> dict[str, Any]:
    """Metadata keys the Langfuse LangChain handler reads (langfuse_user_id, langfuse_session_id, langfuse_tags)."""
    return dict(_trace_context.get())


def last_trace_id(callbacks: list[Any]) -> str | None:
    return next((getattr(c, "last_trace_id", None) for c in callbacks if getattr(c, "last_trace_id", None)), None)


@lru_cache(maxsize=1)
def _trace_url_prefix(public: str, secret: str, host: str | None) -> str | None:
    """The trace page URL without the id (asks Langfuse for the project once)."""
    url = _langfuse(public, secret, host).get_trace_url(trace_id="TRACE")
    return url[: -len("TRACE")] if url and url.endswith("TRACE") else None


def trace_url(env: dict[str, str], trace_id: str | None) -> str | None:
    public, secret = env.get("LANGFUSE_PUBLIC_KEY"), env.get("LANGFUSE_SECRET_KEY")
    if not (trace_id and public and secret):
        return None
    try:
        prefix = _trace_url_prefix(public, secret, env.get("LANGFUSE_BASE_URL") or env.get("LANGFUSE_HOST") or None)
    except Exception:
        return None
    return prefix and prefix + trace_id


def langfuse_callbacks(env: dict[str, str]) -> list[Any]:
    """LangChain callbacks that send this answer to Langfuse; empty when Langfuse is not configured."""
    public, secret = env.get("LANGFUSE_PUBLIC_KEY"), env.get("LANGFUSE_SECRET_KEY")
    if not (public and secret):
        return []
    _langfuse(public, secret, env.get("LANGFUSE_BASE_URL") or env.get("LANGFUSE_HOST") or None)
    return [CallbackHandler(public_key=public)]


def flush(env: dict[str, str]) -> None:
    """Send buffered traces now: a serverless function may be frozen right after it responds."""
    public, secret = env.get("LANGFUSE_PUBLIC_KEY"), env.get("LANGFUSE_SECRET_KEY")
    if public and secret:
        _langfuse(public, secret, env.get("LANGFUSE_BASE_URL") or env.get("LANGFUSE_HOST") or None).flush()


def init_sentry(env: dict[str, str]) -> bool:
    dsn = env.get("SENTRY_DSN")
    if not dsn:
        return False
    sentry_sdk.init(dsn=dsn, environment=os.environ.get("VERCEL_ENV", "local"),
                    send_default_pii=False, traces_sample_rate=0.1)
    return True
