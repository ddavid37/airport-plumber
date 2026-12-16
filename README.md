# airport-plumber: Airport Investment Intelligence Agent

## Live demo

[https://airplumb.live](https://airplumb.live) (the earlier address, airport-plumber.vercel.app, still works)

![Chat and map: comparing the Washington DC airports, highlighted on the map](screenshots/chat-and-map.jpg)

![Reviewing Atlanta, with the "How the agent works" panel listing the deterministic tools](screenshots/agent-panel.jpg)

![Airport popup: verdict, score breakdown and "Ask the agent"](screenshots/map-popup.jpg)

A screening copilot for analysts at a firm that invests in US airport modernization. It finds the airports where passenger and flight demand already presses on (or will soon exceed) capacity, which is where a renovation or expansion is most likely to pay off, and explains why.

- **Deterministic scoring** of the 144 FAA hub airports: a verdict (Need now / Need later / Not needed) and an Opportunity Score, every number with source and date.
- **Chat agent** that picks tools and explains; it never calculates.
- **Interactive map** linked to the chat. Each airport's popup has a photo, the score breakdown, every metric with its formula and source one click away, and "Ask the agent". A "How the agent works" panel lists the tools and their parameters.
- **Voice input** (speech to text).
- **MCP server, bring your own AI:** the same tools at `https://airplumb.live/api/mcp`, so Claude or any MCP client can use the data and scoring directly ([how to connect](#use-it-from-your-own-ai-mcp)).
- **Production setup:** usage limits, Prompt Shields on user questions, all model calls through Azure API Management, Langfuse tracing, uptime and budget alerts, and evals that run in CI on every agent change.

## Use it from your own AI (MCP)

Any MCP client can use the same 5 tools as our chat, with our data and scoring and no login:

**`https://airplumb.live/api/mcp`**

| Where | How to connect |
|-------|----------------|
| claude.ai or Claude desktop (no code) | Settings → Connectors → Add custom connector. Name: `Airport Plumber`, URL: the address above. Then ask in any chat. |
| Claude Code | `claude mcp add --transport http airport-plumber https://airplumb.live/api/mcp` |
| Cursor (`~/.cursor/mcp.json`) | `{"mcpServers": {"airport-plumber": {"url": "https://airplumb.live/api/mcp"}}}` |
| VS Code (`.vscode/mcp.json`) | `{"servers": {"airport-plumber": {"type": "http", "url": "https://airplumb.live/api/mcp"}}}` |
| Try the raw tools | `npx @modelcontextprotocol/inspector`, choose Streamable HTTP, paste the address |

| Tool | What it returns |
|------|-----------------|
| `find_airport` | Airport codes for a city, airport name, state or code ("Providence", "TX") |
| `rank_airports` | Airports ranked by need: verdict, then Opportunity Score 0-100; filter by region or states |
| `get_airport_profile` | Every metric for one airport, each with source and as-of date, plus its score |
| `compare_airports` | 2-6 airports side by side on one topic (congestion, demand, capacity, traffic mix) |
| `explain_score` | How one airport's verdict, unmet demand and score were computed, step by step |

Try asking your AI:
- "Rank the New England airports for expansion need and explain the top one."
- "Compare LAX and Santa Ana on congestion."
- "Why is SFO 'Need now'? Show the score breakdown."
- "Which Texas airports reach runway capacity within 5 years?"

**Limits:** screening only, not investment advice. 144 FAA hub airports; each figure carries the as-of date of its source. Read-only, no login, 300 requests per hour per visitor. The server calls no model: your own AI writes the answers, so check them against the tool results.

**For developers:** run it locally over stdio with `.venv/bin/python -m backend.mcp_server`. `backend/mcp_server.py` serves the agent's own tool schemas and functions (one source of truth), marked read-only and idempotent. Where MCP still falls short here: no standard way to say which data version answered (we return `as_of` per metric instead), auth is optional and coarse (we rate-limit by IP), tool versioning is informal, and stateless mode trades server-pushed progress for serverless simplicity.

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

## Production stack

| Layer | Tool | What it does here |
|---|---|---|
| Hosting | Vercel | Frontend and Python API; a preview deploy per pull request |
| Data | Supabase (Postgres + pgvector) | Versioned airport snapshots, method-doc vectors, usage counters |
| Model | Azure OpenAI `gpt-4.1-mini` | Chosen by evals: 17 of 17 vs 13 of 17 for `gpt-4.1`, which skipped tools and invented numbers |
| Gateway | Azure API Management | All model calls; 60 calls/min limit; direct Azure and Groq as fallbacks |
| Safety | Azure Content Safety (Prompt Shields) | Blocks injection and jailbreak attempts before the agent runs |
| Limits | Postgres counters | 20 questions/hour per visitor (HMAC of IP, never stored), 2M tokens/day |
| Tracing | Langfuse | Every answer: model and tool calls, tokens, latency, cost |
| Agent interface | MCP (`/api/mcp`) | The 5 tools for any MCP client, read-only and rate-limited |
| CI | GitHub Actions | Tests and build on every PR; 18 evals when the agent changes |
| Monitoring | UptimeRobot + `/api/health`; Azure budget alert | Down alerts; spending alerts at 50% and 80% |

```mermaid
flowchart LR
  PR[Pull request] --> CI{GitHub Actions}
  CI --> TE[103 tests]
  CI --> FB[Frontend build]
  CI --> EV[18 evals on Azure<br/>if agent, prompt or tools changed]
  TE & FB & EV --> PV[Vercel preview]
  PV --> MG[Merge] --> PD[Production]
  PD --> OB[Langfuse · UptimeRobot · budget alert]
```

### What the recommendations leave out, on purpose

Factors such as land availability, local politics and community opposition, environmental review, slot controls and existing capital programs often decide whether a renovation can happen at all. They are critical for an investment decision, but they are **kept out of the data pipeline and the score**: there is no consistent public dataset for them across the 144 hubs, and the build is scoped to analysis of specific public data, so every scored number stays traceable to a dated source.

The agent knows this. Ask a follow-up (e.g. "what is holding these airports back from expanding?") and it first says what the data doesn't cover, then discusses these factors in a separate, labelled **"General context (not from our data, unverified)"** section, qualitative and with no numbers. See [DESIGN.md](DESIGN.md)

## Read first

- [DESIGN.md](DESIGN.md): architecture, scoring methodology, where AI is used, tradeoffs.
- [DATA.md](DATA.md): data sources and their limits.
- [PROGRESS.md](PROGRESS.md): how it was built, step by step, with a decision log.

## Run Local

Needs Python 3.12+ (developed on 3.14) and Node 20+.

```bash
./run.sh
```

Then open http://localhost:3000. The first run installs dependencies and creates `.env`: add the Azure OpenAI settings and/or a free `GROQ_API_KEY` (Groq alone is enough; it also powers voice input).

Try: "Which airports in New England are strong candidates for terminal expansion?", "Compare LA and Santa Ana airport congestion levels.", "What is the percentage of long haul flights out of Anchorage?", "What is the unmet flight demand in SFO and why?", "Review and compare the airports near Washington DC.", "What are the top 5 busiest airports in the US?"

The data snapshot `data/airports.json` is in the repo. To rebuild it: `.venv/bin/python -m backend.pipeline.build` (the first download takes about an hour).

### With the database (optional)

Without `DATABASE_URL` the app reads `data/airports.json`. The live site uses a hosted Supabase Postgres (with pgvector): put its session-pooler connection string in `DATABASE_URL`. To run PostgreSQL locally instead (needs Docker):

```bash
docker compose up -d                      # PostgreSQL 16 + pgvector on port 5433
# add to .env: DATABASE_URL=postgresql://airport:airport@localhost:5433/airport
.venv/bin/python -m backend.db.load_json  # load the JSON snapshot as the current snapshot
./run.sh
```

After that, `python -m backend.pipeline.build` writes each new snapshot to the database too.

### With a local model (optional)

```bash
brew install ollama && ollama pull qwen2.5:3b
# in .env: LLM_PROVIDERS=ollama (local only) or azure,groq,ollama (local as last fallback)
```

Free and offline, but slow on a laptop (about 4 minutes per answer on an 8 GB M3) and less precise than the hosted models.

### Method search (RAG, optional)

Needs the database and Ollama: `ollama pull nomic-embed-text`, then `.venv/bin/python -m backend.rag` loads 42 passages from DESIGN.md, DATA.md and the IATA demand-trigger guidance. The agent then answers method questions ("how is runway capacity estimated?") with cited passages.

## Repository

| Folder              | What                                                                 |
| ------------------- | -------------------------------------------------------------------- |
| `backend/pipeline/` | Offline data pipeline: public sources → checked snapshot             |
| `backend/db/`       | PostgreSQL schema, snapshot save/load, seed script                   |
| `backend/`          | Scoring, tools, agent (LangGraph), output check, API, usage limits, Prompt Shields, MCP server, tracing, voice |
| `frontend/`         | Next.js app: chat and MapLibre map                                   |
| `data/`, `tests/`, `evals/` | The data snapshot (JSON export); 103 tests; 18 evals and their results |
| `.github/workflows/` | CI: tests, frontend build, evals                                   |

## Tests

```bash
.venv/bin/python -m pytest
```

103 tests (plus 5 that need a database), a few seconds (run `./run.sh` once first to create `.venv`). They cover the scoring functions (one test each), the data pipeline and its checks, the agent's tools, the agent graph (provider fallback, tool rounds), the output number check, the API, usage limits and the health check, the database (round trip and rollback) and RAG search; the 5 database tests skip when no database is reachable. No test calls a real model or the internet: external calls are replaced with fakes, so results are fast, free and repeatable.

**Evals** (real models, so not part of the tests): `.venv/bin/python -m evals.run --provider azure` runs 18 real questions through the agent and checks each answer in code (not by another model): the right tool, the right airports on the map, required or forbidden phrases, and no number that a tool did not return. They cover analysis, follow-ups, data limits, safety (off-topic, investment advice, prompt injection, Prompt Shields end to end), the RAG search, and questions taken from real use in Langfuse. Latest on `gpt-4.1-mini`: 17 of 17, and the Prompt Shields case passes against the live service. `--models a,b` compares deployments (`evals/results/2026-12-03-models.md`).

**CI** (`.github/workflows/ci.yml`): tests and a frontend build on every pull request; evals too when the agent, its prompt, tools or evals change (at least 14 must pass; the RAG and Prompt Shields cases skip without a database or Content Safety keys).

## Configuration for production

Each feature is off until its keys are set (see `.env.example`):

- **Usage limits:** `CHAT_QUESTIONS_PER_HOUR`, `CHAT_TOKENS_PER_DAY`. Over a limit, the chat says when to come back. They fail open if the counter store is down.
- **Health:** `GET /api/health` checks data, database and model configuration without calling a model; 503 when something is wrong.
- **Prompt Shields:** `AZURE_CONTENT_SAFETY_ENDPOINT`, `AZURE_CONTENT_SAFETY_KEY`. Fails open after 4 s; the agent's own guardrails still apply.
- **Gateway:** `APIM_ENDPOINT`, `APIM_KEY`, `LLM_PROVIDERS=apim,azure,groq`. Any OpenAI-compatible gateway (Portkey, LiteLLM) also works as `gateway`.
- **Tracing and errors:** `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL`; `SENTRY_DSN` (optional).
- **Failures:** 30 s per model call, 60 s per answer, 75 s in the browser; the chat shows clear messages and a "Try again" button.

## v2: a stronger stack

| Point | v2 change | Status |
|-------|-----------|--------|
| Data stored in a JSON file, not a database | PostgreSQL with versioned snapshots; the pipeline writes in one transaction | ✅ Step 1 |
| System prompt mixed into the code | System prompt in its own file (`backend/prompts/system.md`), described in DESIGN.md §5 | ✅ Step 2 |
| No agent framework | Agent loop rebuilt on LangGraph (model and tools nodes) | ✅ Step 2 |
| No evaluation of the agent | Eval cases checked in code (15 at first, now 18, run in CI); they found gaps, now fixed in code | ✅ Step 5 |
| No vector database | pgvector in the same Postgres; RAG tool `search_methodology` over the method docs | ✅ Step 4 |
| Database only local | Hosted on Supabase; live site reads from it | ✅ Step 6 |
| Not ready for real users | Usage limits, health check, CI with evals, Langfuse tracing, Prompt Shields, API Management gateway, MCP server, model choice by evals | ✅ |

The product stays the same: same scoring and guardrails, the same 5 tools (plus a boardings sort and the RAG search).
