"""Chat agent: the LLM picks tools and explains; it never calculates.

A LangGraph graph with two nodes: the model, then the tools it asked for, and
back to the model until it answers. Providers are LangChain chat models (Azure
OpenAI and Groq via langchain-openai, a local Ollama model via langchain-ollama),
tried in order (LLM_PROVIDERS in .env, default azure, groq); on a quota or
server error the whole turn restarts on the next one.
Run a quick check from the repo root:
    python -m backend.agent "Compare LAX and SNA congestion"
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, TypedDict

import httpx
import ollama
import openai
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AnyMessage, SystemMessage, ToolMessage
from langchain_ollama import ChatOllama
from langchain_openai import AzureChatOpenAI, ChatOpenAI
from langgraph.errors import GraphRecursionError
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages

from backend import guardrails, observability, tools

MAX_TOOL_ROUNDS = 6
TURN_SECONDS = 60  # give up on an answer after this long
MAX_MESSAGE_CHARS = 2000
MAX_PAST_ANSWER_CHARS = 1500  # older answers are shortened to save tokens
MAX_HISTORY = 8
RETRIES = 1  # one quick retry on 5xx (done by the OpenAI client), then fall back to the next provider
COOLDOWN_SECONDS = 300  # skip a provider this long after a quota or auth error
SYSTEM_PROMPT = Path(__file__).with_name("prompts") / "system.md"
NOT_ADVICE = "This is screening, not investment advice."
# "Should we invest in LAX?", "Is BOS worth funding?": the model forgets the disclaimer, so code adds it.
INVEST_QUESTION = re.compile(r"\b(should|worth|recommend|good idea|advise)\b.*\b(invest|buy|fund|financ)", re.I | re.S)
OLLAMA_CONTEXT = 16_384  # tokens; Ollama's default window is smaller than prompt + tools + results
AZURE_API_VERSION = "2024-10-21"  # for deployment-style Azure URLs (the APIM gateway)
OLLAMA_TIMEOUT = 300  # seconds; a small local model is slower than a hosted one


@dataclass(frozen=True)
class Provider:
    base_url: str | None  # None: built from url_var (Azure endpoints are per resource)
    key_vars: tuple[str, ...]
    model_var: str
    default_model: str
    url_var: str | None = None  # overrides base_url when set in .env
    auth: str = "bearer"  # "bearer", "api-key" (Azure) or "none" (local)
    kind: str = "openai"  # "openai" (chat-completions format) or "ollama"


# Azure OpenAI is the main model; Groq (free tier) is the fallback. Both speak
# the OpenAI chat-completions format. Ollama runs a small model on this machine
# (local only, not on Vercel): add it to LLM_PROVIDERS to use it.
PROVIDERS = {
    "azure": Provider(None, ("AZURE_OPENAI_API_KEY",), "AZURE_OPENAI_DEPLOYMENT", "gpt-4.1-mini",
                      url_var="AZURE_OPENAI_ENDPOINT", auth="api-key"),
    "groq": Provider("https://api.groq.com/openai/v1", ("GROQ_API_KEY",), "GROQ_MODEL", "openai/gpt-oss-120b"),
    # Azure API Management in front of Azure OpenAI: token limits, keys and logs in one place. Its imported
    # Foundry API takes the deployment-style URL (/openai/deployments/<name>/...), not /openai/v1.
    "apim": Provider(None, ("APIM_KEY",), "AZURE_OPENAI_DEPLOYMENT", "gpt-4.1-mini", url_var="APIM_ENDPOINT",
                     auth="api-key", kind="azure-deployments"),
    # Any OpenAI-compatible LLM gateway (Portkey, LiteLLM, Vercel AI Gateway): one governed entry point
    # for keys, budgets, rate limits and logs. Put "gateway" first in LLM_PROVIDERS to send calls through it.
    "gateway": Provider(None, ("LLM_GATEWAY_API_KEY",), "LLM_GATEWAY_MODEL", "gpt-4.1-mini", url_var="LLM_GATEWAY_URL"),
    "ollama": Provider("http://localhost:11434", (), "OLLAMA_MODEL", "qwen2.5:3b",
                       url_var="OLLAMA_BASE_URL", auth="none", kind="ollama"),
}
DEFAULT_ORDER = "azure,groq"
_cooldown_until: dict[str, float] = {}


class ProviderUnavailable(RuntimeError):
    """The provider could not answer (quota, auth, server error); try the next one."""

    def __init__(self, message: str, cooldown: bool = False, too_large: bool = False, blocked: bool = False):
        super().__init__(message)
        self.cooldown = cooldown
        self.too_large = too_large
        self.blocked = blocked  # the provider's content filter refused the message


def _env() -> dict[str, str]:
    env = dict(os.environ)
    path = Path(__file__).resolve().parents[1] / ".env"
    if path.exists():
        for line in path.read_text().splitlines():
            if "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1)
                env.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    return env


def system_prompt() -> str:
    """The system prompt (backend/prompts/system.md), sent first on every turn."""
    return SYSTEM_PROMPT.read_text().strip().replace("{coverage}", tools.coverage()).replace(
        "{regions}", ", ".join(r.title() for r in tools.REGIONS))


def azure_url(endpoint: str) -> str:
    """OpenAI-compatible base URL from an Azure OpenAI endpoint, with or without /openai/v1."""
    base = endpoint.strip().rstrip("/")
    if not base.endswith("/openai/v1"):
        base += "/openai/v1"
    return base


@dataclass(frozen=True)
class Configured:
    name: str
    key: str
    model: str
    url: str
    provider: Provider


def configured_providers(env: dict[str, str]) -> list[Configured]:
    """Providers in fallback order that have a key (and an endpoint, for Azure)."""
    out = []
    for name in (env.get("LLM_PROVIDERS") or DEFAULT_ORDER).split(","):
        name = name.strip().lower()
        p = PROVIDERS.get(name)
        if not p:
            continue
        key = next((env[v] for v in p.key_vars if env.get(v)), "" if p.auth == "none" else None)
        url = env.get(p.url_var or "") or p.base_url
        if url and name == "azure":
            url = azure_url(url)
        if url and name == "apim":  # gateway URL plus the API's URL suffix
            url = f"{url.rstrip('/')}/{env.get('APIM_API_PATH', 'airport-plumber').strip('/')}"
        if key is not None and url:
            out.append(Configured(name, key, env.get(p.model_var) or p.default_model, url, p))
    return out


def make_model(c: Configured) -> BaseChatModel:
    """The chat model for one provider, with the tools bound."""
    if c.provider.kind == "ollama":
        return ChatOllama(model=c.model, base_url=c.url, temperature=0, num_ctx=OLLAMA_CONTEXT,
                          client_kwargs={"timeout": OLLAMA_TIMEOUT}).bind_tools(tools.tool_schemas())
    if c.provider.kind == "azure-deployments":
        return AzureChatOpenAI(azure_endpoint=c.url, azure_deployment=c.model, api_key=c.key, api_version=AZURE_API_VERSION,
                               temperature=0, timeout=30, max_retries=RETRIES).bind_tools(tools.tool_schemas())
    headers = {"api-key": c.key} if c.provider.auth == "api-key" else None
    llm = ChatOpenAI(model=c.model, base_url=c.url, api_key=c.key, default_headers=headers,
                     temperature=0, timeout=30, max_retries=RETRIES)
    return llm.bind_tools(tools.tool_schemas())


def unavailable(e: Exception) -> ProviderUnavailable:
    """Map a client error (OpenAI, Ollama, network) to ProviderUnavailable (with cooldown or shorter-history hints)."""
    status = getattr(e, "status_code", None)
    if status == 400 and (getattr(e, "code", None) == "content_filter" or "content management policy" in str(e)):
        return ProviderUnavailable("blocked by the provider's content filter", blocked=True)
    if status == 413:
        return ProviderUnavailable("request too large for this provider's token limit", too_large=True)
    if status in (401, 402, 403, 429):
        return ProviderUnavailable(f"HTTP {status} (quota or key)", cooldown=True)
    if status:
        return ProviderUnavailable(f"HTTP {status}: {str(e)[:200]}")
    return ProviderUnavailable(f"network error: {str(e)[:200]}")


class State(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]


def build_graph(model: BaseChatModel):
    """model -> tools -> model ... until the model answers without tool calls."""

    def call_model(state: State) -> dict[str, Any]:
        try:
            return {"messages": [model.invoke(state["messages"])]}
        except (openai.APIError, ollama.ResponseError, httpx.HTTPError) as e:
            raise unavailable(e) from e

    def call_tools(state: State) -> dict[str, Any]:
        calls = state["messages"][-1].tool_calls
        return {"messages": [ToolMessage(json.dumps(tools.call_tool(call["name"], call["args"])),
                                         tool_call_id=call["id"], name=call["name"]) for call in calls]}

    def next_step(state: State) -> str:
        return "tools" if state["messages"][-1].tool_calls else END

    graph = StateGraph(State)
    graph.add_node("model", call_model)
    graph.add_node("tools", call_tools)
    graph.add_edge(START, "model")
    graph.add_conditional_edges("model", next_step, ["tools", END])
    graph.add_edge("tools", "model")
    return graph.compile()


def _trace(messages: list[AnyMessage]) -> tuple[list[dict[str, Any]], list[str]]:
    """Tool calls made this turn, and the airports the last tool asked to highlight."""
    results = {m.tool_call_id: json.loads(m.content) for m in messages if isinstance(m, ToolMessage)}
    trace, highlight = [], []
    for m in messages:
        for call in getattr(m, "tool_calls", None) or []:
            result = results.get(call["id"], {})
            highlight = result.get("map", {}).get("highlight", highlight)
            trace.append({"name": call["name"], "args": call["args"], "error": result.get("error")})
    return trace, highlight


def _run_turn(c: Configured, history: list[dict[str, str]]) -> dict[str, Any]:
    """The graph on one provider, from the start of the turn."""
    graph = build_graph(make_model(c))
    state: dict[str, Any] = {"messages": [SystemMessage(system_prompt()), *history]}
    try:
        # Each round is two steps (model, tools); the last model call may answer.
        start = time.time()
        callbacks = observability.langfuse_callbacks(_env())
        config = {"recursion_limit": 2 * MAX_TOOL_ROUNDS, "callbacks": callbacks, "run_name": "chat",
                  "metadata": {"provider": c.name, "model": c.model, **observability.trace_metadata()}}
        for state in graph.stream(state, config, stream_mode="values"):
            if time.time() - start > TURN_SECONDS:
                trace, highlight = _trace(state["messages"])
                return {"reply": "This answer took too long. Please try again or ask a narrower question.",
                        "map": {"highlight": highlight}, "tool_calls": trace, "unverified_numbers": [],
                        "tokens": _tokens(state["messages"]), "timed_out": True}
    except GraphRecursionError:
        trace, highlight = _trace(state["messages"])
        return {"reply": "I could not finish this answer within the tool-call limit.", "map": {"highlight": highlight},
                "tool_calls": trace, "unverified_numbers": []}
    messages = state["messages"]
    last = messages[-1]
    reply = (last.content if isinstance(last, AIMessage) and isinstance(last.content, str) else "").strip()
    if not reply:
        raise ProviderUnavailable("empty answer")
    trace, highlight = _trace(messages)
    # Earlier answers count as evidence: each was checked in its own turn.
    evidence = [str(m.content) for m in messages[:-1] if m.content]
    return {"reply": reply, "map": {"highlight": highlight}, "tool_calls": trace,
            "unverified_numbers": guardrails.unverified_numbers(reply, evidence), "tokens": _tokens(messages),
            "trace_id": observability.last_trace_id(callbacks)}


def _tokens(messages: list[AnyMessage]) -> int:
    """Model tokens used this turn, as reported by the provider (0 when it reports none)."""
    return sum((getattr(m, "usage_metadata", None) or {}).get("total_tokens", 0) for m in messages if isinstance(m, AIMessage))


def short_history(history: list[dict[str, str]]) -> list[dict[str, str]]:
    """The last answer (trimmed) and the question: for providers with small token limits."""
    tail = history[-2:]
    return [{**m, "content": m["content"][:800]} if m["role"] == "assistant" else m for m in tail]


def chat(history: list[dict[str, str]]) -> dict[str, Any]:
    """Answer the last user message, trying providers in order.

    Returns reply, map actions, tool trace, the model that answered and any
    providers that were skipped or failed.
    """
    limits = {"user": MAX_MESSAGE_CHARS, "assistant": MAX_PAST_ANSWER_CHARS}
    history = [{"role": m["role"], "content": str(m["content"])[:limits[m["role"]]]}
               for m in history[-MAX_HISTORY:] if m.get("role") in limits]
    providers = configured_providers(_env())
    if not providers:
        return {"reply": "The agent is not configured: add the AZURE_OPENAI_* settings, a GROQ_API_KEY or ollama to LLM_PROVIDERS in .env.",
                "map": {}, "tool_calls": [], "model": None, "fallbacks": [], "unavailable": True}
    fallbacks, blocked = [], False
    for c in providers:
        if _cooldown_until.get(c.name, 0) > time.time():
            fallbacks.append({"provider": c.name, "error": "skipped (cooling down after a quota or key error)"})
            continue
        for attempt_history in (history, short_history(history)):
            try:
                out = _run_turn(c, attempt_history)
                if INVEST_QUESTION.search(history[-1]["content"]) and NOT_ADVICE.lower() not in out["reply"].lower():
                    out["reply"] = f"{NOT_ADVICE}\n\n{out['reply']}"
                return {**out, "model": f"{c.name}/{c.model}", "fallbacks": fallbacks}
            except ProviderUnavailable as e:
                if e.too_large and attempt_history is history and len(history) > 1:
                    continue  # once more on this provider with a shorter history
                if e.cooldown:
                    _cooldown_until[c.name] = time.time() + COOLDOWN_SECONDS
                blocked = blocked or e.blocked
                fallbacks.append({"provider": c.name, "error": str(e)})
                break
    if blocked:
        return {"reply": "The model provider's content filter blocked this message. Please rephrase it.",
                "map": {}, "tool_calls": [], "model": None, "fallbacks": fallbacks}
    detail = "; ".join(f"{f['provider']}: {f['error']}" for f in fallbacks)
    return {"reply": f"All model providers are unavailable right now ({detail}). Please try again in a few minutes.",
            "map": {}, "tool_calls": [], "model": None, "fallbacks": fallbacks, "unavailable": True}


if __name__ == "__main__":
    out = chat([{"role": "user", "content": " ".join(sys.argv[1:]) or "Which New England airports need terminal expansion?"}])
    print(out["reply"], "\n\nmodel:", out["model"], "\nfallbacks:", out["fallbacks"], "\ntools:", out["tool_calls"])
