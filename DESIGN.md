# Design: Airport Investment Intelligence Agent

A screening copilot for analysts at a firm that invests in US airport modernization. It ranks airports by renovation or expansion need, explains why, and answers follow-up questions in chat, with a map.

**Live demo:** https://airplumb.live

## 1. Problem and scope

- **Question:** where does demand already press on, or soon exceed, what an airport can handle? Airport revenue scales with passengers, so that is where renovation is most likely to pay off.
- **Scope:** the 144 FAA commercial hubs (30 large, 35 medium, 79 small): investment-scale airports with reliable data. Non-hub airports are out of scope.
- **Output:** per airport, a verdict (**Need now / Need later / Not needed**) and an **Opportunity Score** (0–100), each broken down by factor, with source and as-of date.
- **Not:** investment advice. It produces a shortlist with reasons; the decision stays with the analyst.

## 2. How it works: what is code, what is the model

```mermaid
flowchart TB
    subgraph OFF["Offline, deterministic (refreshed manually; monthly job designed)"]
        SRC["Public sources<br/>FAA, TAF, OurAirports, BTS"] --> PIPE["Pipeline<br/>harmonize codes, aggregate"]
        PIPE --> CHK{"Data checks"}
        CHK -- pass --> SNAP[("Snapshot: PostgreSQL<br/>144 hubs, source + as-of")]
    end

    Q["Analyst question"] --> IN["Input guardrails<br/>usage limits, length, roles"]
    IN --> PS{"Prompt Shields<br/>injection check"}
    PS -- attack --> REF["Refusal, no model call"]
    PS -- ok --> L1["LLM: understand intent<br/>pick tool + arguments"]
    L1 --> TOOLS["Tools<br/>find, rank, profile, compare, explain"]
    SNAP --> TOOLS
    TOOLS --> SCORE["Scoring<br/>utilization, years to capacity,<br/>verdict, unmet demand, Opportunity Score"]
    SCORE --> TOOLS
    TOOLS -- "numbers + source + date" --> L2["LLM: explain, cite,<br/>state assumptions"]
    L2 --> OUT{"Output check<br/>every number in a tool result?"}
    OUT --> UI["Chat answer + map highlight"]
    MCPC["Any MCP client<br/>(Claude, other agents)"] --> TOOLS

    classDef ai fill:#fde68a,stroke:#b45309
    classDef det fill:#dbeafe,stroke:#1d4ed8
    class L1,L2 ai
    class SRC,PIPE,CHK,SNAP,IN,PS,REF,TOOLS,SCORE,OUT det
```

**Blue = plain code:** the same input always gives the same output, and every part is unit tested. **Yellow = the model:** it only chooses what to ask the tools and words the answer. It never calculates. The provider fallback around the model (section 5) is also code.

| Component | Where |
|-----------|-------|
| Pipeline and data checks | `backend/pipeline/` (`build.py`, `checks.py`, `capacity.py`) |
| Snapshot | PostgreSQL via `backend/db/` (`schema.sql`); exported to `data/airports.json` |
| Scoring | `backend/scoring.py` |
| Tools | `backend/tools.py` |
| Agent (LangGraph), system prompt, output check | `backend/agent.py`, `backend/prompts/system.md`, `backend/guardrails.py` |
| API, usage limits, health check | `backend/api.py` (FastAPI), `backend/limits.py` |
| Prompt Shields (injection check) | `backend/shields.py` |
| MCP server (`/api/mcp`) | `backend/mcp_server.py` |
| Tracing (Langfuse) and errors (Sentry) | `backend/observability.py` |
| Evals and CI | `evals/`, `.github/workflows/ci.yml` |
| Chat and map | `frontend/` (Next.js, MapLibre) |

**Data pipeline** (`python -m backend.pipeline.build`, details in [DATA.md](DATA.md)):

