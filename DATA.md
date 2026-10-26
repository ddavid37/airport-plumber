# Data

The data behind the scores, and its limits.

## Sources

| Source | What we use it for | Access | Freshness | Key limits | Status |
|--------|--------------------|--------|-----------|------------|--------|
| FAA enplanements (CY passenger boardings) | Demand now; growth since 2019 | Download | Yearly, ~1-year lag | Commercial-service airports only; boardings ≠ total passengers | To verify (step 5) |
| FAA Terminal Area Forecast (TAF) | Demand later (passenger and operations forecast) | Download | Yearly | An FAA forecast, not actuals; known to be optimistic for some airports | To verify (step 5) |
| FAA Airport Capacity Profiles | Measured runway capacity (hourly) | Download (PDF/tables) | Dated (2014 edition) | Only ~30 busiest airports; airfield only | To verify (step 5) |
| OurAirports runways | Estimated capacity for all other airports, via FAA standard capacity per runway layout | Download | Updated often (community data) | Estimate, lower confidence | To verify (step 5) |
| BTS T-100 Segment | Load factor, routes, distance (long-haul share, map arcs) | Download | Monthly, ~3-month lag | US carriers, plus foreign carriers to/from the US | To verify (step 5) |
| BTS On-Time Performance | Delays and cancellations (congestion) | Download | Monthly, ~2-month lag | Reporting carriers only (large airlines) | To verify (step 5) |
| FAA NAS Status | Live delays and ground stops | Live API | Real time | A snapshot only; not in the score, shown as live context | To verify (step 5) |
| FAA NPIAS | Independent check of our ranking (planned development $) | Download | Every 2 years | Not an input to the score | To verify (step 5) |

## Key assumptions

- **Capacity = min(airfield, terminal)** (SCAG constrained-airports rule).
- **Terminal capacity has no public dataset.** Where only runway data exists, capacity is airfield-only and flagged lower confidence.
- **Dated snapshot.** Data is fetched by a script; as-of dates are shown in the app.
- **Missing data stays missing.** Never imputed (see [AGENTS.md](AGENTS.md)).

## Not used

- **OpenSky:** rate limits, and adds little beyond BTS.
- **Census:** regional growth is already reflected in passenger growth and the TAF.
- **OAG, Cirium:** paid.
