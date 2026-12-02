"""Tracing (Langfuse) and error tracking (Sentry). Each is off unless its keys are set,
in the environment or in .env:

    LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY (and LANGFUSE_BASE_URL or LANGFUSE_HOST for a region or own server)
    SENTRY_DSN

Langfuse gets one trace per answer: every model call and tool call, with tokens and timing.
Sentry gets unhandled errors, without request bodies or IPs.
"""

from __future__ import annotations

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
