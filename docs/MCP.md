# Use Airport Plumber from your own AI (MCP)

Any MCP client can use the same 6 tools as our chat, with our data and scoring and no login:

**`https://airplumb.live/api/mcp`**

<p align="center">
  <img src="../screenshots/agent-panel.jpg" alt="The &quot;How the agent works&quot; panel in the app, listing the tools" width="300"><br>
  <sub>The app's "How the agent works" panel lists the same tools the MCP server offers.</sub>
</p>

Listed in the [Official MCP Registry](https://registry.modelcontextprotocol.io/v0.1/servers?search=io.github.ddavid37/airport-plumber) as `io.github.ddavid37/airport-plumber`, so registry-aware clients and directories can find it.

## Connect

| Where | How to connect |
|-------|----------------|
| claude.ai or Claude desktop (no code) | Settings → Connectors → Add custom connector. Name: `Airport Plumber`, URL: the address above. Then ask in any chat. |
| Claude Code | `claude mcp add --transport http airport-plumber https://airplumb.live/api/mcp` |
| Cursor (`~/.cursor/mcp.json`) | `{"mcpServers": {"airport-plumber": {"url": "https://airplumb.live/api/mcp"}}}` |
| VS Code (`.vscode/mcp.json`) | `{"servers": {"airport-plumber": {"type": "http", "url": "https://airplumb.live/api/mcp"}}}` |
| Try the raw tools | `npx @modelcontextprotocol/inspector`, choose Streamable HTTP, paste the address |

## Tools

| Tool | What it returns |
|------|-----------------|
| `find_airport` | Airport codes for a city, airport name, state or code ("Providence", "TX") |
| `rank_airports` | Airports ranked by need: verdict, then Opportunity Score 0-100; filter by region or states |
| `get_airport_profile` | Every metric for one airport, each with source and as-of date, plus its score |
| `compare_airports` | 2-6 airports side by side on one topic (congestion, demand, capacity, traffic mix) |
| `explain_score` | How one airport's verdict, unmet demand and score were computed, step by step |
| `search_methodology` | Passages from our method docs (DESIGN, DATA, IATA guidance) with title and URL, by hybrid search |

## Example questions

- "Rank the New England airports for expansion need and explain the top one."
- "Compare LAX and Santa Ana on congestion."
- "Why is SFO 'Need now'? Show the score breakdown."
- "Which Texas airports reach runway capacity within 5 years?"

## Limits

Screening only, not investment advice. 144 FAA hub airports; each figure carries the as-of date of its source. Read-only, no login, 300 requests per hour per visitor. The server calls no model: your own AI writes the answers, so check them against the tool results.

## Registry

Listed as `io.github.ddavid37/airport-plumber` (remote only, from [`server.json`](../server.json)). To update the listing, raise `version` in `server.json`, then run `mcp-publisher validate`, `mcp-publisher login github` and `mcp-publisher publish` (install: `brew install mcp-publisher`).

## For developers

Run it locally over stdio with `.venv/bin/python -m backend.mcp_server`. `backend/mcp_server.py` serves the agent's own tool schemas and functions (one source of truth), marked read-only and idempotent. Where MCP still falls short here: no standard way to say which data version answered (we return `as_of` per metric instead), auth is optional and coarse (we rate-limit by IP), tool versioning is informal, and stateless mode trades server-pushed progress for serverless simplicity.

Code: [`backend/mcp_server.py`](../backend/mcp_server.py). Back to the [README](../README.md).
