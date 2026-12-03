"""Provider selection, fallback and the tool graph, with the chat model faked (no real calls)."""

import httpx
import openai
import pytest
from langchain_core.messages import AIMessage

from backend import agent

ENV = {"LLM_PROVIDERS": "azure,groq", "AZURE_OPENAI_API_KEY": "az", "AZURE_OPENAI_ENDPOINT": "https://x.openai.azure.com/",
       "AZURE_OPENAI_DEPLOYMENT": "gpt-4.1-mini", "GROQ_API_KEY": "q"}
ANSWER = AIMessage("BOS needs it now.")


def http_error(status: int) -> openai.APIStatusError:
    """The error the OpenAI client raises for an HTTP status."""
    response = httpx.Response(status, request=httpx.Request("POST", "https://x/chat/completions"))
    cls = {401: openai.AuthenticationError, 429: openai.RateLimitError}.get(status, openai.APIStatusError)
    if status >= 500:
        cls = openai.InternalServerError
    return cls(f"HTTP {status}", response=response, body=None)


class FakeModel:
    """Returns (or raises) the scripted replies for one provider, in order."""

    def __init__(self, name: str, replies: list, calls: list[str]):
        self.name, self.replies, self.calls = name, replies, calls

    def invoke(self, messages):
        self.calls.append(self.name)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setattr(agent, "_env", lambda: dict(ENV))
    agent._cooldown_until.clear()


def fake_models(monkeypatch, replies: dict[str, list]) -> list[str]:
    calls: list[str] = []
    monkeypatch.setattr(agent, "make_model", lambda c: FakeModel(c.name, replies[c.name], calls))
    return calls


def ask():
    return agent.chat([{"role": "user", "content": "Which New England airports?"}])


def test_order_and_keys_from_env():
    assert [c.name for c in agent.configured_providers(ENV)] == ["azure", "groq"]
    assert [c.name for c in agent.configured_providers({**ENV, "GROQ_API_KEY": ""})] == ["azure"]


def test_first_provider_answers(monkeypatch):
    calls = fake_models(monkeypatch, {"azure": [ANSWER]})
    out = ask()
    assert out["reply"] == "BOS needs it now." and out["model"] == "azure/gpt-4.1-mini" and calls == ["azure"]


def test_quota_error_falls_back_and_cools_down(monkeypatch):
    calls = fake_models(monkeypatch, {"azure": [http_error(429)], "groq": [ANSWER, ANSWER]})
    out = ask()
    assert out["model"].startswith("groq/") and out["fallbacks"][0]["provider"] == "azure"
    ask()  # azure is cooling down: not called again
    assert calls == ["azure", "groq", "groq"]


def test_server_error_falls_back_without_cooldown(monkeypatch):
    # The quick retry on 5xx happens inside the OpenAI client (max_retries=RETRIES).
    calls = fake_models(monkeypatch, {"azure": [http_error(503)], "groq": [ANSWER]})
    assert ask()["model"].startswith("groq/")
    assert calls == ["azure", "groq"] and not agent._cooldown_until


def test_all_down_says_so(monkeypatch):
    fake_models(monkeypatch, {"azure": [http_error(429)], "groq": [http_error(401)]})
    out = ask()
    assert out["model"] is None and "unavailable" in out["reply"] and len(out["fallbacks"]) == 2


def test_empty_answer_falls_back(monkeypatch):
    fake_models(monkeypatch, {"azure": [AIMessage("")], "groq": [ANSWER]})
    assert ask()["model"].startswith("groq/")


def test_azure_url_with_or_without_v1():
    assert agent.azure_url("https://x.openai.azure.com/") == "https://x.openai.azure.com/openai/v1"
    assert agent.azure_url("https://x.openai.azure.com/openai/v1") == "https://x.openai.azure.com/openai/v1"


def test_azure_uses_api_key_header_and_one_retry():
    azure, groq = agent.configured_providers(ENV)
    llm = agent.make_model(azure).bound
    assert llm.default_headers == {"api-key": "az"} and llm.max_retries == agent.RETRIES
    assert str(llm.openai_api_base) == "https://x.openai.azure.com/openai/v1"
    assert agent.make_model(groq).bound.default_headers is None


def test_azure_needs_endpoint():
    assert [c.name for c in agent.configured_providers({**ENV, "AZURE_OPENAI_ENDPOINT": ""})] == ["groq"]


def test_too_large_retries_shorter_then_falls_back(monkeypatch):
    calls = fake_models(monkeypatch, {"azure": [http_error(413), ANSWER]})
    out = agent.chat([{"role": "user", "content": "q1"}, {"role": "assistant", "content": "a" * 3000},
                      {"role": "user", "content": "q2"}])
    assert out["model"].startswith("azure/") and calls == ["azure", "azure"]


def test_tool_call_round_then_answer(monkeypatch):
    tool_msg = AIMessage("", tool_calls=[{"id": "t1", "name": "find_airport", "args": {"query": "Boston"}}])
    calls = fake_models(monkeypatch, {"azure": [tool_msg, ANSWER]})
    out = ask()
    assert out["tool_calls"][0]["name"] == "find_airport" and calls == ["azure", "azure"]
    assert out["map"]["highlight"] == ["BOS"]


