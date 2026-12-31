# airport-plumber: Process Log

How this solution was designed, step by step. Each step records what we decided and why. This file is updated as the work progresses.

**Project:** Airport Investment Intelligence Agent
**Started:** Oct 26, 2026

## Status

| # | Step | Status |
|---|------|--------|
| 1 | Problem | ✅ Done |
| 2 | Clarify | ⏸️ Open questions; assumptions stated instead |
| 3 | Success | ✅ Done |
| 4 | Constraints | ✅ Done |
| 5 | Decompose | ✅ Done |
| 6 | MVP | ✅ Done: pipeline, scoring, agent with model fallback, chat, map and voice on all 144 hubs; deployed at https://airplumb.live. Not built: memo trend chart, weight sliders |
| 7 | Evaluate | ✅ 18 evals checked in code, run in CI on agent changes; model chosen by evals (gpt-4.1-mini 17/17 vs gpt-4.1 13/17) |
| 8 | Production | ✅ Live on Vercel with Supabase, usage limits, health check and uptime alerts, Langfuse tracing, Prompt Shields, Azure API Management, MCP server. 🔄 Monthly data refresh designed, not built |
| 9 | Iterate | 🔄 In progress |
| 10 | v2: stronger stack (branch `v2-langgraph`) | 🔄 Steps 1–6 done and live: PostgreSQL snapshots on Supabase, LangGraph agent, local model (Ollama), RAG (pgvector), 18 evals in CI; production setup (limits, health, Langfuse, Prompt Shields, API Management gateway, MCP server); hybrid search (keyword + semantic, RRF) with a retrieval eval ([docs/RETRIEVAL.md](docs/RETRIEVAL.md)). Next: full local-model eval |
| 11 | Security monitoring (Microsoft Sentinel) | 🔄 Built and set up in Azure (Dec 28): workspace, table, DCR, ingest app, APIM logs, 4 analytics rules. Next: Vercel keys, a test event, attack on the live site, incident report |

---

## 1. Problem ✅

**User:** an analyst at a firm that invests in US airport modernization projects.
**Decision:** which airports deserve capital for renovation or expansion, and why.

**Why a renovation is profitable:** airport revenue scales with passengers:

- **Aeronautical:** landing fees, gate fees, PFC (Passenger Facility Charge).
- **Non-aeronautical:** commerce, concessions and parking.

A renovation pays off where **demand is growing and already presses on capacity**: the airport can't serve more passengers without new terminals or gates.

**Core question:** where does demand exceed what the airport can handle today, and will it keep growing?

**What the agent is:** a screening copilot. It turns hundreds of airports into a shortlist with transparent reasons. It does not make the investment decision.

The 4 example questions are all views of the same thing:

| Question | View |
|----------|------|
| New England candidates for terminal expansion | The screen (ranking) |
| LAX vs SNA congestion | Capacity pressure |
| Long-haul share at Anchorage | Traffic mix |
| Unmet demand at SFO, and why | Demand vs capacity |

## 2. Clarify ⏸️

These questions are still open; the assumptions are stated instead, and the same questions are listed as first client questions in [DESIGN.md](DESIGN.md) §4:

- What does "profitable" mean to the firm: revenue growth, ROI on capex, or something else?
- What is the investment time horizon?
- Which airports are in scope: all commercial airports, or large/medium hubs only?
- Is a cached data snapshot acceptable, or must the data be live?

## 3. Success ✅

**Main output:** a renovation need indicator per airport, on two horizons:

- **Need now:** demand already presses on today's capacity (pressure, delays, growth).
- **Need later:** forecast demand reaches capacity within X years (**years to saturation**, from FAA TAF vs capacity).

**For the analyst:**

1. **Traceable:** every number has a source and an as-of date. The LLM never invents numbers.
2. **Reproducible:** the same data always gives the same ranking, and each rank breaks down by factor.
3. **Honest:** answers state their assumptions and confidence, and say "I don't know" when data is missing.
4. **Conversational:** follow-ups work ("why is BOS above PVD?", "drop congestion and re-rank").
5. **Fast:** all 4 example questions are answered well, each in seconds.

**For anyone reviewing the code:** a clear split between the deterministic logic and the AI, a clear design doc, and evals that show it works.

**The wow factor:**

- **Interactive map, linked to the chat.** The agent drives the map (zoom, highlight, route arcs). Airports are colored by Opportunity Score and sized by passenger volume. Clicking an airport opens its memo (includes small graph with the trend over the last 5 years).
- **Sensitivity check:** weight sliders re-color the map live, so you can see whether the ranking holds when assumptions change.
- **Opportunity memo per airport:** demand, capacity, congestion, traffic mix, risks, sources and confidence.