1. **Download** each source once into `data/raw/` (cached): FAA boardings CY2025 and CY2019, FAA TAF, OurAirports airports and runways, BTS T-100 and On-Time (last 12 months, plus 2019 for On-Time). `sources.py`
2. **Harmonize codes:** the 144 hubs come from the FAA boardings file; old codes are mapped to current ones (PBI → DJT) and FAA codes to the ones BTS uses. `build.py`
3. **Aggregate** per airport: TAF commercial operations and their CAGR, runway capacity from the runway layout (`capacity.py`), load factor from T-100, delays and taxi-out from On-Time.
4. **Tag** every metric as `{value, unit, source, as_of, confidence}`. Missing data stays null with a reason; nothing is imputed.
5. **Check, then write:** `checks.py` runs the data checks; if any fail, nothing is written. If they pass, the snapshot goes to PostgreSQL (when `DATABASE_URL` is set) and is exported to `data/airports.json`.

**Database** (`backend/db/`, PostgreSQL 16 with pgvector in Docker):

| Table | Key | Holds |
|-------|-----|-------|
| `snapshots` | `id` | One row per pipeline run: `generated_at`, `scope`, `sources`, `is_current` (only one can be current) |
| `airports` | `snapshot_id, code` | Name, city, state, hub size, coordinates, country, IATA code |
| `doc_chunks` | `id` | RAG passages: source, title, URL, section, text, 768-d embedding (pgvector) |
| `metrics` | `snapshot_id, code, key` | Value (`value_num` or `value_text`, plus `value_type` so 9, 9.0 and `true` come back as written), unit, source, as-of, confidence, reason, note |

- **Why versioned:** each run adds a snapshot in one transaction and only then marks it current. A failed run rolls back, so the app never sees a half-written snapshot, and older snapshots stay for history and the planned freshness and drift checks.
- **Same shape as before:** `load_current()` returns the exact `airports.json` dict, so scoring and the tools did not change. Without `DATABASE_URL` the app reads the JSON file, so tests and offline use still work.
- **Tradeoff vs JSON:** transactions, history and a place for vectors (RAG), at the cost of a running database and a hosted one for the deploy. The data is small (144 airports, ~4,500 metrics), so the gain is integrity and history, not speed.

## 3. Scoring methodology

Data sources, as-of dates and limits: [DATA.md](DATA.md).

**Inputs per airport:** commercial operations (air carrier + air taxi) and their 10-year growth rate from the FAA Terminal Area Forecast; runway capacity; boardings (FAA, CY2025 vs CY2019); load factor (BTS T-100); delays and taxi-out (BTS On-Time).

**Runway capacity (estimate).** The runway layout from OurAirports is mapped to one of the configurations in FAA AC 150/5060-5 (Figure 2-1), and its Annual Service Volume is the yearly capacity. Capacity = min(airfield, terminal) is the rule (SCAG constrained-airports study), but terminals have no public capacity data, so capacity is airfield only and marked low confidence.

**Definition by IATA (International Air Transport Association)demand trigger** 

