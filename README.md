# airport-plumber: Airport Investment Intelligence Agent

## Live demo

[https://airport-plumber.vercel.app/](https://airport-plumber.vercel.app/)

![Chat and map: comparing the Washington DC airports](screenshots/chat-and-map.jpg)

![Airport popup: verdict, score breakdown and "Ask the agent"](screenshots/map-popup.jpg)

A screening copilot for analysts at a firm that invests in US airport modernization. It finds the airports where passenger and flight demand already presses on (or will soon exceed) capacity, which is where a renovation or expansion is most likely to pay off, and explains why.

- **Deterministic scoring** of the 144 FAA hub airports: a verdict (Need now / Need later / Not needed) and an Opportunity Score, every number with source and date.
- **Chat agent** that picks tools and explains; it never calculates.
- **Interactive map** linked to the chat, with an airport popup and "Ask the agent".
- **Voice input** (speech to text).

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

Try: "Which airports in New England are strong candidates for terminal expansion?", "Compare LA and Santa Ana airport congestion levels.", "What is the percentage of long haul flights out of Anchorage?", "What is the unmet flight demand in SFO and why?"

The data snapshot `data/airports.json` is in the repo. To rebuild it: `.venv/bin/python -m backend.pipeline.build` (the first download takes about an hour).

### With the database (optional)

Without `DATABASE_URL` the app reads `data/airports.json`. To read from PostgreSQL instead (needs Docker):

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

Needs the database and Ollama: `ollama pull nomic-embed-text`, then `.venv/bin/python -m backend.rag` loads 39 passages from DESIGN.md, DATA.md and the IATA demand-trigger guidance. The agent then answers method questions ("how is runway capacity estimated?") with cited passages.

## Repository

| Folder              | What                                                                 |
| ------------------- | -------------------------------------------------------------------- |
| `backend/pipeline/` | Offline data pipeline: public sources → checked snapshot             |
| `backend/db/`       | PostgreSQL schema, snapshot save/load, seed script                   |
| `backend/`          | Scoring, agent tools, agent (LangGraph), output check, voice, API    |
| `frontend/`         | Next.js app: chat and MapLibre map                                   |
| `data/`, `tests/`   | The data snapshot (JSON export); 87 tests, evals                            |

## Tests

```bash
.venv/bin/python -m pytest
```

95 tests, a few seconds (run `./run.sh` once first to create `.venv`). They cover the scoring functions (one test each), the data pipeline and its checks, the agent's tools, the agent graph (provider fallback, tool rounds), the output number check, the API, usage limits and the health check, the database (round trip and rollback) and RAG search; the 5 database tests skip when no database is reachable. No test calls a real model or the internet: external calls are replaced with fakes, so results are fast, free and repeatable.

**Evals** (real models, so not part of the tests): `.venv/bin/python -m evals.run --provider azure` runs 18 questions through the agent and checks the answers in code. Latest for `gpt-4.1-mini`: 17 of 17 run without Prompt Shields keys; model comparison in `evals/results/2026-12-03-models.md` (gpt-4.1-mini 17 of 17, gpt-4.1 13 of 17) (see `evals/results/`).

**CI** (`.github/workflows/ci.yml`): tests and a frontend build on every pull request; evals too when the agent, its prompt, tools or evals change (at least 14 must pass; the RAG and Prompt Shields cases skip without a database or Content Safety keys).

## Running it for real users

- **Usage limits:** 20 questions per visitor per hour and 2M model tokens per day (`CHAT_QUESTIONS_PER_HOUR`, `CHAT_TOKENS_PER_DAY`). Counters live in Postgres so all server instances share them; visitors are keyed by an HMAC of their IP, which is never stored. Over a limit, the chat says when to come back.
- **Health:** `GET /api/health` checks the data, the database and the model configuration without calling a model (free to poll from an uptime monitor). It returns 503 when something is wrong.
- **Tracing:** with `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` set, every answer becomes a Langfuse trace (each model and tool call, tokens, timing). **Errors:** with `SENTRY_DSN` set, unhandled errors go to Sentry (no request bodies or IPs).
- **Prompt Shields (optional):** with `AZURE_CONTENT_SAFETY_ENDPOINT` and `AZURE_CONTENT_SAFETY_KEY` set, each question is checked for prompt injection and jailbreaks before the agent runs; flagged ones get a refusal without a model call. If the check is slow or down, the question goes through.
- **Model comparison:** `.venv/bin/python -m evals.run --models gpt-4.1-mini,gpt-4.1` runs the evals on each Azure deployment and writes one table to `evals/results/`.
- **Azure API Management gateway:** with `APIM_ENDPOINT` and `APIM_KEY` set and `LLM_PROVIDERS=apim,azure,groq`, model calls go through APIM (token limits, keys, call logs), with direct Azure as the fallback.
- **LLM gateway (optional):** any OpenAI-compatible gateway (Portkey, LiteLLM, Vercel AI Gateway) can be put first in `LLM_PROVIDERS` as `gateway`, to govern keys, budgets and logs in one place.
- **Failures:** answers stop after 60 seconds; when no model is available the API returns 503 and the chat shows a "Try again" button.

## Interview feedback and v2

Feedback from HR after the interview (Oct 2026): the presentation was strong, at a level suited to real stakeholders and customers; the technical stack was not sufficient. The points below are my own reading of the interview, not a list I was given.

| Point | Source | v2 change | Status |
|-------|--------|-----------|--------|
| Data stored in a JSON file, not a database | Interviewer's question about storage | PostgreSQL with versioned snapshots; the pipeline writes in one transaction | ✅ Step 1 (local) |
| Unclear answer about the agent's system prompt | My answer in the interview | System prompt in its own file (`backend/prompts/system.md`), described in DESIGN.md §5 | ✅ Step 2 |
| No agent framework | My own review after the interview | Agent loop rebuilt on LangGraph (model and tools nodes) | ✅ Step 2 |
| No evaluation of the agent | My own goal | 15 eval cases checked in code; they found two gaps, now fixed in code | ✅ Step 5 |
| No vector database | My own goal, not from the interview | pgvector in the same Postgres; RAG tool `search_methodology` over the method docs | ✅ Step 4 |

The product stays the same: same scoring, same 5 tools, same guardrails.
