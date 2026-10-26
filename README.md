# airport-plumber: Airport Investment Intelligence Agent

The goal is to help analysts find the US airports where renovation or expansion would be most profitable. The agent draws on public aviation data and ranks airports with deterministic scoring. Analysts explore the results through a chat agent and an interactive map.

## Run

Needs Python 3.12+ and Node 20+.

```bash
./run.sh
```

Then open http://localhost:3000. The first run installs dependencies and creates `.env`: add the Azure OpenAI settings and/or a free `GROQ_API_KEY` there (Groq alone is enough; it also powers voice input). The data snapshot `data/airports.json` is in the repo; to rebuild it, run `python -m backend.pipeline.build` (the first download takes about an hour).

## Tests

```bash
.venv/bin/python -m pytest
```

70 tests, about 1 second (run `./run.sh` once first to create `.venv`). They cover the scoring functions (one test each), the data pipeline and its checks, the agent's tools, the agent loop (provider fallback, retries), the output number check, and the API. No test calls a real model or the internet: external calls are replaced with fakes, so results are fast, free and repeatable.

## Deploy (Vercel)

One Vercel project, two services ([vercel.json](vercel.json)): the Next.js app (`frontend/`) and the FastAPI backend (`backend.api:app`). Requests to `/api/*` go to the backend, everything else to the frontend. Set the LLM keys from `.env.example` as Vercel environment variables. The backend installs only `requirements.txt` (runtime); `requirements-dev.txt` adds the pipeline and tests. See [PROGRESS.md](PROGRESS.md) for the step-by-step plan and status.

Design (scoring, AI use, tradeoffs): [docs/DESIGN.md](docs/DESIGN.md).

Data sources and their limits: [DATA.md](DATA.md).
