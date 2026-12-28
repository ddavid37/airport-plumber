"""MCP server: Airport Plumber's deterministic tools for any MCP client (Claude, Cursor, other agents).

The tools are the same functions and schemas the chat agent uses (backend/tools.py), so there is one
source of truth. They read data and compute scores in plain code; no LLM is called.

    Remote (live site):  https://airplumb.live/api/mcp   (Streamable HTTP, stateless, JSON)
    Local (stdio):       python -m backend.mcp_server

Each tool call and each limit hit is also sent to Microsoft Sentinel when it is configured (backend/siem.py).
"""

from __future__ import annotations

import contextvars
import json
from typing import Any

import anyio
from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from starlette.responses import JSONResponse

from backend import limits, siem, tools

INSTRUCTIONS = ("Screening data for the 144 US FAA hub airports: verdicts (Need now / Need later / Not needed), "
                "Opportunity Scores and the metrics behind them, each with source and as-of date. "
                "Use find_airport first when you only have a city or name. Screening only, not investment advice.")


# The caller of the current HTTP request (HMAC visitor key), for the Sentinel event of each tool call.
_caller: contextvars.ContextVar[str] = contextvars.ContextVar("mcp_caller", default="stdio")


async def list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
    return types.ListToolsResult(tools=[
        types.Tool(name=s["function"]["name"], description=s["function"]["description"],
                   input_schema=s["function"]["parameters"],
                   annotations=types.ToolAnnotations(read_only_hint=True, destructive_hint=False,
                                                     idempotent_hint=True, open_world_hint=False))
        for s in tools.tool_schemas()])


async def call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
    result = await anyio.to_thread.run_sync(tools.call_tool, params.name, dict(params.arguments or {}))
    result = {k: v for k, v in result.items() if k != "map"}  # map highlights are for our own UI
    await anyio.to_thread.run_sync(lambda: siem.send(siem.event(
        "mcp_call", "error" if "error" in result else "ok", _caller.get(), "mcp", Tools=[params.name])))
    return types.CallToolResult(content=[types.TextContent(type="text", text=json.dumps(result))],
                                structured_content=result, is_error="error" in result)


server = Server("airport-plumber", version="1.0", instructions=INSTRUCTIONS,
                on_list_tools=list_tools, on_call_tool=call_tool)
# Stateless JSON mode: each HTTP request stands alone, which fits serverless functions.
_SECURITY = TransportSecuritySettings(enable_dns_rebinding_protection=False)


class MCPEndpoint:
    """ASGI app for /api/mcp: the shared per-visitor limit, then one stateless MCP request."""

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope.get("method") == "GET":
            # A GET would open a server-to-client stream that only sends keep-alive pings in stateless mode,
            # holding a serverless function open. The spec allows 405 here; explain how to connect instead.
            return await JSONResponse(
                {"name": "airport-plumber", "protocol": "MCP (Streamable HTTP, stateless)",
                 "connect": "claude mcp add --transport http airport-plumber https://airplumb.live/api/mcp",
                 "note": "Send JSON-RPC with POST; this endpoint does not offer a GET stream."},
                status_code=405, headers={"Allow": "POST"})(scope, receive, send)
        headers = dict(scope.get("headers") or [])
        forwarded = headers.get(b"x-forwarded-for", b"").decode().split(",")[0].strip()
        ip = forwarded or (scope.get("client") or ("unknown",))[0]
        _caller.set(limits.visitor_key(ip))
        try:
            await anyio.to_thread.run_sync(limits.check_mcp_call, ip)
        except limits.LimitReached as e:
            await anyio.to_thread.run_sync(lambda: siem.send(siem.event("mcp_limited", "limited", _caller.get(), "mcp")))
            return await JSONResponse({"error": str(e)}, status_code=429)(scope, receive, send)
        except Exception as e:  # the counter store is down: serve anyway
            print(f"usage limits unavailable: {type(e).__name__}: {e}", flush=True)
        manager = StreamableHTTPSessionManager(server, stateless=True, json_response=True, security_settings=_SECURITY)
        async with manager.run():
            await manager.handle_request(scope, receive, send)


if __name__ == "__main__":
    from mcp.server.stdio import stdio_server

    async def main() -> None:
        async with stdio_server() as (read, write):
            await server.run(read, write, server.create_initialization_options())

    anyio.run(main)