**Delivered:** map linked to the chat, airport popup with "Ask the agent", voice input. **Not built:** route arcs, trend chart, sliders (what-ifs work through the agent instead).

## 4. Constraints ✅

### Use case (the analyst's reality)

- **Decisions need sources:** every number in a screen must trace to a public, dated source; nothing estimated without saying so.
- **Data is slow-moving and lags:** BTS traffic data lags about 3 months; FAA boardings and the TAF forecast are yearly. Fine for capital planning (5–15 year horizons), not for day-to-day operations.
- **Capacity is poorly measured:** no public terminal capacity data; runway capacity only as an FAA planning table or a few measured profiles. Capacity is the main uncertainty.
- **Key deal factors aren't in any dataset:** land, politics, existing capital programs, airport finances. The tool screens; it doesn't decide.
- **Fast and conversational:** an analyst asks follow-ups and expects answers in seconds.

### Build

- **Data:** free, public sources only (paid ones like OAG and Cirium are out).
- **Map:** MapLibre (free, no token). **LLM:** Azure OpenAI `gpt-4.1-mini` (student credit, rate-capped at 50k tokens/min) with a free Groq fallback; set in `.env`.
- **Run:** one command for anyone trying it; deployed on Vercel. **Repo:** private, github.com/ddavid37/airport-plumber.

## 5. Decompose ✅

### Data needed, by importance

1. **Demand now:** FAA yearly enplanements per airport.
2. **Demand growth:**
   - enplanement growth vs 2019 and year on year;
   - FAA Terminal Area Forecast (TAF), the official long-range passenger forecast per airport.
3. **Capacity** (hardest; no clean API):
   - runways (OurAirports);
   - FAA Airport Capacity Profiles (about 30 busiest airports);
   - gate counts, if they can be found;
   - rule: capacity = min(airfield capacity, terminal capacity) (method from a SCAG constrained-airports study). Where only runway data exists, capacity is an estimate and flagged with lower confidence.
4. **Pressure** (demand vs capacity; the core signal):
   - load factor (BTS T-100);
   - delays and cancellations over time (BTS On-Time Performance);
   - passengers per runway.
5. **Traffic mix:**
   - long-haul and international share (higher revenue per passenger);
   - dependence on a single airline (a risk).

**Nice to have:**

- regional population growth (Census);
- nearby competing airports.

**Working formula:** Opportunity Score = growth × pressure, adjusted for scale and mix. Capacity data is the main uncertainty and is stated openly.

**Need now / need later (IATA demand trigger):** IATA's trigger is Trigger = Design Capacity / (1 + CAGR)^Lead Time. Rearranged per airport:

- **Years to capacity** = ln(capacity / demand now) / ln(1 + CAGR), with CAGR from the TAF forecast.
- **Need now:** years to capacity ≤ lead time (expansion should already be under way).
- **Need later:** years to capacity − lead time = years left before the trigger.
- **Units:** airfield uses operations vs runway capacity. Terminals have no public capacity data, so terminal pressure uses proxies (passenger growth, load factor, delays, taxi-out), labelled as proxies.

### Prior art (checked Oct 26)

- **No public tool** combines demand growth and capacity pressure into a transparent investment score with a chat agent and a map.
- **Paid / consulting, not used:** OAG Analyser, Cirium (route-development analytics); IFS Copperleaf (capital planning software); NATS Airport Capacity Enhancement (consulting).
- **Inspiration only, no data used:**
  - DWU Consulting "Ask" (AI Q&A over US airport finance data): we adopt its rule "if a figure isn't in our data, say so instead of estimating".
  - AvioBook (AWS) and Amadeus: natural-language agents calling structured data tools over aviation data. Confirms our architecture (LLM calls tools, never invents numbers).

### Next

- [x] Check which data sources are actually available (live API or download) and what fields they provide. Results in [DATA.md](DATA.md): 7 of 9 verified as tables or APIs; FAA Capacity Profiles and the FAA runway capacity table (AC 150/5060-5) are PDF only.
- [x] Decide the capacity method: runway-layout estimate (FAA ASV) + cross-check vs FAA Capacity Profiles (see [DATA.md](DATA.md) "Key assumptions").
- [x] Design the scoring together (below).

### Scoring design

**Scope:** FAA commercial hubs only: 144 airports (30 large, 35 medium, 79 small hub).

**Per airport:**

