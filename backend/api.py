"""HTTP API for the frontend.

    uvicorn backend.api:app --port 8000
"""

from __future__ import annotations

import time
import uuid
from typing import Literal

from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, UploadFile
from starlette.routing import Route
from pydantic import BaseModel, Field, model_validator

from backend import accounts, agent, audit, auth, db, guardrails, limits, mcp_server, observability, scoring, shields, tools, voice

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
    # Signed-in analysts: the saved conversation this question continues (a new one when empty).
    conversation_id: str | None = Field(default=None, max_length=36)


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
    user = auth.current_user(request)
    who = {"actor": user.email if user else limits.visitor_key(client_ip(request)),
           "actor_id": user and user.id, "role": user.role if user else None}
    question = req.messages[-1].content
    conversation_id = valid_id(req.conversation_id)

    def log(status: str, out: dict | None = None, error: str | None = None) -> None:
        audit.record("question", status=status, detail=audit.question_detail(question, out, known_states(req.focus_states),
                                                                             (out or {}).get("conversation_id") or conversation_id, error), **who)

    try:
        limits.check_question(client_ip(request), user_id=user and user.id, role=user and user.role)
    except limits.LimitReached as e:
        log("limited", error=str(e))
        raise HTTPException(429, str(e)) from e
    except Exception as e:  # the counter store is down: answer anyway rather than block everyone
        print(f"usage limits unavailable: {type(e).__name__}: {e}", flush=True)
    start = time.time()
    attack = shields.attack_detected(question, agent._env())
    if attack:
        out = {"reply": shields.REFUSAL, "map": {}, "tool_calls": [], "model": "prompt-shields", "fallbacks": [],
               "unverified_numbers": [], "blocked_by": "prompt_shields"}
        out["flow"] = flow_facts(question, req.focus_states, attack, out, int((time.time() - start) * 1000))
        log("blocked", out)
        return out
    observability.set_trace_context(user_id=user and user.id, session_id=conversation_id,
                                    tags=[f"role:{user.role}" if user else "visitor"])
    try:
        out = agent.chat(with_focus([m.model_dump() for m in req.messages], req.focus_states))
    except Exception as e:  # LLM provider errors: report, don't crash
        log("error", error=f"{type(e).__name__}: {e}")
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
        log("error", out, error=out["reply"])
        raise HTTPException(503, out["reply"])
    out = {**out, "flow": flow_facts(question, req.focus_states, attack, out, int((time.time() - start) * 1000))}
    if user and user.can_save() and db.database_url():
        try:
            with db.connect() as conn:
                out["conversation_id"] = accounts.save_turn(conn, user.id, conversation_id, question, out["reply"], {
                    k: out.get(k) for k in ("tool_calls", "model", "fallbacks", "unverified_numbers", "flow", "map")})
        except Exception as e:  # saving history must never lose the answer
            print(f"history not saved: {type(e).__name__}: {e}", flush=True)
    log("answered", out)
    return out


def valid_id(value: str | None) -> str | None:
    """A UUID string, or None for anything else (so bad ids never reach SQL)."""
    try:
        return str(uuid.UUID(value)) if value else None
    except ValueError:
        return None


def history_db():
    if not db.database_url():
        raise HTTPException(503, "Saved research needs the database")
    return db.connect()


@app.get("/api/auth/config")
def get_auth_config() -> dict:
    """Public sign-in settings for the browser (the Supabase URL and publishable key are public values)."""
    url, key = auth.settings()
    return {"enabled": auth.enabled(), "supabase_url": url, "publishable_key": key}


@app.get("/api/me")
def get_me(user: accounts.User = Depends(auth.require_user)) -> dict:
    return {**user.as_dict(), "questions_per_hour": limits.question_limit(user.role), "can_save": user.can_save()}


@app.get("/api/conversations")
def get_conversations(user: accounts.User = Depends(auth.require_user)) -> dict:
    with history_db() as conn:
        return {"conversations": accounts.list_conversations(conn, user.id)}


@app.get("/api/conversations/{cid}")
def get_conversation(cid: str, user: accounts.User = Depends(auth.require_user)) -> dict:
    with history_db() as conn:
        found = valid_id(cid) and accounts.get_conversation(conn, user.id, valid_id(cid))
    if not found:
        raise HTTPException(404, "Conversation not found")
    return found


@app.delete("/api/conversations/{cid}")
def delete_conversation(cid: str, user: accounts.User = Depends(auth.require_user)) -> dict:
    if not valid_id(cid):
        raise HTTPException(404, "Conversation not found")
    with history_db() as conn:
        return {"deleted": accounts.delete_conversations(conn, user.id, valid_id(cid))}


@app.delete("/api/conversations")
def delete_all_conversations(user: accounts.User = Depends(auth.require_user)) -> dict:
    with history_db() as conn:
        return {"deleted": accounts.delete_conversations(conn, user.id)}


class UserUpdate(BaseModel):
    role: Literal["viewer", "analyst", "admin"] | None = None
    disabled: bool | None = None


@app.get("/api/admin/users")
def get_admin_users(admin: accounts.User = Depends(auth.require_admin)) -> dict:
    with history_db() as conn:
        return {"users": accounts.list_users(conn)}


@app.patch("/api/admin/users/{uid}")
def patch_admin_user(uid: str, change: UserUpdate, admin: accounts.User = Depends(auth.require_admin)) -> dict:
    if valid_id(uid) == admin.id and (change.disabled or (change.role and change.role != "admin")):
        raise HTTPException(400, "You can't remove your own admin access")
    with history_db() as conn:
        result = valid_id(uid) and accounts.update_user(conn, valid_id(uid), change.role, change.disabled)
        if result:
            audit.record("admin.update_user", actor=admin.email, actor_id=admin.id, role=admin.role, status="ok",
                         detail={"user_id": valid_id(uid), **result}, conn=conn)
    if not result:
        raise HTTPException(404, "User not found")
    return result


@app.get("/api/admin/governance")
def get_governance(days: int = Query(14, ge=1, le=90), admin: accounts.User = Depends(auth.require_admin)) -> dict:
    """Questions, tokens, blocked attempts, flagged answers and fallbacks per day, from the audit log."""
    with history_db() as conn:
        out = audit.summary(conn, days)
    env = agent._env()
    for e in out["recent"]:
        e["trace_url"] = observability.trace_url(env, (e["detail"] or {}).get("trace_id"))
    return out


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
