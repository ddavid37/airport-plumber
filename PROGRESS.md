# airport-plumber: Process Log

How this solution was designed, step by step. Each step records what we decided and why. This file is updated as the work progresses.

**Assignment:** Airport Investment Intelligence Agent (Wonderful take-home)
**Started:** Oct 26, 2026, 09:00 · **Due:** Oct 27, 2026, 09:00

## Status

| # | Step | Status |
|---|------|--------|
| 1 | Problem | ✅ Done |
| 2 | Clarify | ⏸️ Not sent; assumptions stated instead |
| 3 | Success | ✅ Done |
| 4 | Constraints | ✅ Done |
| 5 | Decompose | ✅ Done |
| 6 | MVP | ✅ Done: pipeline, scoring, agent with model fallback, chat, map and voice on all 144 hubs; deployed at https://airport-plumber.vercel.app. Not built: memo trend chart, weight sliders |
| 7 | Evaluate | 🔄 In progress: manual chat testing round done |
| 8 | Production | 🔄 App live on Vercel (redeploys on every push); monthly data refresh designed, not built |
| 9 | Iterate | 🔄 In progress |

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

These questions were not sent; the assumptions are stated instead, and the same questions are listed as first client questions in [DESIGN.md](DESIGN.md) §4:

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

**For the reviewers:** a clear split between the deterministic logic and the AI, a clear design doc, and evals that show it works.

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

### Build (take-home)

- **Time:** 24 hours. **Data:** free, public sources only (paid ones like OAG and Cirium are out).
- **Map:** MapLibre (free, no token). **LLM:** Azure OpenAI `gpt-4.1-mini` (student credit, rate-capped at 50k tokens/min) with a free Groq fallback; set in `.env`.
- **Run:** one command for a reviewer; deployed on Vercel. **Repo:** private, github.com/ddavid37/airport-plumber.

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
- **Other candidates' repos:** 30+ public repos for this same assignment exist on GitHub. We do not open or use them (see Decision log).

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

### Self-review (as an interviewer would)

A critical review found the verdict rests on the least reliable input (runway capacity) and that the score measures need, not profit. Response: a robustness check (verdict recomputed with the heavy-mix capacity; 12 of 18 Need now verdicts hold), a flag for layouts beyond the 1995 table, airline concentration, and a "From need to profit" section in [DESIGN.md](DESIGN.md).

## 8. Production 🔄

### Now

- **The app is in production:** https://airport-plumber.vercel.app (Next.js + FastAPI on Vercel); every push to `main` redeploys it.
- **The data pipeline runs locally, on purpose:** it runs once, and writes `data/airports.json` (~1 MB at 144 hubs), which is committed. The app reads only that file.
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
- **Next ideas:** cross-check runway capacity against the FAA Capacity Profiles; a golden-question eval with a pass rate; weight sliders and a memo trend chart; FAA NAS Status as a live "right now" badge (context only).

---

## Key tradeoffs