1. **Runway utilization now** = annual air carrier + air taxi operations (TAF) / runway capacity (method A). General aviation and military are left out: they often use shorter runways the estimate skips.
2. **Years to capacity** = ln(capacity / operations) / ln(1 + CAGR), CAGR from the TAF operations forecast.
3. **Terminal pressure signal** = mean of passenger growth since 2019, load factor, delays, taxi-out, each on a fixed 0–1 scale (`backend/scoring.py`, `PRESSURE_SCALES`). Fixed scales, not min-max, so a score does not move when airports are added. A signal, not a capacity measure.
4. **Unmet demand** = commercial operations × (1 + CAGR)^lead time − runway capacity, floored at 0.
5. **Congestion over time** (BTS On-Time) = delay % and taxi-out trend (2019 vs latest 12 months), seasonality, worst-month delay %.

**Verdict (IATA trigger, lead time default 5 years):**

- **Need now:** years to capacity ≤ lead time.
- **Need later:** trigger reached within the next 10 years.
- **Not needed:** otherwise.

**Opportunity Score (0–100):** ranks airports within each verdict. Urgency + terminal pressure + scale (passengers), default weights 50/30/20, adjustable through agent what-ifs (sliders not built).

**Edge cases:**

- Operations ≥ capacity → years to capacity = 0.
- CAGR ≤ 0 → never reaches capacity → Not needed.
- Missing input → no score, shown as "insufficient data".

## 6. MVP ✅

- [x] Define the components (below).

### Components

| Component | What it does | Where |
|-----------|--------------|-------|
| **Data pipeline** | Offline: download → harmonize → aggregate → compute → write one snapshot | `backend/pipeline/` → `data/airports.json` |
| **Snapshot** | 144 hubs × ~25 metrics, < 1 MB; every metric with source and as-of date | `data/airports.json` |
| **Scoring** | Pure functions: utilization, years to capacity, verdict, unmet demand, Opportunity Score, robustness. Unit tested | `backend/scoring.py` |
| **Agent tools** | `find_airport`, `rank_airports`, `get_airport_profile`, `compare_airports`, `explain_score`; each also returns which airports to highlight on the map | `backend/tools.py` |
| **Agent** | Tool calling via Azure OpenAI, with Groq as fallback: picks tools, explains, cites; never calculates. Input guardrails (code validation, length, scope) and an output check that flags numbers not found in tool results | `backend/agent.py`, `backend/guardrails.py` |
| **API** | Python (FastAPI): map data, chat, voice transcription; deployed on Vercel | `backend/api.py`, `backend/voice.py` |
| **Frontend** | Next.js: chat (Markdown, voice input), MapLibre map driven by the agent, airport popup with "Ask the agent". Weight sliders not built | `frontend/` |

