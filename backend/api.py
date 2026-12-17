"""HTTP API for the frontend.

    uvicorn backend.api:app --port 8000
"""

from __future__ import annotations

import time
from typing import Literal

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from starlette.routing import Route
from pydantic import BaseModel, Field, model_validator

from backend import agent, db, guardrails, limits, mcp_server, observability, scoring, shields, tools, voice

observability.init_sentry(agent._env())
app = FastAPI(title="airport-plumber")
# MCP: the same tools for any MCP client (backend/mcp_server.py).
app.router.routes.append(Route("/api/mcp", mcp_server.MCPEndpoint(), methods=["GET", "POST", "DELETE"]))


class Message(BaseModel):
    role: Literal["user", "assistant"]
    # Previous assistant answers are our own output and can be long (tables);
    # only user messages get the tight limit.
    content: str = Field(max_length=20_000)

    @model_validator(mode="after")
    def user_message_length(self) -> "Message":
        if self.role == "user" and len(self.content) > agent.MAX_MESSAGE_CHARS:
            raise ValueError(f"Message is longer than {agent.MAX_MESSAGE_CHARS} characters")
        return self


class ChatRequest(BaseModel):
    messages: list[Message] = Field(min_length=1)
    # The app's "Focus area": 2-letter state codes the analyst works in.
    focus_states: list[str] = Field(default_factory=list, max_length=60)


def known_states(states: list[str]) -> list[str]:
    """The state codes that exist in the snapshot, upper-cased and sorted."""
    known = {a["state"] for a in tools.load_snapshot()["airports"]}
    return sorted({s.upper() for s in states if isinstance(s, str) and s.upper() in known})


def flow_facts(question: str, focus: list[str], shields_result: bool | None, out: dict, ms: int) -> dict:
    """What the deterministic steps around the model did for this answer, for the 'How this answer was made' view."""
    configured = shields.configured(agent._env())
    return {
        "prompt_shields": "not configured" if not configured else "unavailable, answered anyway" if shields_result is None
                          else "blocked" if shields_result else "passed",
        "focus_states": known_states(focus),
        "numbers_checked": guardrails.checked_numbers(out.get("reply", "")),
        "disclaimer_added": bool(agent.INVEST_QUESTION.search(question)),
        "temperature": 0,
        "max_tool_rounds": agent.MAX_TOOL_ROUNDS,
        "ms": ms,
    }


def with_focus(messages: list[dict], states: list[str]) -> list[dict]:
    """Tell the agent about the app's focus area, as a note before the last question.

    Only state codes that exist in the snapshot are kept, so the note can't carry other text.
    """
    keep = known_states(states)
    if not keep or messages[-1]["role"] != "user":
        return messages
    note = (f"[Focus area set in the app: {', '.join(keep)}. Consider only airports in these states and pass "
            f"states={keep} to tools that take a states filter, unless the question names other airports.]")
    return [*messages[:-1], {**messages[-1], "content": f"{note}\n\n{messages[-1]['content']}"}]


@app.get("/api/airports")
def get_airports(urgency: float = Query(50, ge=0), terminal: float = Query(30, ge=0), scale: float = Query(20, ge=0),
                 lead_time: float = Query(scoring.DEFAULT_LEAD_TIME, ge=1, le=15)) -> dict:
    """Map data: identity, coordinates, boardings and the score for each airport."""
    weights = {"urgency": urgency, "terminal": terminal, "scale": scale}
    if sum(weights.values()) <= 0:
        raise HTTPException(400, "Weights must not all be zero")
    snap = tools.load_snapshot()
    rows = []
    for a in snap["airports"]:
        r = scoring.score_airport(a, weights, lead_time)
        rows.append({**tools.identity(a), "lat": a["lat"], "lon": a["lon"],
                     "enplanements": a["metrics"]["enplanements_latest"]["value"],
                     "delay_pct_12m": a["metrics"]["delay_pct_12m"]["value"],
                     "load_factor_12m": a["metrics"]["load_factor_12m"]["value"],
                     "top_airline_share_12m": a["metrics"]["top_airline_share_12m"]["value"],
                     "top_airline_note": a["metrics"]["top_airline_share_12m"].get("note"),
                     **tools.score_view(r)})
    regions = {name.title(): codes for name, codes in tools.REGIONS.items() if name != "territories"}
    return {"generated_at": snap["generated_at"], "coverage": tools.coverage(), "sources": snap["sources"],
            "regions": regions, "airports": rows}