See [DESIGN.md](DESIGN.md#6-key-tradeoffs).

## Decision log

| When | Decision | Why |
|------|----------|-----|
| Oct 26, 09:25 | Repo name `airport-plumber`, private | Daniel's choice |
| Oct 26, 09:31 | Hold the clarifying questions; aim for a slightly broader scope | Build an excellent solution that still serves the goal |
| Oct 26, 09:36 | Interactive map linked to the chat | Strong impression on reviewers; makes this an analyst tool |
| Oct 26, 09:45 | Build deploy-ready from the start | Deployment drops to ~30–45 min at the end |
| Oct 26, 10:14 | Main output = renovation need now + need later (years to saturation) | Matches the investor's real question: where is capacity short today, and where will it be |
| Oct 26, 10:14 | Do not open or reuse other candidates' public repos for this assignment | Integrity: the solution must be our own work; differentiate on framing, transparency and UX |
| Oct 26, 10:16 | One rulebook for AI coding agents: AGENTS.md (read by Claude via CLAUDE.md) | Same integrity, build and guardrail rules for every agent |
| Oct 26, 10:40 | Add DATA.md documenting sources and limits | Make assumptions and uncertainty explicit, as the assignment requires |
| Oct 26, 10:55 | Data sources verified; none dropped. Capacity Profiles and AC 150/5060-5 marked as gaps (PDF only) | All demand, forecast, traffic, delay and NPIAS data is available as tables; capacity is the weak spot |
| Oct 26, 10:57 | Capacity = runway-layout estimate (FAA ASV) + cross-check vs FAA Capacity Profiles | Covers every airport with one explainable method; check follows IATA's independent-review practice |
| Oct 26, 11:00 | Lead time default 5 years (assumption, slider); scope = FAA large/medium/small hubs | Daniel's call; hubs are investment-scale and have reliable data |
| Oct 26, 11:12 | Precomputed monthly snapshot (`airports.json`) + thin live layer; tool calling, not RAG | Fast, reproducible, traceable and deployable; live data adds context without changing scores |
| Oct 26, 11:22 | Drop FAA NAS Status from the MVP; add congestion over time from BTS On-Time | A one-moment delay snapshot says nothing about long-term need; trends do. NAS parked for step 9 |
| Oct 26, 13:10 | Scope fixed at 144 hubs (30 large, 35 medium, 79 small), not ~400 | Daniel's correction; matches the FAA hub categories |
| Oct 26, 13:10 | Map = MapLibre (prototype A); deck.gl arcs can be layered on later | Both prototypes look the same; A is one library and enough for the MVP. B is MapLibre plus a deck.gl layer, so arcs need no rewrite |
| Oct 26, 13:10 | TranStats reader matches columns by name, ignoring case and underscores | On-Time downloads ignore the field selection and return every column in CamelCase |
| Oct 26, 14:20 | LLM via OpenRouter; default model `nvidia/nemotron-3.5-super-vl:free` | Daniel's OpenRouter key has no credit; this free model handles tool calling. `gpt-4.1-mini` works when credit is added (one `.env` line) |
| Oct 26, 14:20 | Runway utilization uses air carrier + air taxi operations | All TAF operations include general aviation and military (SNA: 330k all vs 122k commercial) on runways the estimate skips |
| Oct 26, 14:20 | Unmet demand = forecast commercial operations at the lead time above runway capacity | Answers "unmet demand at SFO" with one traceable number; the why comes from delays, taxi-out and load factor |
| Oct 26, 14:20 | What-if answers come from the tools (`vs_default` rank and score changes); the LLM does no arithmetic; an output check flags untraced numbers | A test follow-up had the LLM compute deltas and misstate a rank change |
| Oct 26, 14:20 | MapLibre 6.16 with its worker served from `frontend/public/` | Versions <= 6.4 have a critical XSS advisory; the bundler can't resolve the v6 worker |
| Oct 26, 14:50 | LLM fallback chain Gemini → Groq → OpenRouter; on a quota or server error the whole turn restarts on the next provider; a provider that hit its quota is skipped for 5 min; the chat shows which model answered | Free tiers are small (Gemini hit 429 after 3 questions; Groq allows 8k tokens/min). Restarting the turn avoids mixing providers' tool-call formats mid-loop |
| Oct 26, 14:50 | `rank_airports` returns short rows, top 20 by default | Keeps answers within free-tier token limits once the snapshot has 144 hubs |
| Oct 26, 15:05 | MVP runs from a laptop; production = scheduled job + object storage + serverless hosting, snapshot reviewed by PR; not EC2 | Monthly batch work plus a stateless app: an always-on server would cost and need care 24/7 for ~1 hour of work a month |
| Oct 26, 15:45 | Match airports on FAA code, map to IATA for BTS, alias renamed codes (DJT = PBI) | Matching on IATA put Glacier Park (GPI) in Colombia and Mesa (IWA) in Russia; Palm Beach changed code mid-window |
| Oct 26, 15:45 | Data checks run in the build (completeness, schema, ranges, US-only); a failure writes no snapshot | DATA.md rule; catches wrong matches like the two above |
| Oct 26, 15:45 | Agent finds airports with a `find_airport` tool instead of a list in the prompt | Listing 144 airports costs ~2-3k tokens per call and breaks Groq's 8k tokens/min |
| Oct 26, 16:05 | Design doc in `DESIGN.md`, built around one diagram that separates code (deterministic) from model reasoning | The assignment's core requirement; reviewers see the split at a glance |
| Oct 26, 16:55 | Azure OpenAI `gpt-4.1-mini` first in the LLM chain (Azure for Students credit) | Free tiers ran out during one test conversation; Azure gives 2,500 requests/min at ~$0.004/question. Free providers stay as fallback |
| Oct 26, 16:55 | General knowledge allowed only in a labelled "General context (not from our data, unverified)" section, no numbers | Daniel's call (option B): more helpful for questions the data can't answer, and kept visibly separate from sourced figures |
| Oct 26, 17:20 | Voice input: browser records, Whisper (`whisper-large-v3-turbo` on Groq) transcribes, transcript shown for review before sending; speech to text only | The browser's built-in speech service failed with a network error (Chrome); Whisper works in every browser, can be primed with airport codes, and the Groq key already has it |
| Oct 26, 18:15 | Deploy on Vercel as one project with two services (Next.js + FastAPI), `/api/*` routed to the backend; runtime and dev requirements split | Reviewers get a link and can try it without keys or installs; one URL and one config file are easy to explain. Fallback: two separate Vercel projects |
| Oct 26, 18:45 | Airport popup: verdict badge, score bar split into weighted points, key numbers, confidence note, and "Ask the agent" button; airports above score 90 pulse | Shows why an airport scores what it does at a glance, and links the map to the chat |
| Oct 26, 19:40 | Simplify: LLM chain = Azure + Groq only; map prototypes removed; one tradeoffs table (DESIGN.md); pipeline builds all hubs by default | Fewer moving parts to explain; the free Gemini/OpenRouter tiers were stopgaps before Azure |
| Oct 26, 20:30 | Verdict robustness: verdict recomputed with heavy-mix capacity (robust vs depends on capacity); flag layouts beyond the 1995 table | Self-review: the verdict rests on the least reliable input. 12 of 18 Need now verdicts are robust; ATL, BOS, DFW, ORD exceed the table |
| Oct 26, 20:30 | Urgency not ranked by how far over capacity | The overage is the least reliable number (table understates big hubs); weighting it would amplify the artifact |
| Oct 26, 20:30 | Investor lens: "From need to profit" section in DESIGN.md; airline concentration shown, not scored (from On-Time files already on disk) | The score measures need, not profit; no new data imported, gaps listed instead |
| Oct 26, 20:50 | Agent loop in plain Python, no LangChain or other framework | The agent is one loop over 5 tools: a framework would add more concepts than it removes, and AGENTS.md asks for no heavy libraries |
| Oct 26, 21:00 | Critical but unsourced investment context (existing capital programs, site limits, slots, politics) stays out of the score; shown only as labelled general context | Likely true, but not grounded in the project's data: the work is scoped to analysis of specific public datasets, so every scored number stays traceable |
