from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from backend import agent, limits
from backend.api import app

client = TestClient(app)
NOW = datetime(2026, 12, 2, 10, 30, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def fresh_counters(monkeypatch):
    monkeypatch.setattr(limits, "_memory", {})
    monkeypatch.setattr(limits, "QUESTIONS_PER_HOUR", 3)
    monkeypatch.setattr(limits, "TOKENS_PER_DAY", 1000)


def test_visitor_limit_is_per_hour_and_per_visitor():
    for _ in range(3):
        limits.check_question("1.2.3.4", NOW)
    with pytest.raises(limits.LimitReached):
        limits.check_question("1.2.3.4", NOW)
    limits.check_question("5.6.7.8", NOW)  # another visitor
    limits.check_question("1.2.3.4", NOW.replace(hour=11))  # the next hour


def test_daily_token_budget():
    limits.record_tokens(1000, NOW)
    with pytest.raises(limits.LimitReached, match="tomorrow"):
        limits.check_question("1.2.3.4", NOW)
    limits.check_question("1.2.3.4", NOW.replace(day=3))


def test_visitor_key_hides_the_ip():
    assert "1.2.3.4" not in limits.visitor_key("1.2.3.4")
    assert limits.visitor_key("1.2.3.4") == limits.visitor_key("1.2.3.4") != limits.visitor_key("1.2.3.5")


def test_chat_returns_429_over_the_limit_and_counts_tokens(monkeypatch):
    monkeypatch.setattr(agent, "chat", lambda history: {"reply": "ok", "model": "fake/m", "tokens": 400})
    body = {"messages": [{"role": "user", "content": "q"}]}
    headers = {"x-forwarded-for": "9.9.9.9, 10.0.0.1"}
    codes = [client.post("/api/chat", json=body, headers=headers).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]  # 3 questions an hour per visitor
    # 3 x 400 tokens used the 1000-token day: a new visitor is refused too.
    r = client.post("/api/chat", json=body, headers={"x-forwarded-for": "8.8.8.8"})
    assert r.status_code == 429 and "tomorrow" in r.json()["detail"]

def test_chat_returns_503_when_no_model_answers(monkeypatch):
    monkeypatch.setattr(agent, "chat", lambda history: {"reply": "All model providers are unavailable", "model": None,
                                                         "unavailable": True})
    r = client.post("/api/chat", json={"messages": [{"role": "user", "content": "q"}]})
    assert r.status_code == 503 and "unavailable" in r.json()["detail"]


def test_counter_store_down_does_not_block_answers(monkeypatch):
    monkeypatch.setattr(limits, "_add", lambda *a: (_ for _ in ()).throw(OSError("db down")))
    monkeypatch.setattr(agent, "chat", lambda history: {"reply": "ok", "model": "fake/m", "tokens": 5})
    assert client.post("/api/chat", json={"messages": [{"role": "user", "content": "q"}]}).status_code == 200


def test_health_reports_data_and_models(monkeypatch):
    monkeypatch.setattr(agent, "_env", lambda: {"GROQ_API_KEY": "k", "LLM_PROVIDERS": "groq"})
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["status"] == "ok" and "144 airports" in r.json()["data"]
    monkeypatch.setattr(agent, "_env", lambda: {"LLM_PROVIDERS": "groq"})
    assert client.get("/api/health").status_code == 503
