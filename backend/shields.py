"""Prompt Shields (Azure AI Content Safety): flag prompt-injection and jailbreak attempts in the
user's question before the agent sees it. Off unless AZURE_CONTENT_SAFETY_ENDPOINT and
AZURE_CONTENT_SAFETY_KEY are set. Fails open: if the service is slow or down, the question goes
through and the agent's own guardrails still apply.
"""

from __future__ import annotations

import requests

API_VERSION = "2024-09-01"
TIMEOUT = 4  # seconds
REFUSAL = ("This message looks like an attempt to override the assistant's instructions, so it was not sent "
           "to the agent. Please ask about US airports, for example \"Compare LAX and SNA congestion\".")


def configured(env: dict[str, str]) -> bool:
    return bool(env.get("AZURE_CONTENT_SAFETY_ENDPOINT") and env.get("AZURE_CONTENT_SAFETY_KEY"))


def attack_detected(text: str, env: dict[str, str]) -> bool | None:
    """True or False from Prompt Shields; None when it is off or did not answer in time."""
    if not configured(env):
        return None
    url = f"{env['AZURE_CONTENT_SAFETY_ENDPOINT'].rstrip('/')}/contentsafety/text:shieldPrompt"
    try:
        r = requests.post(url, params={"api-version": API_VERSION}, timeout=TIMEOUT,
                          headers={"Ocp-Apim-Subscription-Key": env["AZURE_CONTENT_SAFETY_KEY"]},
                          json={"userPrompt": text[:10_000], "documents": []})
        r.raise_for_status()
        return bool(r.json()["userPromptAnalysis"]["attackDetected"])
    except (requests.RequestException, KeyError, ValueError) as e:
        print(f"prompt shields unavailable: {type(e).__name__}: {str(e)[:200]}", flush=True)
        return None
