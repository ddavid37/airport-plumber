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
| [FAA NAS Status](https://nasstatus.faa.gov/api/airport-status-information) | Live delays, ground stops, closures | Live API (XML), no key | Real time | A snapshot only; not in the score, shown as live context | ✅ Verified |
| [FAA NPIAS 2025–2029](https://www.faa.gov/airports/planning_capacity/npias/current) | Independent check of our ranking (5-year development estimate, $) | Excel (Appendix A) | Every 2 years | Not an input to the score | ✅ Verified |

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
    subgraph Monthly["Monthly refresh (offline)"]
        SRC["Public sources<br/>FAA · BTS · OurAirports"] --> PIPE["Pipeline<br/>extract → harmonize →<br/>aggregate → compute"]
        PIPE --> CHECK{"Checks pass?"}
    end
    CHECK -- yes --> SNAP[("data/airports.json<br/>one row per hub")]
    CHECK -- no --> KEEP["Keep previous snapshot"]
    SNAP --> TOOLS["Agent tools"]
    NAS["FAA NAS Status<br/>(live, context only)"] -.-> TOOLS
    TOOLS --> AGENT["Chat agent"] --> UI["Chat + map"]
```

**Snapshot layer.** An offline pipeline runs extract → harmonize → aggregate → compute and writes `data/airports.json`: one row per hub, every metric with source and as-of date. It serves every request until the next refresh.

- **Harmonize:** one airport code, aligned years and months, clear units.
- **Aggregate:** e.g. a month of flight rows becomes one row per airport.

**Refresh.**

- **MVP:** one local command rebuilds the snapshot.
- **Production:** a monthly scheduled GitHub Actions workflow (plus a manual button) runs the pipeline and validation checks (all hubs present, sane ranges, newer as-of dates), then opens a pull request with a what-changed summary. A person merges it; Vercel redeploys.
- **If a check fails,** the old file stays live. Each snapshot is a git commit, so any past ranking can be reproduced.

**Live layer.** FAA NAS Status is fetched at question time with a ~2-minute cache. It is context only, never used in the score. If it's down, the app says "live status unavailable".

## Open issues

- **TAF `SER_VOL` field:** the TAF airport table has a `SER_VOL` value per airport (likely annual service volume), but the FAA docs we found don't define it, and some values look off (JFK is below its actual operations). Not used unless a definition is found.
- **Anchorage is a cargo hub.** Passenger long-haul share alone understates its traffic mix; T-100 freight is available.

## Not used

- **OpenSky:** rate limits, and adds little beyond BTS.
- **Census:** regional growth is already reflected in passenger growth and the TAF.
- **OAG, Cirium:** paid.