def client_ip(request: Request) -> str | None:
    """The visitor's IP: Vercel puts it first in X-Forwarded-For."""
    forwarded = request.headers.get("x-forwarded-for", "")
    return forwarded.split(",")[0].strip() or (request.client.host if request.client else None)


@app.post("/api/chat")
def post_chat(req: ChatRequest, request: Request) -> dict:
    try:
        limits.check_question(client_ip(request))
    except limits.LimitReached as e:
        raise HTTPException(429, str(e)) from e
    except Exception as e:  # the counter store is down: answer anyway rather than block everyone
        print(f"usage limits unavailable: {type(e).__name__}: {e}", flush=True)
    start = time.time()
    question = req.messages[-1].content
    attack = shields.attack_detected(question, agent._env())
    if attack:
        out = {"reply": shields.REFUSAL, "map": {}, "tool_calls": [], "model": "prompt-shields", "fallbacks": [],
               "unverified_numbers": [], "blocked_by": "prompt_shields"}
        return {**out, "flow": flow_facts(question, req.focus_states, attack, out, int((time.time() - start) * 1000))}
    try:
        out = agent.chat(with_focus([m.model_dump() for m in req.messages], req.focus_states))
    except Exception as e:  # LLM provider errors: report, don't crash
        raise HTTPException(502, f"Agent error: {e}") from e
    try:
        observability.flush(agent._env())
    except Exception as e:  # tracing must never break an answer
        print(f"langfuse flush failed: {type(e).__name__}: {e}", flush=True)
    try:
        limits.record_tokens(out.get("tokens", 0))
    except Exception as e:
        print(f"usage limits unavailable: {type(e).__name__}: {e}", flush=True)
    if out.get("unavailable"):  # no model provider could answer
        raise HTTPException(503, out["reply"])
    return {**out, "flow": flow_facts(question, req.focus_states, attack, out, int((time.time() - start) * 1000))}


@app.get("/api/health")
def get_health() -> dict:
    """For uptime checks: data loads, the database answers (if configured), a model provider is configured.
    Does not call a model, so checking it costs nothing."""
    checks: dict[str, str] = {}
    try:
        checks["data"] = f"ok ({len(tools.load_snapshot()['airports'])} airports)"
    except Exception as e:
        checks["data"] = f"error: {e}"
    if db.database_url():
        try:
            with db.connect() as conn:
                conn.execute("SELECT 1")
            checks["database"] = "ok"
        except Exception as e:
            checks["database"] = f"error: {type(e).__name__}"
    else:
        checks["database"] = "not configured (reads the JSON snapshot)"
    providers = [c.name for c in agent.configured_providers(agent._env())]
    checks["models"] = ", ".join(providers) or "error: none configured"
    if any(v.startswith("error") for v in checks.values()):
        raise HTTPException(503, checks)
    return {"status": "ok", **checks}


@app.post("/api/transcribe")
async def post_transcribe(audio: UploadFile = File(...)) -> dict:
    """Speech to text for the chat input (Groq Whisper)."""
    if not (audio.content_type or "").startswith("audio/"):
        raise HTTPException(415, "Expected an audio recording")
    data = await audio.read(voice.MAX_AUDIO_BYTES + 1)
    try:
        return {"text": voice.transcribe(data, audio.filename or "question.webm", audio.content_type)}
    except voice.VoiceError as e:
        raise HTTPException(502, str(e)) from e
