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


def fake_post(responses: dict[str, list[Resp]], calls: list[str]):
    def post(url, **kw):
        name = next(n for n, p in agent.PROVIDERS.items() if p.url == url)
        calls.append(name)
        return responses[name].pop(0)
    return post


def ask():
    return agent.chat([{"role": "user", "content": "Which New England airports?"}])


def test_order_and_keys_from_env():
    names = [n for n, *_ in agent.configured_providers({**ENV, "GROQ_API_KEY": ""})]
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