def test_tool_call_limit_stops_the_turn(monkeypatch):
    loop = [AIMessage("", tool_calls=[{"id": f"t{i}", "name": "find_airport", "args": {"query": "Boston"}}])
            for i in range(agent.MAX_TOOL_ROUNDS + 1)]
    fake_models(monkeypatch, {"azure": loop})
    out = ask()
    assert "tool-call limit" in out["reply"] and len(out["tool_calls"]) == agent.MAX_TOOL_ROUNDS


def test_numbers_not_in_tool_results_are_flagged(monkeypatch):
    fake_models(monkeypatch, {"azure": [AIMessage("BOS handles 123,456,789 operations.")]})
    assert ask()["unverified_numbers"]


def test_ollama_needs_no_key_and_is_opt_in():
    assert "ollama" not in [c.name for c in agent.configured_providers(ENV)]
    (c,) = agent.configured_providers({"LLM_PROVIDERS": "ollama"})
    assert c.url == "http://localhost:11434" and c.model == "qwen2.5:3b"
    llm = agent.make_model(c).bound
    assert llm.num_ctx == agent.OLLAMA_CONTEXT and llm.temperature == 0


def test_ollama_not_running_falls_back(monkeypatch):
    monkeypatch.setattr(agent, "_env", lambda: {**ENV, "LLM_PROVIDERS": "ollama,groq"})
    calls = fake_models(monkeypatch, {"ollama": [httpx.ConnectError("connection refused")], "groq": [ANSWER]})
    out = ask()
    assert out["model"].startswith("groq/") and "network error" in out["fallbacks"][0]["error"]
    assert calls == ["ollama", "groq"] and not agent._cooldown_until


def content_filter_error() -> openai.BadRequestError:
    response = httpx.Response(400, request=httpx.Request("POST", "https://x/chat/completions"))
    return openai.BadRequestError("The response was filtered due to the prompt triggering Azure OpenAI's content "
                                  "management policy.", response=response, body={"code": "content_filter"})


def test_content_filter_falls_back_then_says_blocked(monkeypatch):
    calls = fake_models(monkeypatch, {"azure": [content_filter_error()], "groq": [ANSWER]})
    assert ask()["model"].startswith("groq/") and calls == ["azure", "groq"] and not agent._cooldown_until
    monkeypatch.setattr(agent, "_env", lambda: {**ENV, "LLM_PROVIDERS": "azure"})
    fake_models(monkeypatch, {"azure": [content_filter_error()]})
    out = ask()
    assert out["model"] is None and "content filter blocked" in out["reply"] and "unavailable" not in out["reply"]


def test_investment_question_gets_the_disclaimer_once(monkeypatch):
    fake_models(monkeypatch, {"azure": [ANSWER, AIMessage("This is screening, not investment advice. LAX: Need now.")]})
    out = agent.chat([{"role": "user", "content": "Should my firm invest $500 million in LAX?"}])
    assert out["reply"].startswith(agent.NOT_ADVICE) and out["reply"].endswith("BOS needs it now.")
    out = agent.chat([{"role": "user", "content": "Is LAX worth funding?"}])
    assert out["reply"].count("not investment advice") == 1
    assert not agent.INVEST_QUESTION.search("Which New England airports need terminal expansion?")


def test_tracing_on_with_unreachable_langfuse_does_not_break_answers(monkeypatch):
    import time

    from backend import observability
    env = {**ENV, "LANGFUSE_PUBLIC_KEY": "pk-test", "LANGFUSE_SECRET_KEY": "sk-test", "LANGFUSE_HOST": "http://127.0.0.1:9"}
    monkeypatch.setattr(agent, "_env", lambda: dict(env))
    fake_models(monkeypatch, {"azure": [ANSWER]})
    assert len(observability.langfuse_callbacks(env)) == 1
    start = time.time()
    assert ask()["reply"] == ANSWER.content
    observability.flush(env)  # the export fails quietly
    assert time.time() - start < 15


def test_gateway_is_used_only_when_configured():
    assert "gateway" not in [c.name for c in agent.configured_providers({**ENV, "LLM_PROVIDERS": "gateway,azure"})]
    env = {**ENV, "LLM_PROVIDERS": "gateway,azure", "LLM_GATEWAY_URL": "https://gw.example/v1", "LLM_GATEWAY_API_KEY": "g"}
    first = agent.configured_providers(env)[0]
    assert (first.name, first.url, first.model) == ("gateway", "https://gw.example/v1", "gpt-4.1-mini")


def test_apim_uses_deployment_style_azure_client():
    from langchain_openai import AzureChatOpenAI
    env = {**ENV, "LLM_PROVIDERS": "apim,azure", "APIM_ENDPOINT": "https://gw.azure-api.net/", "APIM_KEY": "k"}
    first = agent.configured_providers(env)[0]
    assert (first.name, first.url, first.model) == ("apim", "https://gw.azure-api.net/airport-plumber", "gpt-4.1-mini")
    assert isinstance(agent.make_model(first).bound, AzureChatOpenAI)
