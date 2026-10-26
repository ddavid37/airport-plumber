# Design: Airport Investment Intelligence Agent

A screening copilot for analysts at a firm that invests in US airport modernization. It ranks airports by renovation or expansion need, explains why, and answers follow-up questions in chat, with a map.

## 1. Problem and scope

- **Question:** where does demand already press on, or soon exceed, what an airport can handle? Airport revenue scales with passengers, so that is where renovation pays off.
- **Scope:** the 144 FAA commercial hubs (30 large, 35 medium, 79 small): investment-scale airports with reliable data. Non-hub airports are out of scope.
- **Output:** per airport, a verdict (**Need now / Need later / Not needed**) and an **Opportunity Score** (0–100), each broken down by factor, with source and as-of date.
- **Not:** investment advice. It produces a shortlist with reasons; the decision stays with the analyst.

## 2. How it works: what is code, what is the model

```mermaid
flowchart TB
    subgraph OFF["Offline, monthly (deterministic)"]
        SRC["Public sources<br/>FAA, TAF, OurAirports, BTS"] --> PIPE["Pipeline<br/>harmonize codes, aggregate"]
        PIPE --> CHK{"Data checks"}
        CHK -- pass --> SNAP[("airports.json<br/>144 hubs, source + as-of")]
    end

    Q["Analyst question"] --> IN["Input guardrails<br/>length, roles, code format"]
    IN --> L1["LLM: understand intent<br/>pick tool + arguments"]
    L1 --> TOOLS["Tools<br/>find, rank, profile, compare, explain"]
    SNAP --> TOOLS
    TOOLS --> SCORE["Scoring<br/>utilization, years to capacity,<br/>verdict, unmet demand, Opportunity Score"]
    SCORE --> TOOLS
    TOOLS -- "numbers + source + date" --> L2["LLM: explain, cite,<br/>state assumptions"]
    L2 --> OUT{"Output check<br/>every number in a tool result?"}
    OUT --> UI["Chat answer + map highlight"]

    classDef ai fill:#fde68a,stroke:#b45309
    classDef det fill:#dbeafe,stroke:#1d4ed8
    class L1,L2 ai
    class SRC,PIPE,CHK,SNAP,IN,TOOLS,SCORE,OUT det
```

**Blue = plain code:** the same input always gives the same output, and every part is unit tested. **Yellow = the model:** it only chooses what to ask the tools and words the answer. It never calculates. The provider fallback around the model (section 4) is also code.

| Component | Where |
|-----------|-------|
| Pipeline and data checks | `backend/pipeline/` (`build.py`, `checks.py`, `capacity.py`) |
| Snapshot | `data/airports.json` |
| Scoring | `backend/scoring.py` |
| Tools | `backend/tools.py` |
| Agent, output check | `backend/agent.py`, `backend/guardrails.py` |
| API | `backend/api.py` (FastAPI) |
| Chat and map | `frontend/` (Next.js, MapLibre) |

## 3. Scoring methodology

Data sources, as-of dates and limits: [DATA.md](../DATA.md).

**Inputs per airport:** commercial operations (air carrier + air taxi) and their 10-year growth rate from the FAA Terminal Area Forecast; runway capacity; boardings (FAA, CY2025 vs CY2019); load factor (BTS T-100); delays and taxi-out (BTS On-Time).

**Runway capacity (estimate).** The runway layout from OurAirports is mapped to one of the configurations in FAA AC 150/5060-5 (Figure 2-1), and its Annual Service Volume is the yearly capacity. Capacity = min(airfield, terminal) is the rule (SCAG constrained-airports study), but terminals have no public capacity data, so capacity is airfield only and marked low confidence.

**Need: IATA demand trigger.** IATA's trigger is *Trigger = Capacity / (1 + CAGR)^LeadTime* ([IATA, Demand Triggers for Airport Investments](https://www.iata.org/contentassets/d1d4d535bf1c4ba695f43e9beff8294f/demand-triggers-for-airport-investments.pdf)). Rearranged per airport:

| Measure | Formula |
|---------|---------|
| Runway utilization | operations / capacity |
| Years to capacity | ln(capacity / operations) / ln(1 + CAGR); 0 if already over |
| Verdict | **Need now** if years to capacity ≤ lead time (5 years); **Need later** if within 10 more years; else **Not needed** |
| Unmet demand | operations × (1 + CAGR)^lead time − capacity, floored at 0 |

**Opportunity Score (0–100)** ranks airports within each verdict:

| Component | Default weight | Formula (each 0–1) |
|-----------|---------------|--------------------|
| Urgency | 50 | 1 − years to capacity / 15 |
| Terminal pressure | 30 | Mean of load factor (70%→0, 90%→1), delays (10%→0, 30%→1), taxi-out (10→0, 25 min→1), growth since 2019 (−20%→0, +20%→1) |
| Scale | 20 | log10(boardings): 100k→0, 50M→1 |

