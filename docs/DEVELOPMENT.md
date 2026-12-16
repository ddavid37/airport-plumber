# Development: local setup, repository, tests and evals

## Optional local setups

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

Needs the database and an embedding model: Azure (`AZURE_OPENAI_EMBED_DEPLOYMENT` in `.env`) or local Ollama (`ollama pull nomic-embed-text`). Then `.venv/bin/python -m backend.rag` loads 43 passages from DESIGN.md, DATA.md and the IATA demand-trigger guidance. The agent then answers method questions ("how is runway capacity estimated?") with cited passages. How it works and how to see it: [DATABASE.md](DATABASE.md).

## Repository

| Folder              | What                                                                 |
| ------------------- | -------------------------------------------------------------------- |
| `backend/pipeline/` | Offline data pipeline: public sources → checked snapshot             |
| `backend/db/`       | PostgreSQL schema, snapshot save/load, seed script                   |
| `backend/`          | Scoring, tools, agent (LangGraph), output check, API, usage limits, Prompt Shields, MCP server, tracing, voice |
| `frontend/`         | Next.js app: chat and MapLibre map                                   |
| `data/`, `tests/`, `evals/` | The data snapshot (JSON export); 106 tests; 18 evals and their results |
| `.github/workflows/` | CI: tests, frontend build, evals                                   |

## Tests and evals

```bash
.venv/bin/python -m pytest
```

106 tests (plus 5 that need a database), a few seconds (run `./run.sh` once first to create `.venv`). They cover the scoring functions (one test each), the data pipeline and its checks, the agent's tools, the agent graph (provider fallback, tool rounds), the output number check, the API, usage limits and the health check, the database (round trip and rollback) and RAG search; the 5 database tests skip when no database is reachable. No test calls a real model or the internet: external calls are replaced with fakes, so results are fast, free and repeatable.

**Evals** (real models, so not part of the tests): `.venv/bin/python -m evals.run --provider azure` runs 18 real questions through the agent and checks each answer in code (not by another model): the right tool, the right airports on the map, required or forbidden phrases, and no number that a tool did not return. They cover analysis, follow-ups, data limits, safety (off-topic, investment advice, prompt injection, Prompt Shields end to end), the RAG search, and questions taken from real use in Langfuse. Latest on `gpt-4.1-mini`: 18 of 18 (2026-12-16, `evals/results/2026-12-16-azure.md`). `--models a,b` compares deployments (`evals/results/2026-12-03-models.md`).

**CI** (`.github/workflows/ci.yml`): tests and a frontend build on every pull request; evals too when the agent, its prompt, tools or evals change (at least 14 must pass; the RAG and Prompt Shields cases skip without a database or Content Safety keys).

## History: v2: a stronger stack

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

Back to the [README](../README.md).