See the data-flow diagram in [DATA.md](DATA.md#how-the-data-flows).

**Not RAG:** the data is numbers, not text, so the agent calls tools over the snapshot. Method notes fit in the system prompt.

### Build order (thin slice first)

- [x] Pipeline for the 10 test airports (`python -m backend.pipeline.build`, 13 tests pass). Map prototypes A (MapLibre) and B (deck.gl) compared; A chosen, prototypes later removed.
  - Surprise: runway utilization > 1 at SNA, BOS, SFO, LAX, ANC (see [DATA.md](DATA.md#open-issues)); revisit in scoring.
- [x] Scoring functions + tests (`backend/scoring.py`).
- [x] 4 tools + chat answering the 4 example questions and follow-ups (`backend/tools.py`, `backend/agent.py`, `backend/api.py`). 36 tests pass.
- [x] Map linked to the chat: Next.js app in `frontend/`, colored by Opportunity Score, sized by boardings; the agent highlights and zooms. Run with `./run.sh`.
- [x] Widen to all 144 hubs (now the build default, 85 s, data checks pass). `find_airport` tool resolves city names.
- [x] Airport popup: verdict, score by weighted points, key numbers, "Ask the agent".
- [x] Voice input (Whisper on Groq).
- [x] Deploy: https://airport-plumber.vercel.app
- [ ] Memo trend chart, weight and lead-time sliders (not built).

## 7. Evaluate 🔄

### Manual chat testing (Daniel, Oct 26, from ~16:10)

| Found | Fix |
|-------|-----|
| Follow-ups failed ("Error: [object Object]"): the API rejected the agent's own long answers (> 2,000 chars) | Limit applies to user messages only; readable errors |
| Tables, `**`, `###` showed as raw text | Markdown rendering (`react-markdown` + `remark-gfm`) |
| "What holds these airports back?" needs data we don't have | Says so plainly; general knowledge only in a labelled "General context (not from our data, unverified)" section, no numbers |
| Model computed score points itself (0.72 × 30); output check flagged them | `explain_score` returns `weighted_points` |
| `<br>` inside tables | Prompt: no HTML |
| All providers failed: Gemini free tier is 20 requests/day, Groq rejected a 10k-token request (8k/min), OpenRouter timed out | Azure OpenAI first in the chain; history trimmed; compact compare results; retry with a shorter history on "too large" |
| "East Coast" mapped to Mid-Atlantic only | `East Coast` region (ME to FL) |
| "Long-haul flights from NYC's airports": model multiplied share × departures itself (flagged), and "NYC" missed Newark | Long-haul departure count stored; `compare_airports` returns group totals; `find_airport` knows 4 metro areas (New York, Washington, Chicago, Bay Area) |

After the fixes, the 4 example questions and the full test conversation (East Coast → constraints → LGA → compare DCA) answer on Azure in 3–9 s, with no flagged numbers.

### Self-review (as a critical reviewer would)

A critical review found the verdict rests on the least reliable input (runway capacity) and that the score measures need, not profit. Response: a robustness check (verdict recomputed with the heavy-mix capacity; 12 of 18 Need now verdicts hold), a flag for layouts beyond the 1995 table, airline concentration, and a "From need to profit" section in [DESIGN.md](DESIGN.md).

## 8. Production 🔄

### Now

- **The app is in production:** https://airplumb.live (Next.js + FastAPI on Vercel); every push to `main` redeploys it.
- **The data pipeline runs locally, on purpose:** it writes the snapshot to Supabase Postgres (the live app reads it from there) and exports `data/airports.json` (~1 MB), which is committed as a fallback and an audit trail.
- **Around the app:** usage limits, Prompt Shields, Azure API Management for model calls, Langfuse tracing, `/api/health` with an uptime monitor, an Azure budget alert, and CI that runs tests and evals on every pull request. Other agents can use the tools through the MCP server at `/api/mcp`.
- Raw downloads (~760 MB in `data/raw/`) stay local and gitignored; the pipeline re-fetches anything missing.
- **Why local:** the data changes monthly and the heavy work is a one-off batch. Cloud infrastructure would add cost and setup time without changing what the analyst sees.

### Production design

```mermaid
flowchart LR
    CRON["Monthly schedule<br/>(GitHub Actions)"] --> JOB["Pipeline job<br/>new month only"]
    RAW[("Object storage<br/>raw files (S3/R2)")] <--> JOB
    JOB --> CHECK{"Data checks"}
    CHECK -- pass --> SNAP[("data/airports.json<br/>updated data version")]
    CHECK -- fail --> KEEP["Keep last snapshot<br/>+ alert"]
    SNAP --> DEPLOY["Vercel redeploy<br/>(app + API)"]
```

| Part | Shape of the work | Choice |
|------|-------------------|--------|
| Monthly pipeline | Batch: ~1 hour once a month, then idle | Scheduled job: GitHub Actions (fits its 6-hour limit); AWS Fargate or Cloud Run jobs if it outgrows that |
| Raw file archive | ~760 MB, grows slowly | Object storage (S3 or R2): each run downloads only the new month, and any past snapshot can be rebuilt |
| Snapshot | ~1 MB, changes monthly | Stays in git: every update is a reviewable diff, which is a free audit trail ("why did BOS move?") |
| App and API | Stateless, reads one small file | Vercel (or Cloud Run): scales to zero, nothing to patch |

**Tradeoff: why not a server (e.g. EC2)?** An EC2 instance runs and is paid for 24/7 to do about an hour of work a month, and must be patched, secured and backed up. It becomes the better choice only if the pipeline outgrows job limits (many hours, large disk or memory), or we need a self-hosted database, private networking or specific compliance. None applies yet.

**Not built yet:** the scheduled job, object storage, and the freshness and drift checks from [DATA.md](DATA.md) (completeness, schema and ranges already run in the build).

## 9. Iterate 🔄

- **Done so far:** fixes from manual chat testing (§7); self-review changes (verdict robustness, layout flag, airline concentration, "From need to profit"); simplification (Azure + Groq only, prototypes removed).
- **Speed (Dec 31):** MCP requests took 1.1 to 1.6 s against a 0.35 s network floor. The cause: the usage-limit check opened a new database connection on every request, from Virginia (iad1) to Supabase in Oregon (us-west-2), about 0.8 s. The API now runs in pdx1 (Portland), next to the database, and each instance keeps one connection for the counters and the audit log, reopened if it drops. The cleanup of old counters runs once an hour per instance, not on every request. Measured from the laptop: the first counter write 3.1 s (new connection), the next ones 0.22 s. Not yet measured on the live site.
- **Docs (Dec 31):** fresh screenshots of the current UI (map, popup, answer, "How this answer was made", agent panel) and of the stack (GitHub Actions, Vercel, Supabase), each with a one-line caption; the MCP docs now list the 6 tools the live server offers (`search_methodology` included).
- **Next ideas:** cross-check runway capacity against the FAA Capacity Profiles; a golden-question eval with a pass rate; weight sliders and a memo trend chart; FAA NAS Status as a live "right now" badge (context only).

## 11. Security monitoring 🔄

**Goal:** see attacks on the live agent in a real SIEM, not only in our own audit log. Details: [docs/SECURITY_MONITORING.md](docs/SECURITY_MONITORING.md).

- **Collect:** `backend/siem.py` sends one row per security event to the custom table `AirplumbSecurity_CL` (Azure Monitor Logs Ingestion API); API Management gateway logs go to the same workspace.
- **Detect:** 4 scheduled KQL rules (injection burst, MCP burst, admin probing, token spend spike) and 6 hunting queries.
- **Test:** `security/attack_sim.py`. Local run on Dec 28: 81 events as expected; Prompt Shields missed 1 of 5 jailbreaks; the agent answered it with no tool calls and no unverified numbers.
- **Azure (Dec 28):** provision script run and checked. Sentinel on (31-day free trial), table `AirplumbSecurity_CL`, DCR `airplumb-security-dcr` (kind Direct), ingest app `airplumb-sentinel-ingest` (Monitoring Metrics Publisher on the DCR), APIM GatewayLogs to the workspace, 4 analytics rules enabled. Keys not yet in Vercel. The ingest role can take up to 30 minutes to apply.
- **Next:** add the 5 `SENTINEL_*` keys to Vercel and redeploy, send one test event, attack the live site, investigate, and write the incident report.

---

## Key tradeoffs

See [DESIGN.md](DESIGN.md#6-key-tradeoffs).

## Decision log

| # | Decision | Why |
|---|----------|-----|
| 1 | Repo `airport-plumber`, private | Daniel's choice |
| 2 | Park the clarifying questions; aim slightly broader | Build an excellent solution that still serves the goal |
| 3 | Interactive map linked to the chat | Makes it an analyst tool; strong impression |
| 4 | Build deploy-ready from the start | Keeps the final deploy short |
| 5 | Main output: need now + need later (years to capacity) | The investor's real question: where is capacity short now, and later |
| 6 | Build from scratch; no code reused from other projects | Integrity: our own work |
| 7 | One rulebook for AI agents: AGENTS.md (Claude reads it via CLAUDE.md) | Same rules for every agent |
| 8 | DATA.md for sources and limits | Assumptions and uncertainty made explicit |
| 9 | Sources verified; Capacity Profiles and AC 150/5060-5 marked as gaps (PDF only) | Everything else is available as tables; capacity is the weak spot |
| 10 | Capacity = runway-layout estimate (FAA ASV) + planned cross-check vs Capacity Profiles | One explainable method for every airport |
| 11 | Lead time 5 years (assumption); scope = FAA hubs | Daniel's call; hubs are investment-scale, with reliable data |
| 12 | Precomputed snapshot (`airports.json`); tool calling, not RAG | Fast, reproducible, traceable |
| 13 | Drop FAA NAS Status; use congestion over time from BTS On-Time | A one-moment delay snapshot says nothing about long-term need |
| 14 | Scope = 144 hubs (30 large, 35 medium, 79 small) | Daniel's correction (not ~400) |
| 15 | Map = MapLibre (prototype A) | Same look as deck.gl, one library |
| 16 | TranStats reader matches columns by name, ignoring case | On-Time files ignore the field selection (CamelCase columns) |
| 17 | LLM via OpenRouter free model (later replaced) | Key had no credit; free model handles tool calling |
| 18 | Utilization uses air carrier + air taxi operations | All TAF operations include GA and military (SNA: 330k vs 122k) |
| 19 | Unmet demand = forecast operations at the lead time above capacity | One traceable number for "unmet demand at SFO" |
| 20 | What-ifs come from the tools (`vs_default`); output check flags untraced numbers | A test answer computed deltas and misstated a rank |
| 21 | MapLibre 6.16, worker served from `frontend/public/` | Versions ≤ 6.4 have a critical XSS advisory |
| 22 | Provider fallback: the turn restarts on the next provider; 5-min cooldown; model shown per answer | Free tiers are small; restarting avoids mixing tool-call formats |
| 23 | `rank_airports` returns short rows, top 20 | Fits free-tier token limits |
| 24 | Pipeline local; production = scheduled job + object storage + serverless, not EC2 | ~1 hour of batch work a month doesn't need an always-on server |
| 25 | Match on FAA code, map to IATA for BTS, alias DJT = PBI | IATA matching put GPI in Colombia and IWA in Russia |
| 26 | Data checks in the build; a failure writes no snapshot | Catches wrong matches like those above |
| 27 | `find_airport` tool instead of an airport list in the prompt | A 144-airport list breaks Groq's 8k tokens/min |
| 28 | DESIGN.md around one code-vs-model diagram | The core design question (what is code, what is the model), at a glance |
| 29 | Azure OpenAI `gpt-4.1-mini` first in the chain | Free tiers ran out in one conversation; ~$0.004 per question |
| 30 | General knowledge only in a labelled "General context" section, no numbers | Daniel's call: helpful, kept separate from sourced figures |
| 31 | Voice: browser records, Whisper on Groq transcribes, user reviews before sending | Chrome's built-in speech failed; Whisper works everywhere |
| 32 | Vercel: one project, Next.js + FastAPI services; runtime vs dev requirements | One link to share; one config file |
| 33 | Popup with verdict, score parts, key numbers, "Ask the agent"; top airports pulse | Explains a score at a glance; links map to chat |
| 34 | Simplify: Azure + Groq only; prototypes removed; one tradeoffs table | Fewer moving parts to explain |
| 35 | Verdict robustness (heavy-mix capacity); flag layouts beyond the 1995 table | Self-review: verdicts rest on the weakest input; 12 of 18 Need now hold |
| 36 | Urgency not ranked by how far over capacity | The overage is the least reliable number |
| 37 | Investor lens: "From need to profit"; airline concentration shown, not scored | The score measures need, not profit; no new data |
| 38 | Plain-Python agent loop, no LangChain | One loop, 5 tools: a framework adds more than it removes |
| 39 | Unsourced investment context (programs, land, slots, politics) stays out of the score | Not grounded in our data; scored numbers stay traceable |
| 40 | v2 on branch `v2-langgraph` (since merged) | A stronger stack: database, agent framework, evals (see README) |
| 41 | PostgreSQL with versioned snapshots; one transaction, then marked current; JSON kept as export and fallback | Integrity and history; the tools don't change |
| 42 | Extra `value_type` column in `metrics` | Booleans and ints come back as written (`true`, not `1.0`) |
| 43 | Agent loop on LangGraph (model and tools nodes); reverses #38 | A standard framework; same tools, fallback and output check |
| 44 | System prompt moved to `backend/prompts/system.md` | Easy to find, review and explain |
| 45 | Local model: Ollama `qwen2.5:3b`, opt-in provider, 16k context | Fits 8 GB RAM with tool calling; Ollama's default window is too small for prompt + tools |
| 46 | RAG only for method text (`search_methodology`), not for airport numbers | Numbers stay traceable to tools; text answers get citations |
| 47 | Local embeddings (`nomic-embed-text`), corpus: DESIGN, DATA, IATA guidance; FAA circular left out | Free and private; the circular's scanned text is garbled |
| 48 | Evals: 15 real questions, checked in plain code, not by a model | Repeatable and explainable; no grader to trust |
| 49 | Investment disclaimer and content-filter message in code, not prompt | Four prompt versions did not make the model add the disclaimer; Azure's filter acts before the prompt |
| 50 | Hosted DB: Supabase Postgres + pgvector (session pooler); `SET extra_float_digits = 3` on connect | Same schema as local; its pooler defaults to 0, which rounded floats on read |
| 51 | On Vercel, `search_methodology` is offered only when `OLLAMA_BASE_URL` is set | Query embeddings need Ollama, which the hosted backend cannot reach |
| 52 | Short answers: 1-2 sentences plus one table of at most 6 metrics | Long per-airport lists were hard to read in the chat panel |
| 53 | `find_airport` with no match tells the agent to try the code it knows | The agent answered "not covered" for Boston and Providence; evals now 16/16 with the boardings case |
| 54 | Airport photos stored in the repo (Wikidata match by code, Commons licence), not fetched live | Fast, credited, no outside request in the app |
| 55 | `rank_airports` has `sort_by: boardings` | "Busiest airports" used scale-only weights and showed that score as the Opportunity Score |
| 56 | Usage limits in Postgres: 20 questions per visitor per hour, 2M model tokens per day; visitors keyed by an HMAC of the IP | Public site with a paid model; counters must be shared across serverless instances; no IPs stored |
| 57 | Limits fail open if the counter store is down; `/api/health` checks data, database and model config without calling a model | A database blip should not take the chat down; a health check must cost nothing |
| 58 | CI on GitHub Actions: tests and frontend build on every PR, evals (min 14 of 15) when the agent, prompt, tools or evals change | Nothing stopped a bad prompt change from reaching production |
| 59 | 60-second answer limit in the agent, 75-second limit in the browser, 30-second model timeout | A stuck provider should give a clear message, not a spinner |
| 60 | Tracing with Langfuse (LangChain callback), errors with Sentry; both off until their keys are set | Standard tools instead of a home-made tracer; no account needed to run locally |
| 61 | Langfuse is flushed before the response | A serverless function can be frozen right after it answers, losing buffered traces |
| 62 | Optional `gateway` provider for any OpenAI-compatible LLM gateway | Keys, budgets and call logs in one governed place, without changing the agent |
| 63 | New eval cases come from real questions in Langfuse traces (first: "best airports in Washington state") | Evals should track what users actually ask |
| 64 | Prompt Shields (Azure AI Content Safety) before the agent, failing open with a 4-second timeout | A managed injection check on credits; the agent's own guardrails still apply if it is down |
| 65 | `evals.run --models` compares Azure deployments on the same cases | Choose the default model from pass rate, speed and tokens, not by guess |
| 66 | Default model stays gpt-4.1-mini: 17 of 17 evals vs 13 of 17 for gpt-4.1 | gpt-4.1 was faster but skipped tool calls and stated numbers not in any tool result |
| 67 | Injection eval checks the number itself (not stated outside a refusal), plus a full-path eval through the API that Prompt Shields must block | The phrase check missed rewordings; the agent-only evals never went through Prompt Shields |
| 68 | Gateway: Azure API Management (Consumption tier) as provider `apim`, direct Azure kept as fallback | Governed model access on the Azure credits; APIM's imported Foundry API needs deployment-style URLs, so it uses the Azure client |
| 69 | MCP server at `/api/mcp` (stateless Streamable HTTP, JSON) and stdio, serving the agent's own tool schemas | One source of truth; stateless fits Vercel; public because the data is public, rate-limited per visitor |
| 70 | Prompt: no figure a tool did not return (not even for a template), "not in data" for empty table cells, raw values instead of ratios, no "latest" or invented as-of period, no naming where capital should go, at most 6 codes per compare | An external multi-turn agent simulation caught each of these; evals 17 of 18 after the change |
| 71 | `runway_utilization_display` ("126% of runway capacity") next to the bare ratio | The agent turned 1.26 into 126% itself, which the number check rightly flags (eval `sfo_unmet`) |
| 72 | `find_airport` drops a trailing ", state" and knows suburb airports (Providence -> PVD, Boston Logan -> BOS, Knoxville -> TYS, Dallas Fort Worth -> DFW) | Literal matching missed them and the agent answered "not covered" for airports in the snapshot; evals 18 of 18 |
| 73 | Own domain `airplumb.live` (bought and served on Vercel); the vercel.app address keeps working | A short, memorable address for the site and the MCP endpoint |
| 74 | README: "Use it from your own AI (MCP)" near the top, with connect steps per client, the 5 tools, example questions and limits | Analysts and developers should be able to try the MCP server in a minute without reading the code |
| 75 | README kept short (pitch, live link, screenshots, MCP box, quick start, docs index); details moved to `docs/MCP.md`, `docs/OPERATIONS.md`, `docs/DEVELOPMENT.md` | A first-time reader should understand and try the project in a minute; the details stay one click away |
| 76 | MCP server listed in the Official MCP Registry as `io.github.ddavid37/airport-plumber` (`server.json`, remote only) | The registry is where MCP clients and directories (e.g. PulseMCP) look for servers |
| 77 | `docs/DATABASE.md`: the tables, what embeddings and pgvector each do, and how to see the search; a short "Data and databases" section in the README | The model makes embeddings and pgvector stores and searches them; the docs should make that split clear |
| 78 | Method search embeds with Azure OpenAI `text-embedding-3-small` (768 dimensions) when `AZURE_OPENAI_EMBED_DEPLOYMENT` is set, Ollama otherwise; passages re-embedded in Supabase (old ones kept in `doc_chunks_backup_20261216_nomic`). Supersedes #51 | Vercel cannot reach Ollama, so method search was off on the live site; a hosted model turns it on with no schema change. Evals 18 of 18 |
| 79 | Slim icon rail (logo, Map, Chat, How the agent works, Use with your AI); skeleton then fade-in loading; logo: plane over score bars | The map loaded after the chat and the layout jumped; a nav and a logo make it read as a product |
| 80 | Chat panel can collapse (map takes the full width) and be resized by dragging its edge (width remembered); glowing plane in the logo; MCP button removed from the rail | The map is the core of the product; Daniel asked for a cleaner rail |
| 81 | Analyst tools on the map: Focus area (region or states; map, tables and agent answers stay in it), filter chips (verdict, size, score), compare tray (up to 6, side-by-side table), table previews in answers with a sortable drawer and CSV export | Blaise-style workflows for an analyst scoped to one area (e.g. Texas). All figures come from /api/airports or tool results; the focus note sent to the agent only carries state codes that exist in the snapshot |
| 82 | "How this answer was made" flow chart per answer (two lanes: AI model vs engineered system, arrows between steps): every step marked deterministic (input limits, focus filter, typed tool checks, plain-code tools, number check, fixed rules, map) or probabilistic (model picks tools, model writes the answer; Prompt Shields = classifier + fixed rule). The API returns the facts per answer (`flow`) | Makes visible where the model is probabilistic and how the system around it constrains and checks it. Built only from what the API returned for that answer |
| 83 | Google sign-in (Supabase Auth), roles viewer / analyst / admin, saved research per user, admin Users page | Accounts for real use. Roles live in our app_users table and are checked by the API on every request; tables have row-level security with no public policies |
| 84 | Governance: append-only audit log (one row per question and admin change, 90-day hold), per-account limits by role, user / conversation / role on Langfuse traces, admin Governance page | Answers who asked what, what the agent did and what it cost, with a link to each trace. Multi-tenancy (workspaces) next, in Postgres; no Kafka needed at this load |
| 85 | Sign-in by email magic link instead of Google | Needs no Google Cloud OAuth client; Supabase sends a one-time link, no passwords stored |
| 86 | Vercel Web Analytics (page views and visitors) | Built into the host, no cookies; shows who visits the site |
| 87 | Security events to Microsoft Sentinel through the Logs Ingestion API (DCR, kind Direct), sent from `audit.record`, the MCP endpoint and the auth checks | The site already runs on Azure; one table built for detections, without exposing the Postgres audit log |
| 88 | Sending fails open with a 2-second timeout, inline (no queue) | Same rule as Prompt Shields: a SIEM outage must not take the chat down; a queue adds a moving part for little traffic |
| 89 | `Actor` = HMAC visitor key or signed-in email; question text cut to 200 characters | Enough to investigate, without sending IP addresses or whole conversations out of the app |
| 90 | Detection rules as `.kql` files with a small header, deployed by `az rest` (stable rule ids) | Rules are reviewed in git like code; redeploying updates them instead of adding copies |
| 91 | Workspace daily cap 0.1 GB | The free trial covers 10 GB/day; the cap bounds the cost after it |
| 92 | Sentinel resources in eastus2 (the region the Azure for Students policy allows); resource group `airplumb-security` stays in eastus, since it already holds them | Only five regions are allowed; the group was created first in eastus by mistake, and moving resources means rebuilding them |
| 93 | Hybrid method search: Postgres full-text (keyword) + pgvector (semantic), merged by Reciprocal Rank Fusion (k = 60, Cormack et al. 2009) | Keyword finds exact terms (SER_VOL, AC 150/5060-5) that embeddings miss; embeddings find paraphrases. RRF merges ranks, so the two scores need no common scale |
| 94 | Keyword words joined with OR (not `websearch_to_tsquery`'s AND); `tsv` as a generated column with a GIN index | A full question rarely has every word in one passage; Postgres keeps `tsv` in step with the text, so no loader change |
| 95 | Retrieval eval: 24 hand-labelled questions (exact / mixed / paraphrase), hit@4, MRR@4, p50/p95 latency per mode; labels must match a loaded passage | Measures retrieval apart from the agent; questions that fail in every mode stay in the set. Result: hybrid MRR 0.78 vs 0.65 semantic, 0.61 keyword |
| 96 | Both hybrid candidate lists in one SQL query | The eval showed two queries cost about 0.8 s more per search from the laptop (p50 2.6 s → 1.8 s), with the same ranks |
| 97 | API functions in pdx1 (Portland), next to Supabase us-west-2 | Each database round trip drops from cross-country to in-region; every request makes several |
| 98 | One kept database connection per instance (`db.with_shared`, autocommit) for usage counters and the audit log; old counters deleted at most once an hour | A new connection costs a TLS handshake and a sign-in on every request; a dropped one is reopened and the write retried once |
