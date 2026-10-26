"""Provider selection and fallback, with HTTP mocked (no real calls)."""

import pytest

from backend import agent


class Resp:
    def __init__(self, status: int, body: dict | None = None):
        self.status_code, self._body, self.text = status, body or {}, str(body)

    def json(self):
        return self._body


ANSWER = {"choices": [{"message": {"role": "assistant", "content": "BOS needs it now."}}]}
ENV = {"LLM_PROVIDERS": "gemini,groq,openrouter", "DEFAULT_GEMINI_API_KEY": "g", "GROQ_API_KEY": "q",
       "OPENROUTER_API_KEY": "o"}


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setattr(agent, "_env", lambda: dict(ENV))
    monkeypatch.setattr(agent.time, "sleep", lambda s: None)
    agent._cooldown_until.clear()


def fake_post(responses: dict[str, list[Resp]], calls: list[str], env: dict | None = None):
    configured = agent.configured_providers(env or ENV)

    def post(url, json=None, headers=None, **kw):
        c = next(c for c in configured if c.url == url and c.model == json["model"])
        calls.append(c.name)
        post.headers[c.name] = headers
        return responses[c.name].pop(0)
    post.headers = {}
    return post


def ask():
    return agent.chat([{"role": "user", "content": "Which New England airports?"}])


def test_order_and_keys_from_env():
    names = [c.name for c in agent.configured_providers({**ENV, "GROQ_API_KEY": ""})]
    assert names == ["gemini", "openrouter"]


def test_first_provider_answers(monkeypatch):
    calls = []
    monkeypatch.setattr(agent.requests, "post", fake_post({"gemini": [Resp(200, ANSWER)]}, calls))
    out = ask()
    assert out["reply"] == "BOS needs it now." and out["model"] == "gemini/gemini-2.5-flash" and calls == ["gemini"]


def test_quota_error_falls_back_and_cools_down(monkeypatch):
    calls = []
    monkeypatch.setattr(agent.requests, "post", fake_post(
        {"gemini": [Resp(429)], "groq": [Resp(200, ANSWER), Resp(200, ANSWER)]}, calls))
    out = ask()
    assert out["model"].startswith("groq/") and out["fallbacks"][0]["provider"] == "gemini"
    ask()  # gemini is cooling down: not called again
    assert calls == ["gemini", "groq", "groq"]


def test_server_error_retries_then_falls_back(monkeypatch):
    calls = []
    monkeypatch.setattr(agent.requests, "post", fake_post(
        {"gemini": [Resp(503), Resp(503)], "groq": [Resp(200, ANSWER)]}, calls))
    assert ask()["model"].startswith("groq/")
    assert calls == ["gemini", "gemini", "groq"] and not agent._cooldown_until


def test_all_down_says_so(monkeypatch):
    calls = []
    monkeypatch.setattr(agent.requests, "post", fake_post(
        {"gemini": [Resp(429)], "groq": [Resp(401)], "openrouter": [Resp(402)]}, calls))
    out = ask()
    assert out["model"] is None and "unavailable" in out["reply"] and len(out["fallbacks"]) == 3


def test_empty_answer_falls_back(monkeypatch):
    calls = []
    empty = {"choices": [{"message": {"role": "assistant", "content": ""}}]}
    monkeypatch.setattr(agent.requests, "post", fake_post({"gemini": [Resp(200, empty)], "groq": [Resp(200, ANSWER)]}, calls))
    assert ask()["model"].startswith("groq/")


AZURE_ENV = {**ENV, "LLM_PROVIDERS": "azure,groq", "AZURE_OPENAI_API_KEY": "az",
             "AZURE_OPENAI_ENDPOINT": "https://x.openai.azure.com/", "AZURE_OPENAI_DEPLOYMENT": "gpt-4.1-mini"}


def test_azure_url_with_or_without_v1():
    assert agent.azure_url("https://x.openai.azure.com/") == "https://x.openai.azure.com/openai/v1/chat/completions"
    assert agent.azure_url("https://x.openai.azure.com/openai/v1") == "https://x.openai.azure.com/openai/v1/chat/completions"


def test_azure_uses_api_key_header(monkeypatch):
    monkeypatch.setattr(agent, "_env", lambda: dict(AZURE_ENV))
    calls = []
    post = fake_post({"azure": [Resp(200, ANSWER)]}, calls, AZURE_ENV)
    monkeypatch.setattr(agent.requests, "post", post)
    out = ask()
    assert out["model"] == "azure/gpt-4.1-mini" and post.headers["azure"] == {"api-key": "az"}


def test_azure_needs_endpoint():
    assert [c.name for c in agent.configured_providers({**AZURE_ENV, "AZURE_OPENAI_ENDPOINT": ""})] == ["groq"]


def test_too_large_retries_shorter_then_falls_back(monkeypatch):
    calls = []
    monkeypatch.setattr(agent.requests, "post", fake_post(
        {"gemini": [Resp(413), Resp(200, ANSWER)]}, calls))
    out = agent.chat([{"role": "user", "content": "q1"}, {"role": "assistant", "content": "a" * 3000},
                      {"role": "user", "content": "q2"}])
    assert out["model"].startswith("gemini/") and calls == ["gemini", "gemini"]


def test_tool_call_round_then_answer(monkeypatch):
    calls = []
    tool_msg = {"choices": [{"message": {"role": "assistant", "content": None, "tool_calls": [
        {"id": "t1", "type": "function", "function": {"name": "find_airport", "arguments": '{"query": "Boston"}'}}]}}]}
    monkeypatch.setattr(agent.requests, "post", fake_post({"gemini": [Resp(200, tool_msg), Resp(200, ANSWER)]}, calls))
    out = ask()
    assert out["tool_calls"][0]["name"] == "find_airport" and calls == ["gemini", "gemini"]
