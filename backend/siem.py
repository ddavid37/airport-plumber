"""Security events to Microsoft Sentinel, through the Azure Monitor Logs Ingestion API.

Each security-relevant action (a question answered, blocked, limited or failed; an MCP call or limit
hit; a denied sign-in or admin request; an admin change) becomes one row in the custom table
AirplumbSecurity_CL of the Log Analytics workspace that Sentinel runs on. The KQL detections in
security/sentinel/rules/ read that table.

Off unless the SENTINEL_* settings are set (see .env.example and docs/SECURITY_MONITORING.md).
Fails open like Prompt Shields: if Azure is slow or down, the event is printed and dropped, and the
request goes on. Visitors are the HMAC key from backend/limits.py, so no IP address leaves the app.

API: https://learn.microsoft.com/azure/azure-monitor/logs/logs-ingestion-api-overview
"""

from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any

import requests

API_VERSION = "2023-01-01"
TIMEOUT = 2  # seconds per call: a slow SIEM must not slow the site
SCOPE = "https://monitor.azure.com//.default"  # as written in the Logs Ingestion docs
DEFAULT_STREAM = "Custom-AirplumbSecurity_CL"
EXCERPT_CHARS = 200
REQUIRED = ("SENTINEL_INGEST_ENDPOINT", "SENTINEL_DCR_ID", "SENTINEL_TENANT_ID",
            "SENTINEL_CLIENT_ID", "SENTINEL_CLIENT_SECRET")

# The columns of AirplumbSecurity_CL: one source for the table, the data collection rule
# (security/sentinel/provision.py) and the rows below.
COLUMNS: dict[str, str] = {
    "TimeGenerated": "datetime", "EventType": "string", "Outcome": "string", "Actor": "string", "Source": "string",
    "Role": "string", "Tools": "dynamic", "Tokens": "int", "PromptShields": "string", "UnverifiedNumbers": "int",
    "Model": "string", "LatencyMs": "int", "QuestionExcerpt": "string", "TraceId": "string", "Path": "string",
    "Status": "int", "Detail": "dynamic",
}

_token: dict[str, Any] = {"value": None, "expires": 0.0}


def _env() -> dict[str, str]:
    from backend import agent  # same .env reading as the rest of the app; imported late to avoid a cycle
    return agent._env()


def configured(env: dict[str, str]) -> bool:
    return all(env.get(k) for k in REQUIRED)


def _access_token(env: dict[str, str]) -> str:
    """Client-credentials token for the ingestion app, cached until a minute before it expires."""
    if _token["value"] and time.time() < _token["expires"] - 60:
        return _token["value"]
    r = requests.post(f"https://login.microsoftonline.com/{env['SENTINEL_TENANT_ID']}/oauth2/v2.0/token",
                      timeout=TIMEOUT, data={"grant_type": "client_credentials", "scope": SCOPE,
                                             "client_id": env["SENTINEL_CLIENT_ID"],
                                             "client_secret": env["SENTINEL_CLIENT_SECRET"]})
    r.raise_for_status()
    body = r.json()
    _token.update(value=body["access_token"], expires=time.time() + int(body.get("expires_in", 3600)))
    return _token["value"]


def event(event_type: str, outcome: str, actor: str, source: str, **fields: Any) -> dict[str, Any]:
    """One row of AirplumbSecurity_CL. Unset columns are left out (they arrive empty)."""
    row = {"TimeGenerated": datetime.now(timezone.utc).isoformat(), "EventType": event_type,
           "Outcome": outcome, "Actor": actor, "Source": source}
    row.update({k: v for k, v in fields.items() if v is not None})
    return row


def send(*rows: dict[str, Any], env: dict[str, str] | None = None) -> bool:
    """Send rows to Sentinel. True when accepted; False when off or failed (never raises)."""
    env = env if env is not None else _env()
    if not rows or not configured(env):
        return False
    url = (f"{env['SENTINEL_INGEST_ENDPOINT'].rstrip('/')}/dataCollectionRules/{env['SENTINEL_DCR_ID']}"
           f"/streams/{env.get('SENTINEL_STREAM') or DEFAULT_STREAM}")
    try:
        r = requests.post(url, params={"api-version": API_VERSION}, json=list(rows), timeout=TIMEOUT,
                          headers={"Authorization": f"Bearer {_access_token(env)}"})
        r.raise_for_status()
        return True
    except (requests.RequestException, KeyError, ValueError) as e:
        print(f"sentinel event not sent: {type(e).__name__}: {str(e)[:200]}", flush=True)
        return False


def from_audit(kind: str, actor: str, status: str, detail: dict[str, Any], role: str | None) -> dict[str, Any]:
    """Map one audit-log entry (backend/audit.py) to a Sentinel row."""
    if kind != "question":
        return event(kind, status, actor, "admin", Role=role, Detail=detail)
    blocked = status == "blocked"
    return event("question", status, actor, "chat", Role=role,
                 Tools=[t["name"] for t in detail.get("tools") or []],
                 Tokens=int(detail.get("tokens") or 0),
                 PromptShields=detail.get("prompt_shields"),
                 UnverifiedNumbers=len(detail.get("unverified_numbers") or []),
                 Model=detail.get("model"), LatencyMs=detail.get("ms"),
                 QuestionExcerpt=(detail.get("question") or "")[:EXCERPT_CHARS],
                 TraceId=detail.get("trace_id"),
                 Detail={"error": detail.get("error"), "fallbacks": detail.get("fallbacks"),
                         "blocked_by": "prompt_shields" if blocked else None})

