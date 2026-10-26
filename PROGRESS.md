# airport-plumber: Process Log

How this solution was designed, step by step. Each step records what we decided and why. This file is updated as the work progresses.

**Assignment:** Airport Investment Intelligence Agent (Wonderful take-home)
**Started:** Oct 26, 2026, 09:00 · **Due:** Oct 27, 2026, 09:00

## Status

| # | Step | Status |
|---|------|--------|
| 1 | Problem | ✅ Done |
| 2 | Clarify | ⏸️ Parked (questions to send later) |
| 3 | Success | ✅ Done |
| 4 | Constraints | ✅ Done |
| 5 | Decompose | 🔄 In progress (data sources) |
| 6 | MVP | ⬜ Not started |
| 7 | Evaluate | ⬜ Not started |
| 8 | Production | ⬜ Not started |
| 9 | Iterate | ⬜ Not started |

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

These questions are parked for now and may be sent to Hagar later:

- What does "profitable" mean to the firm: revenue growth, ROI on capex, or something else?
- What is the investment time horizon?
- Which airports are in scope: all commercial airports, or large/medium hubs only?
- Is a cached data snapshot acceptable, or must the data be live?

Until we get answers, the assumptions are stated in the design doc.

## 3. Success ✅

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

## 4. Constraints ✅

- **Time:** 24 hours.
- **Data:** free, public sources only.
  - BTS data lags about 3 months.
  - OpenSky has rate limits.
- **Map:** MapLibre or deck.gl. They are free and need no token. Mapbox and Palantir are out.
- **LLM:** OpenAI `gpt-4.1-mini` (default, to be confirmed).
- **Run:** the reviewer must be able to run it with one command. Build it deploy-ready so it can be deployed (Vercel) at the end.
- **Repo:** private, at github.com/ddavid37/airport-plumber.

## 5. Decompose 🔄

### Data needed, by importance

1. **Demand now:** FAA yearly enplanements per airport.
2. **Demand growth:**
   - enplanement growth vs 2019 and year on year;
   - FAA Terminal Area Forecast (TAF), the official long-range passenger forecast per airport.
3. **Capacity** (hardest; no clean API):
   - runways (OurAirports);
   - FAA Airport Capacity Profiles (about 30 busiest airports);
   - gate counts, if they can be found.
4. **Pressure** (demand vs capacity; the core signal):
   - load factor (BTS T-100);
   - delays and cancellations (BTS On-Time Performance, FAA NAS Status live);
   - passengers per runway.
5. **Traffic mix:**
   - long-haul and international share (higher revenue per passenger);
   - dependence on a single airline (a risk).

**Nice to have:**

- regional population growth (Census);
- nearby competing airports;
- projects already funded by FAA (NPIAS).

**Working formula:** Opportunity Score = growth × pressure, adjusted for scale and mix. Capacity data is the main uncertainty and is stated openly.

### Next

- [ ] Check which data sources are actually available (live API or download) and what fields they provide.
- [ ] Design the scoring together.
- [ ] Define the components: data layer, scoring, agent tools, chat, map.

## 6. MVP ⬜

## 7. Evaluate ⬜

## 8. Production ⬜

## 9. Iterate ⬜

---

## Decision log

| When | Decision | Why |
|------|----------|-----|
| Oct 26, 09:25 | Repo name `airport-plumber`, private | Daniel's choice |
| Oct 26, 09:31 | Hold the clarifying questions; aim for a slightly broader scope | Build an excellent solution that still serves the goal |
| Oct 26, 09:36 | Interactive map linked to the chat | Strong impression on reviewers; makes this an analyst tool |
| Oct 26, 09:45 | Build deploy-ready from the start | Deployment drops to ~30–45 min at the end |
