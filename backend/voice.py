"""Voice input: speech to text with Whisper on Groq.

The browser records a short clip; this sends it to Groq's OpenAI-compatible
transcription endpoint. The text goes back to the chat input for the analyst
to check before sending, so the agent only ever sees text.
"""

from __future__ import annotations

import requests

from backend import agent

URL = "https://api.groq.com/openai/v1/audio/transcriptions"
DEFAULT_MODEL = "whisper-large-v3-turbo"
MAX_AUDIO_BYTES = 4_000_000  # ~1 minute of compressed audio; Vercel caps request bodies at 4.5 MB
# Whisper's prompt biases spelling toward words it has seen: airport codes and terms.
HINT = ("US airport investment screening. Airports: JFK, LGA, EWR, BOS, DCA, IAD, BWI, ORD, MDW, LAX, SNA, SFO, "
        "SEA, DFW, DEN, ATL, ANC, PVD, BDL, MHT, PWM, BTV. Terms: enplanements, runway utilization, "
        "Opportunity Score, long-haul, taxi-out.")


class VoiceError(RuntimeError):
    pass


def transcribe(audio: bytes, filename: str, content_type: str) -> str:
    """Text of the recorded question. Raises VoiceError if it can't be transcribed."""
    env = agent._env()
    key = env.get("GROQ_API_KEY")
    if not key:
        raise VoiceError("Voice input needs GROQ_API_KEY in .env")
    if not audio or len(audio) > MAX_AUDIO_BYTES:
        raise VoiceError("Recording is empty or too long")
    try:
        r = requests.post(URL, headers={"Authorization": f"Bearer {key}"}, timeout=60,
                          files={"file": (filename, audio, content_type)},
                          data={"model": env.get("GROQ_WHISPER_MODEL") or DEFAULT_MODEL,
                                "language": "en", "prompt": HINT, "response_format": "json"})
    except requests.RequestException as e:
        raise VoiceError(f"Transcription service unreachable: {e}") from e
    if r.status_code != 200:
        raise VoiceError(f"Transcription failed (HTTP {r.status_code})")
    return r.json().get("text", "").strip()
