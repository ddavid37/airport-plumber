# airport-plumber: Airport Investment Intelligence Agent

A screening copilot for analysts at a firm that invests in US airport modernization. It finds the airports where demand already presses on (or will soon exceed) capacity, and explains why.

**Live:** [https://airplumb.live](https://airplumb.live) (the earlier address, airport-plumber.vercel.app, still works)

[![mcptry](https://mcptry.com/badge/io.github.ddavid37/airport-plumber)](https://mcptry.com/servers/io.github.ddavid37/airport-plumber)

<p align="center">
  <img src="screenshots/chat-and-map.jpg" alt="Chat and map: the agent compares the three Washington DC airports and rings them on the map" width="680"><br>
  <sub>Ask in plain words: the agent calls the tools, answers with a sourced table and rings the airports it used on the map.</sub>
</p>

<table>
  <tr>
    <td align="center" valign="top" width="40%">
      <img src="screenshots/map-overview.jpg" alt="All 144 hub airports on the map, coloured by Opportunity Score and sized by passengers" height="200"><br>
      <sub><b>The map.</b> 144 FAA hubs, coloured by Opportunity Score, sized by passengers.</sub>
    </td>
    <td align="center" valign="top" width="22%">
      <img src="screenshots/map-popup.jpg" alt="Airport popup for Boston Logan: Need now, Opportunity Score 86.6 and the metrics behind it" height="200"><br>
      <sub><b>An airport.</b> Verdict, score and metrics, each with its source.</sub>
    </td>
    <td align="center" valign="top" width="38%">
      <img src="screenshots/answer-flow.jpg" alt="How this answer was made: the model's steps and the deterministic checks around them" height="200"><br>
      <sub><b>How the answer was made.</b> Model steps (orange) and code checks (teal).</sub>
    </td>
  </tr>
</table>

## What it does

- **Deterministic scoring** of the 144 FAA hub airports: a verdict (Need now / Need later / Not needed) and an Opportunity Score, every number with source and date.
- **Chat agent** (text or voice) that picks tools and explains; it never calculates, and a number no tool returned is flagged.
- **Interactive map** linked to the chat: photo, score breakdown and every metric with its formula and source.
- **MCP server:** the same tools for your own AI (below).
- **Production setup:** usage limits, Prompt Shields, API Management, Langfuse tracing, alerts, and evals in CI ([details](docs/OPERATIONS.md)).

Screening only, not investment advice. Land, politics and existing capital programs are left out of the score on purpose ([why](DESIGN.md#what-the-recommendations-leave-out-on-purpose)).

## Use it from your own AI (MCP)

Ask Claude, Cursor or any MCP client about US airports, and it answers from our data and scoring: the same 6 tools as our chat, every number with its source and as-of date.

**`https://airplumb.live/api/mcp`** (Streamable HTTP). Read-only, no login, 300 requests per hour per visitor.

| Client | How to connect |
|--------|----------------|
| claude.ai or Claude desktop | Settings → Connectors → Add custom connector, paste the address |
| Claude Code | `claude mcp add --transport http airport-plumber https://airplumb.live/api/mcp` |
| Cursor (`~/.cursor/mcp.json`) | `{"mcpServers": {"airport-plumber": {"url": "https://airplumb.live/api/mcp"}}}` |
| VS Code (`.vscode/mcp.json`) | `{"servers": {"airport-plumber": {"type": "http", "url": "https://airplumb.live/api/mcp"}}}` |

**Tools:** `find_airport`, `rank_airports`, `get_airport_profile`, `compare_airports`, `explain_score`, `search_methodology` (method docs). The server calls no model, so your own AI writes the answer.

**Try:** "Rank the New England airports for expansion need and explain the top one."

**Listed in** the [Official MCP Registry](https://registry.modelcontextprotocol.io/v0.1/servers?search=io.github.ddavid37/airport-plumber) as `io.github.ddavid37/airport-plumber`, on [mcptry](https://mcptry.com/servers/io.github.ddavid37/airport-plumber) and on MCPRush:

<a href="https://mcprush.com/to/airport-plumber-mcp"><img width="380" height="200" src="https://mcprush.com/badge/airport-plumber-mcp/card.svg" alt="Airport Plumber MCP server" loading="lazy" /></a>

What each tool returns, more example questions, limits and local use: [docs/MCP.md](docs/MCP.md).

## How it works

```mermaid
flowchart LR
  U[User: chat or voice] --> W[Next.js + MapLibre<br/>Vercel]
  W --> API[FastAPI<br/>Vercel]
  API --> L[Usage limits<br/>20/h per visitor, 2M tokens/day]
  L --> PS[Prompt Shields<br/>Azure Content Safety]
  PS --> A[LangGraph agent]
  A <--> T[5 deterministic tools<br/>scoring in plain code]
  T <--> DB[(Supabase Postgres<br/>snapshots + pgvector)]
  A <--> G[Azure API Management<br/>60 calls/min]
  G <--> M[Azure OpenAI<br/>gpt-4.1-mini]
  A -. fallback .-> M2[Azure direct, then Groq]
  A -.-> LF[Langfuse traces]
  X[Any MCP client<br/>Claude, Cursor, other agents] --> MCP["/api/mcp<br/>MCP server"]
  MCP --> T
```

The model only picks tools and explains. Every number comes from a tool and is checked: a number in the answer that no tool returned is flagged.

## Data and databases

PostgreSQL on Supabase: versioned airport snapshots (every metric with source and date) and the method docs, found by hybrid search (keyword + meaning with pgvector). How and why: [docs/DATABASE.md](docs/DATABASE.md); search and its eval: [docs/RETRIEVAL.md](docs/RETRIEVAL.md).

## Run locally

Needs Python 3.12+ (developed on 3.14) and Node 20+.

```bash
./run.sh
```

Then open http://localhost:3000. The first run installs dependencies and creates `.env`: add the Azure OpenAI settings and/or a free `GROQ_API_KEY` (Groq alone is enough; it also powers voice input).

Try: "Which airports in New England are strong candidates for terminal expansion?", "Compare LA and Santa Ana airport congestion levels.", "What is the percentage of long haul flights out of Anchorage?", "What is the unmet flight demand in SFO and why?", "Review and compare the airports near Washington DC.", "What are the top 5 busiest airports in the US?"

The data snapshot `data/airports.json` is in the repo. To rebuild it: `.venv/bin/python -m backend.pipeline.build` (the first download takes about an hour).

Tests: `.venv/bin/python -m pytest`. Optional database, local model, RAG, tests and evals: [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).

## Docs

| File | What |
|------|------|
| [DESIGN.md](DESIGN.md) | Architecture, scoring method, where AI is used, guardrails, tradeoffs |
| [DATA.md](DATA.md) | Data sources and their limits |
| [docs/DATABASE.md](docs/DATABASE.md) | Tables, embeddings and pgvector, how to see them |
| [docs/RETRIEVAL.md](docs/RETRIEVAL.md) | Hybrid search (keyword + semantic) and its eval |
| [docs/MCP.md](docs/MCP.md) | Using the tools from your own AI |
| [docs/OPERATIONS.md](docs/OPERATIONS.md) | Production stack, CI, configuration |
| [docs/SECURITY_MONITORING.md](docs/SECURITY_MONITORING.md) | Security events to Microsoft Sentinel, KQL detections, attack test |
| [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) | Optional setups, repository layout, tests and evals, v2 history |
| [PROGRESS.md](PROGRESS.md) | How it was built, step by step, with a decision log |