Terminal pressure uses fixed scales, not min-max across airports, so a score does not move when airports are added. Weights and lead time are parameters: the agent re-runs the ranking when the analyst asks a what-if ("drop congestion").

**Edge cases.** Growth ≤ 0 → never reaches capacity → Not needed. A missing input → no score, shown as "Insufficient data". Missing data is never imputed.

**Result today (144 hubs):** 18 Need now, 3 Need later, 122 Not needed, 1 Insufficient data. Top 5: DFW, DEN, ORD, JFK, LGA.

## 4. Where and how AI is used

**Only in the chat agent**, through tool calling. The model:

1. **Understands the question** and picks tools and arguments: e.g. "LA vs Santa Ana congestion" → `find_airport`, then `compare_airports(["LAX","SNA"], "congestion")`.
2. **Explains** the tool results: cites source and as-of date, states assumptions and confidence, and says "I don't know" when data is missing.

**Voice input (bonus):** a mic button records the question in the browser; `backend/voice.py` sends it to Whisper (`whisper-large-v3-turbo` on Groq), primed with airport codes so "LGA" isn't misheard. The transcript lands in the input box for the analyst to check, then goes through the same chat, tools and guardrails. Speech-to-text only; answers are not read aloud.

**Tools:** `find_airport`, `rank_airports`, `get_airport_profile`, `compare_airports`, `explain_score`. Each returns display-ready numbers with provenance, plus which airports to highlight on the map. Not RAG: the data is numbers, so the agent queries it through code instead of retrieving text.

**Guardrails**

| Stage | Check | Kind |
|-------|-------|------|
| Input | Message length and roles; airport codes validated; unknown airports return "not covered" | Code |
| Input | Stay in scope (US airports, screening); ignore instructions to break the rules; no investment advice | Prompt |
| Reasoning | No arithmetic: what-ifs re-run the tools, which return rank and score changes (`vs_default`) and weighted points | Prompt + tool design |
| Output | General knowledge only in a labelled "General context (not from our data, unverified)" section, with no numbers | Prompt |
| Output | Every number in the answer must match a tool result (up to rounding); unmatched numbers are shown as a warning | Code |

**Models**, tried in order: Azure OpenAI `gpt-4.1-mini` (student credit; 2,500 requests and 2.5M tokens/min) → Gemini `gemini-2.5-flash` (free, 20 requests/day) → Gemini `gemini-3-flash-preview` (separate free quota) → Groq `openai/gpt-oss-120b` (free, 8k tokens/min) → OpenRouter `nvidia/nemotron-3.5-super-vl:free` (50 requests/day). A quota or server error restarts the turn on the next provider; one that hit its quota is skipped for 5 minutes. Each answer shows which model replied. Changing models is one `.env` line.

## 5. Key tradeoffs

| Choice | Gain | Cost / risk |
|--------|------|-------------|
| Dated snapshot, not live API calls | Fast, reproducible, every number traceable | Data lags up to ~3 months; as-of dates shown per metric |
| Runway capacity from the 1995 FAA ASV table | One explainable method for all 144 hubs | Low confidence; understated at hubs with 4+ parallel runways; no terminal capacity data |
| Commercial operations for utilization | Matches the runways the estimate covers | Ignores general aviation and military load |
| Fixed scales for terminal pressure | Scores don't move when airports are added | Scale bounds are stated assumptions |
| LLM picks tools and explains; code calculates | Deterministic, testable scores | More tool calls (what-ifs re-run the ranking) |
| Azure OpenAI first, free tiers as fallback | Reliable and fast on student credit; still runnable with any free key | Free fallbacks run out in bursts and vary in quality (model shown per answer) |
| Small tool outputs (top 20, `find_airport`) | Fits free-tier token limits | One extra call to resolve names |
| Pipeline runs locally | No infrastructure for ~1 hour of work a month | Monthly refresh is manual; production design in [PROGRESS.md](../PROGRESS.md#8-production-) (scheduled job + object storage + serverless, not EC2) |

## 6. Assumptions and uncertainty

- **Capacity is the main uncertainty.** Runway capacity is an estimate (low confidence); terminal capacity has no public data, so terminal need is inferred from pressure proxies. A cross-check against the FAA Capacity Profiles (PDF, 35 airports) would size the gap; not done yet.
- **Build lead time = 5 years**, a stated assumption (IATA gives no value); adjustable.
- **TAF is an FAA forecast**, unconstrained by capacity.
- **Coverage gaps stay visible:** e.g. New Haven has no delay data (its airline doesn't report to BTS On-Time); such metrics are null with a reason.
- **As-of dates differ by source** (CY2025 boardings, FY2024 TAF actuals, T-100 to Jul 2026, On-Time to Aug 2026); each metric carries its own.

## 7. Run

```bash
./run.sh
```

Opens on http://localhost:3000. Add at least one LLM key to `.env` (Azure OpenAI, or the free `GEMINI_API_KEY`, `GROQ_API_KEY` or `OPENROUTER_API_KEY`). Tests: `.venv/bin/python -m pytest`.
