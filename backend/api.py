"""HTTP API for the frontend.

    uvicorn backend.api:app --port 8000
"""

from __future__ import annotations

from typing import Literal

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field, model_validator

from backend import agent, scoring, tools, voice

app = FastAPI(title="airport-plumber")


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
    return {"generated_at": snap["generated_at"], "coverage": tools.coverage(), "sources": snap["sources"], "airports": rows}


@app.post("/api/chat")
def post_chat(req: ChatRequest) -> dict:
    try:
        return agent.chat([m.model_dump() for m in req.messages])
    except Exception as e:  # LLM provider errors: report, don't crash
        raise HTTPException(502, f"Agent error: {e}") from e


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
