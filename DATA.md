# Data

The data behind the scores, and its limits. Verified Oct 26, 2026 against our test airports (BOS, PVD, BDL, MHT, PWM, BTV, LAX, SNA, ANC, SFO).

## Sources

| Source | What we use it for | Access | Freshness | Key limits | Status |
|--------|--------------------|--------|-----------|------------|--------|
| [FAA enplanements](https://www.faa.gov/airports/planning_capacity/passenger_allcargo_stats/passenger) (CY passenger boardings) | Demand now; growth since 2019 | Excel download, one file per year (back to 2000) | Yearly | Commercial-service airports only (~520); boardings ≠ total passengers | ✅ Verified (as-of CY2025, final) |
| [FAA Terminal Area Forecast](https://taf.faa.gov) (TAF) | Demand later: enplanements and operations per airport per year | Zip of Excel tables (`APO100_TAF_Final_2025.zip`) | Yearly | An FAA forecast, not actuals; fiscal years; FAA states it is unconstrained by capacity | ✅ Verified (TAF 2025: history + forecast to 2055) |
| [FAA Airport Capacity Profiles](https://www.faa.gov/airports/planning_capacity/profiles) | Measured hourly runway capacity | PDF only; values in charts | 2014–2019 editions | 35 airports (has LAX, SFO, BOS, SNA; not PVD, BDL, MHT, PWM, BTV, ANC); airfield only | ⚠️ Gap: PDF only, manual reading |
| [OurAirports runways](https://davidmegginson.github.io/ourairports-data/runways.csv) | Runway count, length, heading, coordinates, for capacity estimates and the map | CSV download | Updated often (community data) | Community data; layout must be mapped to an FAA configuration | ✅ Verified |
| [FAA AC 150/5060-5](https://www.faa.gov/documentLibrary/media/Advisory_Circular/150_5060_5.pdf) (Annual Service Volume per runway layout) | Standard annual capacity per runway configuration | Scanned PDF (1983, Change 2 1995) | Static | Old; OCR is partly garbled, so some values need manual reading | ⚠️ Partial: table found, values to transcribe |
| [BTS T-100 Segment](https://www.transtats.bts.gov/Fields.asp?gnoyr_VQ=FMG) (all carriers) | Load factor, routes, distance (long-haul share, map arcs), freight | Scripted download from the TranStats form, per month | Monthly (latest Jul 2026) | US carriers plus foreign carriers to/from the US | ✅ Verified |
| [BTS On-Time Performance](https://transtats.bts.gov/PREZIP/) | Delays, cancellations, taxi-out time (congestion) | Monthly zip (~30 MB each) | Monthly (latest Aug 2026) | Reporting carriers only (large airlines); domestic flights | ✅ Verified |

## Key assumptions

- **Capacity = min(airfield, terminal)** (SCAG constrained-airports rule). IATA agrees: capacity is set by the weakest link ([IATA, Demand Triggers for Airport Investments](https://www.iata.org/contentassets/d1d4d535bf1c4ba695f43e9beff8294f/demand-triggers-for-airport-investments.pdf)).
- **Capacity method (decided):**
  - **A. Estimate for every airport:** runway layout from OurAirports → FAA Annual Service Volume (AC 150/5060-5, Figure 2-1). About 20 values transcribed by hand, page cited. Flagged as an estimate.
  - **C. Cross-check:** compare A with the FAA Capacity Profiles for LAX, SFO, BOS and SNA; report the gap in step 7. This follows IATA's practice of independently reviewing capacity before trusting it.
- **Each subsystem in its own unit** (IATA): airfield capacity is compared with TAF **operations**, not passengers; terminals with passengers.
- **Terminal capacity has no public dataset.** Capacity is airfield-only and flagged lower confidence.
- **Build lead time = 5 years** (default). IATA's trigger uses lead time but gives no values, so this is a stated assumption, adjustable with a slider.
- **Scope = FAA commercial hubs** (large, medium, small hub categories): investment-scale airports with reliable data.
- **Dated snapshot.** Data is fetched by a script; as-of dates are shown in the app.
- **Missing data stays missing.** Never imputed (see [AGENTS.md](AGENTS.md)).

## How the data flows

```mermaid
flowchart LR
    subgraph SRC["Public sources"]
        S1["FAA enplanements"]
        S2["FAA TAF"]
        S3["OurAirports runways"]
        S4["FAA capacity table"]
        S5["BTS T-100"]
        S6["BTS On-Time"]
    end
    SRC --> PIPE["Offline pipeline<br/>Extract → Harmonize →<br/>Aggregate → Compute"]
    PIPE --> GATE{"Data checks<br/>(deterministic)"}
    GATE -- pass --> PR["Monthly PR +<br/>human review"]
    PR -- merged --> SNAP[("data/airports.json<br/>new version<br/>1 row per hub, source + as-of")]
    GATE -- fail --> KEEP["Keep last month's<br/>airports.json"]
    KEEP --> ALERT["Alert<br/>(GitHub email)"]
    ALERT -. "retry next run" .-> PIPE
    SNAP --> AGENT["Agent + Map"]
```

- **Harmonize:** one airport code, aligned years and months, clear units. **Aggregate:** e.g. a month of flights → one row per airport.
- **Refresh:** one local command for the MVP; in production a monthly GitHub Actions job (plus a manual button). After merge, Vercel redeploys.
- **Congestion over time:** from BTS On-Time, not a live feed: delay % and taxi-out trend (2019 vs latest 12 months), seasonality, and worst-month delay %.

**Data input checks**

| Check | Rule | On fail |
|-------|------|---------|
| Completeness | All hubs in scope present; identity fields (code, name, hub, coordinates) non-null. Metrics may be null with a reason | Fail |
| Schema | Expected columns and types | Fail |
| Ranges | Load factor 0–1.05; delay % 0–100; taxi-out 0–60 min; utilization 0–2 | Fail |
| Freshness | As-of dates ≥ previous snapshot's | Fail |
| Drift | A metric moves > 30% month over month, or a rank moves 10+ places | Flagged in the PR summary for the reviewer (not a fail) |

## Open issues

- **TAF `SER_VOL` field:** the TAF airport table has a `SER_VOL` value per airport (likely annual service volume), but the FAA docs we found don't define it, and some values look off (JFK is below its actual operations). Not used unless a definition is found.
- **Anchorage is a cargo hub.** Passenger long-haul share alone understates its traffic mix; T-100 freight is available.
- **Runway utilization > 1** with all TAF operations at 5 of 10 test airports (SNA 1.57, BOS 1.39, SFO 1.29, LAX 1.03, ANC 1.02), because they include general aviation and military. Now computed with air carrier + air taxi operations only: BOS 1.36, SFO 1.26, LAX 1.00, ANC 0.75, SNA 0.58. BOS and SFO stay above 1, likely because the 1995 ASV table is conservative for busy hubs; the step 7 check against FAA Capacity Profiles will size the gap.
- **FAA vs IATA codes:** sources key airports differently (FAA boardings and TAF: FAA code; BTS: IATA code). Glacier Park is GPI (FAA) / FCA (IATA), Mesa Gateway IWA / AZA. The pipeline matches on FAA code and maps to IATA for BTS.
- **Renamed airport:** Palm Beach International (PBI) is now President Donald J Trump International (DJT). CY2019 boardings, TAF and older BTS months use PBI; the pipeline treats PBI as DJT.
- **Airline concentration** (top airline's share of departures) comes from the On-Time files: large reporting airlines only, and operating carriers, so regional partners (SkyWest, Republic, PSA) count separately from the brand they fly for. Shown as a risk factor, not scored.
- **New Haven (HVN) has no On-Time data:** its main airline (Avelo) is not a BTS reporting carrier, so HVN's delay and taxi-out metrics are null and its terminal pressure uses load factor and growth only.
- **Capacity table tops out at 4 parallel runways:** ATL, DEN, DFW, DTW, LAX, MCO and ORD (4-6 parallels) all map to config 8, so their capacity is understated. LAS (utilization 1.92) maps to config 13, which ignores its second parallel pair. Both flagged low confidence; step 7 cross-checks against FAA Capacity Profiles.
- **As-of dates differ by source:** enplanements CY2025, TAF actuals FY2024, T-100 to Jul 2026, On-Time to Aug 2026. Each metric carries its own as-of date.
- **On-Time downloads are full files** (~30 MB per month, all columns): TranStats ignores the field selection. The first build takes about an hour; a monthly refresh needs one new month.

## Not used

- **OpenSky:** rate limits, and adds little beyond BTS.
- **Census:** regional growth is already reflected in passenger growth and the TAF.
- **OAG, Cirium:** paid.
- **FAA NAS Status (live delays):** verified, but a single moment of delays says nothing about long-term need. Congestion over time comes from BTS On-Time instead. Parked for step 9.
