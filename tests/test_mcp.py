"""The MCP endpoint, over plain HTTP JSON-RPC (stateless JSON mode), with no models."""

from fastapi.testclient import TestClient

from backend import limits, tools
from backend.api import app

client = TestClient(app)
HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json",
           "MCP-Protocol-Version": "2025-06-18"}


def rpc(method, params=None, id_=1, headers=None):
    r = client.post("/api/mcp", json={"jsonrpc": "2.0", "id": id_, "method": method, "params": params or {}},
                    headers={**HEADERS, **(headers or {})})
    return r


def setup_function():
    limits._memory.clear()


def test_lists_the_agent_tools_as_read_only():
    init = rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                              "clientInfo": {"name": "test", "version": "1"}})
    assert init.status_code == 200 and init.json()["result"]["serverInfo"]["name"] == "airport-plumber"
    listed = rpc("tools/list", id_=2).json()["result"]["tools"]
    assert [t["name"] for t in listed] == [s["function"]["name"] for s in tools.tool_schemas()]
    assert all(t["annotations"]["readOnlyHint"] for t in listed)


def test_call_matches_the_agent_tool():
    out = rpc("tools/call", {"name": "rank_airports", "arguments": {"region": "New England", "limit": 3}}, id_=3)
    result = out.json()["result"]
    direct = tools.call_tool("rank_airports", {"region": "New England", "limit": 3})
    assert result["structuredContent"]["airports"] == direct["airports"] and not result["isError"]


def test_tool_error_is_reported_not_raised():
    result = rpc("tools/call", {"name": "get_airport_profile", "arguments": {"code": "ZZZ"}}, id_=4).json()["result"]
    assert result["isError"] and "not in the snapshot" in result["content"][0]["text"]


def test_rate_limited_per_visitor(monkeypatch):
    monkeypatch.setattr(limits, "MCP_CALLS_PER_HOUR", 2)
    codes = [rpc("tools/list", headers={"x-forwarded-for": "7.7.7.7"}).status_code for _ in range(3)]
    assert codes == [200, 200, 429]


def test_get_explains_instead_of_streaming():
    r = client.get("/api/mcp")
    assert r.status_code == 405 and r.headers["allow"] == "POST" and "claude mcp add" in r.json()["connect"]
