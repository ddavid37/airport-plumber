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

## Repository

| Folder              | What                                                                 |
| ------------------- | -------------------------------------------------------------------- |
| `backend/pipeline/` | Offline data pipeline: public sources → checked snapshot             |
| `backend/`          | Scoring, agent tools, agent loop, output check, voice, API (FastAPI) |
| `frontend/`         | Next.js app: chat and MapLibre map                                   |
| `data/`, `tests/`   | The data snapshot; 70 tests                                          |

## Tests

```bash
.venv/bin/python -m pytest
```

70 tests, about 1 second (run `./run.sh` once first to create `.venv`). They cover the scoring functions (one test each), the data pipeline and its checks, the agent's tools, the agent loop (provider fallback, retries), the output number check, and the API. No test calls a real model or the internet: external calls are replaced with fakes, so results are fast, free and repeatable. 