([IATA, Demand Triggers for Airport Investments](https://www.iata.org/contentassets/d1d4d535bf1c4ba695f43e9beff8294f/demand-triggers-for-airport-investments.pdf))

$$
\text{Trigger} = \frac{\text{Capacity}}{(1 + \text{CAGR})^{\text{LeadTime}}}
$$

**CAGR** is the compound annual growth rate of commercial operations, from the FAA TAF forecast (FY2024 → FY2034):

$$
\text{CAGR} = \left(\frac{\text{operations}_{\text{FY2034}}}{\text{operations}_{\text{FY2024}}}\right)^{1/10} - 1
$$

Rearranged per airport:

**Runway utilization**

$$
\text{utilization} = \frac{\text{operations}}{\text{capacity}}
$$

**Years to capacity** (0 if already over)

$$
\text{years to capacity} = \frac{\ln(\text{capacity} / \text{operations})}{\ln(1 + \text{CAGR})}
$$

**Verdict:** **Need now** if years to capacity ≤ lead time (5 years); **Need later** if within 10 more years; else **Not needed**.

**Unmet demand**

$$
\text{unmet demand} = \max\left(0,\ \text{operations} \times (1 + \text{CAGR})^{\text{lead time}} - \text{capacity}\right)
$$

**Opportunity Score (0–100)** ranks airports within each verdict:

| Component         | Default weight | Formula (each 0–1)                                                                                                                      |
| ----------------- | -------------- | --------------------------------------------------------------------------------------------------------------------------------------- |
| Urgency           | 50             | 1 − years to capacity / 15, clipped to 0–1                                                                                              |
| Terminal pressure | 30             | **load factor** **Mean** (70%→0, 90%→1), **delays** (10%→0, 30%→1), taxi-out (10→0, 25 min→1), **growth** since 2019 (−20%→0, +20%→1) |
| Scale             | 20             | log10(boardings): 100k→0, 50M→1                                                                                                         |

Terminal pressure uses fixed scales, not min-max across airports, so a score does not move when airports are added. Weights and lead time are parameters: the agent re-runs the ranking when the analyst asks a what-if ("drop congestion").

**Edge cases.** Growth ≤ 0 → never reaches capacity → Not needed. A missing input → no score, shown as "Insufficient data". Missing data is never imputed.

**Robustness.** Each verdict is computed twice: with the default runway capacity and with the heavy-mix capacity from the same FAA table. When both agree, the verdict is *robust*; otherwise it *depends on the capacity estimate*. Airports whose runway layout is bigger than the 1995 table covers (more than 4 parallels, or more than one crossing runway or pair) are flagged "capacity likely understated".

**Why urgency doesn't rank by how far over capacity an airport is.** Every over-capacity airport gets urgency 1.0. Ranking them by *how far* over would weight the least reliable number most: at the biggest hubs, the overage mostly reflects the table understating capacity. Instead, the robustness check and the table-limit flag make that uncertainty visible.

**Result today (144 hubs):** 18 Need now (12 robust; CLT, SAN, LAX, MSP, MIA, FLL depend on the capacity estimate), 3 Need later, 123 Not needed. Top 5: DFW, DEN, ORD, JFK, LGA. Layouts beyond the table: ATL, BOS, DFW, ORD.

## 4. From need to profit

The score finds where demand already presses on capacity. Turning that into an investment case:

- **Why need means revenue.** Airport revenue scales with traffic: aeronautical (landing fees, terminal rents, passenger facility charges) and non-aeronautical (parking, concessions). Unmet demand is traffic an expansion would unlock; terminal pressure (full flights, delays, long taxi-outs) is where a renovation improves revenue per passenger.
- **Shown, not scored:** airline concentration (the top airline's share of departures). A dominant hub carrier is both a demand anchor and a risk if it shrinks the hub.
- **Not in the data, needed before investing** (the examples are general knowledge, not from our data, so they stay out of the score):
  - **Airport financials:** revenue and cost per passeng`er, debt, and the airline use agreement (residual or compensatory).
  - **Existing capital programs:** the need may already be funded (e.g. LGA's recent rebuild, JFK's terminal program).
  - **Deal structure:** US airports are publicly owned; private capital usually enters through terminal public-private partnerships or concessions.
  - **Physical and regulatory limits:** land, environmental review, slot controls (JFK, LGA, DCA).
- **First questions for the client:** what "profitable" means to them (return on capital, revenue growth), the horizon, which investment forms they can use, and their tolerance for hub-carrier risk.

## 5. Where and how AI is used

**Only in the chat agent**, through tool calling. The model:

1. **Understands the question** and picks tools and arguments: e.g. "LA vs Santa Ana congestion" → `find_airport`, then `compare_airports(["LAX","SNA"], "congestion")`.
2. **Explains** the tool results: cites source and as-of date, states assumptions and confidence, and says "I don't know" when data is missing.

**Voice input (bonus):** a mic button records the question in the browser; `backend/voice.py` sends it to Whisper (`whisper-large-v3-turbo` on Groq), primed with airport codes so "LGA" isn't misheard. The transcript lands in the input box for the analyst to check, then goes through the same chat, tools and guardrails. Speech-to-text only; answers are not read aloud.

**Tools:** `find_airport`, `rank_airports` (by need, or by boardings for "busiest"), `get_airport_profile`, `compare_airports`, `explain_score`. Each returns display-ready numbers with provenance, plus which airports to highlight on the map. The data is numbers, so the agent queries it through code, not retrieval.

**MCP server:** the same five tools, with the same schemas and code, are served at `/api/mcp` (Streamable HTTP, stateless, JSON) and over stdio (`python -m backend.mcp_server`). Any MCP client, such as Claude, can call them directly: bring your own AI. They are read-only and call no model; the endpoint is public and limited to 300 requests per visitor per hour.

**RAG for method questions (v2):** a sixth tool, `search_methodology`, answers "how is capacity estimated?" or "what is the IATA trigger?" from text: DESIGN.md, DATA.md and the IATA demand-trigger guidance, split into 43 passages, embedded with Azure OpenAI `text-embedding-3-small` at 768 dimensions (local Ollama `nomic-embed-text` when Azure is not configured) and stored in PostgreSQL with pgvector (`backend/rag.py`). It searches by keyword (Postgres full-text) and by meaning (pgvector), merges the two lists with Reciprocal Rank Fusion, and returns the top passages with title, URL and which search found them, for the model to cite. A retrieval eval compares the three modes on 24 labelled questions ([docs/RETRIEVAL.md](docs/RETRIEVAL.md)). Passages explain the method only: airport numbers still come only from the data tools, and the tool is offered only when the database is configured and an embedding model is reachable; with Azure embeddings it also runs on the deployed site. The FAA capacity circular is left out: it is a scanned PDF and its text is garbled.

**Agent (LangGraph)** in `backend/agent.py`: a graph with two nodes. The model node sends the conversation and the tool definitions to the model; if it asks for tools, the tools node runs them (plain code) and hands the results back; the loop ends when the model answers, or after 6 tool rounds. The provider fallback wraps the whole graph: a quota or server error restarts the turn on the next provider.

```mermaid
flowchart LR
    S((start)) --> M["model<br/>pick tools or answer"]
    M -- tool calls --> T["tools<br/>plain code"]
    T --> M
    M -- answer --> C["output check"] --> E((end))
```

**System prompt** (`backend/prompts/system.md`), sent first on every turn, with the coverage and region list filled in. It sets the role (screening copilot for airport investment analysts) and the rules: every number from a tool result, no arithmetic (what-ifs re-run the tools), cite source, as-of date and confidence, quote verdict checks and capacity caveats, stay in scope, say "I don't know" when data is missing, general knowledge only in a labelled section without numbers. The model also sees each tool's description and parameters (`TOOL_SCHEMAS` in `backend/tools.py`).

**Guardrails**

| Stage | Check | Kind | Where |
|-------|-------|------|-------|
| Input | Usage limits: 20 questions per visitor per hour, 2M model tokens per day (shared Postgres counters; visitors keyed by an HMAC of the IP, never stored) | Code | `backend/limits.py`, called in `backend/api.py` `post_chat` |
| Input | Prompt Shields (Azure AI Content Safety) checks the user's question for injection and jailbreaks; an attack gets a refusal with no model call. Fails open after 4 s | Code + Azure | `backend/shields.py`, called in `backend/api.py` `post_chat` |
| Input | Message length and roles; airport codes validated; unknown airports return "not covered" | Code | `backend/api.py` `Message`; `backend/agent.py` `chat`; `backend/tools.py` `check_code` |
| Input | Stay in scope (US airports, screening); ignore instructions to break the rules; no investment advice | Prompt | `backend/prompts/system.md` |
| Reasoning | No arithmetic: what-ifs re-run the tools, which return rank and score changes (`vs_default`) and weighted points | Prompt + tool design | `backend/prompts/system.md`; `backend/tools.py` `rank_airports`, `weighted_points` |
| Reasoning | A name with no match tells the agent to try the code it knows before saying "not covered" | Tool design | `backend/tools.py` `find_airport` |
| Output | Short answers: 1–2 sentences, one table of at most 6 metrics, sources and caveats | Prompt | `backend/prompts/system.md` |
| Output | General knowledge only in a labelled "General context (not from our data, unverified)" section, with no numbers | Prompt | `backend/prompts/system.md` |
| Output | Every number in the answer must match a tool result (up to rounding); unmatched numbers are shown as a warning | Code | `backend/guardrails.py` `unverified_numbers`, called in `backend/agent.py` `_run_turn`; warning in `frontend/app/components/Chat.jsx` |
| Output | Questions about whether to invest, buy or fund start with "This is screening, not investment advice." (the model kept dropping it; found by the evals) | Code | `backend/agent.py` `chat` |
| Model | All model calls go through Azure API Management (60 calls per minute); a provider's content filter blocking a message is reported as blocked, not "unavailable" | Azure + code | `backend/agent.py` `make_model`, `unavailable` |
| Time | 30 s per model call, 60 s per answer, 75 s in the browser; no model available returns 503 and a "Try again" button | Code | `backend/agent.py`, `backend/api.py`, `Chat.jsx` |

**Evals (v2):** `python -m evals.run --provider azure` sends 18 real questions (`evals/cases.json`: 4 core questions, a what-if, a follow-up, metro totals, an uncovered airport, out of scope, investment advice, two prompt injections (one through the full API and Prompt Shields), general context, a method question, and questions taken from real use, such as "busiest airports") through the real agent and checks each answer in plain code: tools called, airports highlighted, phrases present or absent, numbers not stated outside a refusal, no unverified numbers. Results go to `evals/results/`. Latest, `gpt-4.1-mini`: 18 of 18 (2026-12-16). **CI** runs them on every pull request that changes the agent, prompt, tools or evals (at least 14 must pass). `--models a,b` compares deployments on the same cases. The evals found gaps that prompt wording did not fix, now guarded in code (table above).

**Observability:** every answer is a Langfuse trace (each model and tool call, tokens, latency, cost), tagged with the environment. `GET /api/health` checks data, database and model configuration without calling a model, and an uptime monitor polls it.

**Models:** Azure OpenAI `gpt-4.1-mini` (student credit), reached through Azure API Management (provider `apim`, 60 calls/min), with direct Azure and then Groq `openai/gpt-oss-120b` (free tier) as fallbacks. `gpt-4.1-mini` was kept after an eval comparison: 17 of 17 vs 13 of 17 for `gpt-4.1`, which skipped tool calls and stated numbers no tool returned. A quota or server error restarts the turn on the next provider; one that hit its quota is skipped for 5 minutes. Each answer shows which model replied. Changing models is one `.env` line. **Local model (v2):** `ollama` in `LLM_PROVIDERS` runs `qwen2.5:3b` on the laptop through Ollama (free, private, offline; local only, not on Vercel). On an 8 GB M3 it answers in about 4 minutes, and a 3B model is less careful with labels than `gpt-4.1-mini`; the evals measure the gap.

## 6. Key tradeoffs

| Choice | Gain | Cost / risk |
|--------|------|-------------|
| Dated snapshot, not live API calls | Fast, reproducible, every number traceable | Data lags up to ~3 months; as-of dates shown per metric |
| LLM picks tools and explains; code calculates | Deterministic, testable scores | More tool calls (what-ifs re-run the ranking) |
| Score only from the project's public datasets; leave out critical but unsourced investment context (existing capital programs, land and site limits, slot controls, local politics) | Every number in a ranking traces to a dated source; the analysis stays reproducible and within a focused scope | The ranking can flag airports whose need is already being addressed (e.g. LGA after its rebuild). Such context appears only in a labelled "General context (not from our data, unverified)" section, never in the score |
| LangGraph for the agent loop (v2; v1 was a plain-Python loop) | A standard, explicit graph that grows with retrieval, more tools and tracing; retries come from the OpenAI client | More packages to install and deploy; the graph is still small, so the gain is structure, not features |
| Azure OpenAI first, Groq free tier as fallback | Reliable and fast on student credit; runnable with just a free Groq key | The free fallback has tight limits (8k tokens/min) and a different model (shown per answer) |
| Local model through Ollama, opt-in | Free and private, works offline; same tools and checks | Slow (~4 min per answer on 8 GB) and weaker; not available on the deploy |
| RAG only for method text, numbers stay in tools | Cited answers to "how" and "why" questions; no risk of numbers from retrieved text | Needs the database and an embedding model (Azure, or Ollama locally); questions are sent to Azure to embed; small corpus (3 documents) |
| MCP server: stateless, public, read-only | Any agent can use the tools; fits serverless; no model cost per call | No per-user auth (rate-limited by IP); no server-pushed progress in stateless mode |
| Prompt Shields fails open | A Content Safety outage doesn't take the chat down; the agent's own guardrails still apply | During an outage, injection attempts reach the agent unchecked |
| API Management, Consumption tier | Governed model access on Azure credits, nearly free at this volume | The token-limit policy needs a paid tier, so the gateway limits calls per minute; the app caps tokens per day |
| Hosted Langfuse for tracing | Standard tool, no infrastructure | User questions are stored with a third party |
| Sign-in with Supabase Auth; the API checks each token with Supabase and keeps roles in its own table | Roles can't be forged in the browser; no keys or signing secrets in our code; one Postgres for data, users and audit | One call to Supabase per new token (cached 60 s); sign-in depends on Supabase being up (visitors are unaffected) |
| Append-only audit log in Postgres (trigger blocks edits; deletes only after 90 days) | Every question and admin change is reviewable, with a link to its Langfuse trace | Stores questions (up to 500 characters) for 90 days, visitors keyed by an HMAC of the IP; disclosed in the app |
| Multi-tenancy in Postgres (planned: workspace id + row-level security), no message queue | One database, simple to run; fits the load (questions per minute, not events per second) | A queue (e.g. Kafka) would only pay off for high-volume streaming ingest, which this product doesn't have |
| Pipeline runs locally | No infrastructure for ~1 hour of work a month | Monthly refresh is manual; production design in [PROGRESS.md](PROGRESS.md#8-production-) (scheduled job + object storage + serverless, not EC2) |

## 7. Assumptions and uncertainty

- **Capacity is the main uncertainty.** Runway capacity is an estimate (low confidence); terminal capacity has no public data, so terminal need is inferred from pressure proxies. A cross-check against the FAA Capacity Profiles (PDF, 35 airports) would size the gap; not done yet.
- **Build lead time = 5 years**, a stated assumption (IATA gives no value); adjustable.
- **TAF is an FAA forecast**, unconstrained by capacity.
- **Airline concentration** uses BTS On-Time data: large reporting airlines only (no data for HVN), and regional partners (e.g. SkyWest, Republic) count as separate airlines, so hub dominance is understated.
- **Coverage gaps stay visible:** e.g. New Haven has no delay data (its airline doesn't report to BTS On-Time); such metrics are null with a reason.
- **As-of dates differ by source** (CY2025 boardings, FY2024 TAF actuals, T-100 to Jul 2026, On-Time to Aug 2026); each metric carries its own.

## 8. Run

## What the recommendations leave out, on purpose

Factors such as land availability, local politics and community opposition, environmental review, slot controls and existing capital programs often decide whether a renovation can happen at all. They are critical for an investment decision, but they are **kept out of the data pipeline and the score**: there is no consistent public dataset for them across the 144 hubs, and the build is scoped to analysis of specific public data, so every scored number stays traceable to a dated source.

The agent knows this. Ask a follow-up (e.g. "what is holding these airports back from expanding?") and it first says what the data doesn't cover, then discusses these factors in a separate, labelled **"General context (not from our data, unverified)"** section, qualitative and with no numbers. See the tradeoffs table above.

Running and tests: see [README.md](README.md) and [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).
