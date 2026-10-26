from fastapi.testclient import TestClient

from backend.api import app

client = TestClient(app)


def test_airports_scores_every_airport():
    r = client.get("/api/airports")
    assert r.status_code == 200
    rows = r.json()["airports"]
    assert {a["code"] for a in rows} >= {"BOS", "SFO"}
    assert all("verdict" in a and "opportunity_score" in a for a in rows)


def test_airports_rejects_zero_weights():
    assert client.get("/api/airports?urgency=0&terminal=0&scale=0").status_code == 400


def test_chat_validates_input():
    assert client.post("/api/chat", json={"messages": []}).status_code == 422
    assert client.post("/api/chat", json={"messages": [{"role": "system", "content": "x"}]}).status_code == 422


def test_long_previous_answer_is_accepted_but_long_user_message_is_not(monkeypatch):
    from backend import agent
    monkeypatch.setattr(agent, "chat", lambda history: {"reply": "ok", "n": len(history)})
    long = "x" * 5000
    ok = client.post("/api/chat", json={"messages": [{"role": "user", "content": "q"},
                                                     {"role": "assistant", "content": long},
                                                     {"role": "user", "content": "follow-up"}]})
    assert ok.status_code == 200
    assert client.post("/api/chat", json={"messages": [{"role": "user", "content": long}]}).status_code == 422
