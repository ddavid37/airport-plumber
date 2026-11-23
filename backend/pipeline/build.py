"""Build the snapshot: one row per airport, every metric with its source.

Saved to PostgreSQL when DATABASE_URL is set (one transaction, then marked
current) and always exported to data/airports.json.

Run from the repo root:
    python -m backend.pipeline.build                      # all FAA hubs (large, medium, small)
    python -m backend.pipeline.build --airports BOS,SFO   # a quick subset

Each metric is {value, unit, source, as_of, confidence}. Missing data stays
null with a reason; nothing is imputed.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from backend import db
from backend.pipeline import capacity, checks, sources

HUB_CATEGORIES = ("L", "M", "S")  # FAA large, medium, small hubs

# Airports whose code changed: current FAA code -> older codes still used by
# some sources. Palm Beach International became President Donald J Trump
# International (DJT): the CY2025 FAA boardings file and OurAirports use DJT,
# while CY2019 boardings, TAF 2025 and BTS files before the change use PBI.
CODE_ALIASES = {"DJT": ["PBI"]}
# US states plus territories that have FAA hubs (Puerto Rico, Guam, Virgin Islands, ...).
US_COUNTRIES = {"US", "PR", "GU", "VI", "MP", "AS"}
OUTPUT = Path(__file__).resolve().parents[2] / "data" / "airports.json"

LONG_HAUL_MILES = 3_000
PASSENGER_CLASSES = {"F", "L"}  # scheduled and non-scheduled passenger service
BASELINE_YEAR = 2019
FORECAST_HORIZON_YEARS = 10

Metric = dict[str, Any]


def metric(value: float | int | str | None, unit: str, source: str, as_of: str,
           confidence: str, reason: str | None = None, note: str | None = None) -> Metric:
    """One metric with provenance. A None value must come with a reason."""
    if value is None and not reason:
        raise ValueError("Missing value needs a reason")
    if isinstance(value, float):
        value = None if math.isnan(value) else round(value, 4)
        if value is None and not reason:
            reason = "Not available in source"
    m: Metric = {"value": value, "unit": unit, "source": source, "as_of": as_of, "confidence": confidence}
    if reason:
        m["reason"] = reason
    if note:
        m["note"] = note
    return m


def hub_codes(enplanements: pd.DataFrame) -> list[str]:
    """All FAA hub airports (large, medium, small) in the boardings file."""
    return sorted(enplanements.index[enplanements["Hub"].isin(HUB_CATEGORIES)])


def apply_aliases(codes: pd.Series) -> pd.Series:
    """Rename older codes to the current FAA code."""
    return codes.replace({old: new for new, olds in CODE_ALIASES.items() for old in olds})


def match_ourairports(oa: pd.DataFrame, code: str) -> pd.DataFrame:
    """The OurAirports row for an FAA code, US only.

    Matching on FAA code (`local_code`), not IATA: FAA and IATA codes differ at
    some airports (Glacier Park: FAA GPI, IATA FCA), and an IATA match can land
    abroad (IATA GPI is Guapi, Colombia).
    """
    us = oa[oa["iso_country"].isin(US_COUNTRIES)]
    for col, val in [("local_code", code), ("ident", f"K{code}"), ("iata_code", code)]:
        hit = us[us[col] == val]
        if not hit.empty:
            return hit.head(1)
    return us.head(0)


def bts_code_map(codes: list[str], oa: pd.DataFrame) -> dict[str, str]:
    """BTS uses IATA codes: map each IATA (and older) code to our FAA code."""
    out: dict[str, str] = {}
    for code in codes:
        out[code] = code
        row = match_ourairports(oa, code)
        if not row.empty and pd.notna(row["iata_code"].iloc[0]):
            out[str(row["iata_code"].iloc[0])] = code
        for old in CODE_ALIASES.get(code, []):
            out[old] = code
    return out


def cagr(start: float, end: float, years: int) -> float | None:
    if start <= 0 or end <= 0 or years <= 0:
        return None
    return (end / start) ** (1 / years) - 1


# --- FAA enplanements -------------------------------------------------------

def load_enplanements(path: Path) -> pd.DataFrame:
    df = pd.read_excel(path)
    col = next(c for c in df.columns if re.fullmatch(r"CY \d\d Enplanements", str(c)))
    df = df.rename(columns={col: "enplanements", "Locid": "code"})
    df["code"] = df["code"].astype(str).str.strip()
    return df.set_index("code")


# --- FAA TAF operations -----------------------------------------------------

TAF_OPS_COLUMNS = ["itn_Ac", "itn_at", "itn_ga", "itn_mil", "loc_ga", "loc_mil"]
# Airline + air taxi: the traffic that uses the airline runways in our capacity
# estimate. General aviation and military often use shorter runways we skip.
TAF_COMMERCIAL_COLUMNS = ["itn_Ac", "itn_at"]


def load_taf_operations(zip_path: Path) -> pd.DataFrame:
    with zipfile.ZipFile(zip_path) as z:
        df = pd.read_excel(z.open("AirportsOperations.xlsx"))
    df["locid"] = df["locid"].astype(str).str.strip()
    df["ops"] = df[TAF_OPS_COLUMNS].sum(axis=1)
    df["commercial_ops"] = df[TAF_COMMERCIAL_COLUMNS].sum(axis=1)
    return df


def taf_projection(taf: pd.DataFrame, code: str, column: str = "ops") -> tuple[int, float, float] | None:
    """(base year, ops in base year, ops BASE + horizon). Base = last actual year."""
    rows = taf[taf["locid"] == code]
    hist = rows[rows["scenario"] == 0]
    fcst = rows[rows["scenario"] == 1]
    if hist.empty or fcst.empty:
        return None
    base_year = int(hist["ayear"].max())
    target = fcst[fcst["ayear"] == base_year + FORECAST_HORIZON_YEARS]
    if target.empty:
        return None
    base = float(hist.loc[hist["ayear"] == base_year, column].iloc[0])
    return base_year, base, float(target[column].iloc[0])


# --- OurAirports runways ----------------------------------------------------

def _heading(row: pd.Series) -> float | None:
    if pd.notna(row["le_heading_degT"]):
        return float(row["le_heading_degT"])
    if any(pd.isna(row[c]) for c in ["le_latitude_deg", "le_longitude_deg", "he_latitude_deg", "he_longitude_deg"]):
        return None
    dlon = math.radians(row["he_longitude_deg"] - row["le_longitude_deg"])
    lat1, lat2 = math.radians(row["le_latitude_deg"]), math.radians(row["he_latitude_deg"])
    x = math.sin(dlon) * math.cos(lat2)
    y = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(dlon)
    return math.degrees(math.atan2(x, y)) % 360


def runways_for(rw: pd.DataFrame, ident: str) -> list[capacity.Runway]:
    rows = rw[(rw["airport_ident"] == ident) & (rw["closed"] == 0)]
    out = []
    for _, r in rows.iterrows():
        heading = _heading(r)
        coords = [r["le_latitude_deg"], r["le_longitude_deg"], r["he_latitude_deg"], r["he_longitude_deg"]]
        if heading is None or pd.isna(r["length_ft"]) or any(pd.isna(c) for c in coords):
            continue
        out.append(capacity.Runway(f"{r['le_ident']}/{r['he_ident']}", float(r["length_ft"]), heading, *map(float, coords)))
    return out


def layout_for(rw: pd.DataFrame, ident: str) -> capacity.Layout | None:
    """Runway layout; a single long runway is config 1 even without coordinates."""
    layout = capacity.classify_layout(runways_for(rw, ident))
    if layout:
        return layout
    rows = rw[(rw["airport_ident"] == ident) & (rw["closed"] == 0) & (rw["length_ft"] >= capacity.MIN_RUNWAY_FT)]
    if len(rows) == 1:
        r = rows.iloc[0]
        desc, page, _ = capacity.ASV_TABLE[1]
        return capacity.Layout(1, desc, page, (f"{r['le_ident']}/{r['he_ident']}",),
                               "1 runway >= 5,000 ft (no coordinates in OurAirports; one runway needs none)")
    return None


# --- BTS T-100 ---------------------------------------------------------------

def _canon(column: str) -> str:
    """Compare column names ignoring case and punctuation: DepDel15 == DEP_DEL15."""
    return re.sub(r"[^A-Z0-9]", "", column.upper())


def read_transtats(paths: list[Path], codes: dict[str, str] | list[str], fields: list[str]) -> pd.DataFrame:
    """Read the given fields from TranStats zips, keeping rows for our airports.

    `codes` maps BTS codes to our FAA codes (a plain list means same codes).

    On-Time downloads ignore the field selection and return every column in
    CamelCase, so columns are matched to `fields` by canonical name.
    """
    wanted = {_canon(f): f for f in fields}
    frames = []
    for p in paths:
        with zipfile.ZipFile(p) as z:
            name = next(n for n in z.namelist() if n.endswith(".csv") and "Documentation" not in n)
            df = pd.read_csv(z.open(name), usecols=lambda c: _canon(c) in wanted, low_memory=False)
        df = df.rename(columns=lambda c: wanted[_canon(c)])
        code_map = codes if isinstance(codes, dict) else {c: c for c in codes}
        df = df[df["ORIGIN"].isin(code_map)].copy()
        df["ORIGIN"] = df["ORIGIN"].map(code_map)
        frames.append(df)
    return pd.concat(frames, ignore_index=True)


def t100_metrics(df: pd.DataFrame) -> pd.DataFrame:
    """Per origin airport: passengers, seats, load factor, long-haul shares, freight."""
    pax = df[df["CLASS"].isin(PASSENGER_CLASSES)]
    long = df["DISTANCE"] >= LONG_HAUL_MILES
    out = pd.DataFrame({
        "passengers": pax.groupby("ORIGIN")["PASSENGERS"].sum(),
        "seats": pax.groupby("ORIGIN")["SEATS"].sum(),
        "long_haul_passengers": pax[long.loc[pax.index]].groupby("ORIGIN")["PASSENGERS"].sum(),
        "departures": df.groupby("ORIGIN")["DEPARTURES_PERFORMED"].sum(),
        "long_haul_departures": df[long].groupby("ORIGIN")["DEPARTURES_PERFORMED"].sum(),
        "pax_departures": pax.groupby("ORIGIN")["DEPARTURES_PERFORMED"].sum(),
        "long_haul_pax_departures": pax[long.loc[pax.index]].groupby("ORIGIN")["DEPARTURES_PERFORMED"].sum(),
        "freight_lbs": df.groupby("ORIGIN")["FREIGHT"].sum(),
        "long_haul_freight_lbs": df[long].groupby("ORIGIN")["FREIGHT"].sum(),
    }).fillna(0)
    out["load_factor"] = out["passengers"] / out["seats"].where(out["seats"] > 0)
    out["long_haul_pax_share"] = out["long_haul_passengers"] / out["passengers"].where(out["passengers"] > 0)
    out["long_haul_departures_share"] = out["long_haul_departures"] / out["departures"].where(out["departures"] > 0)
    out["long_haul_pax_departures_share"] = out["long_haul_pax_departures"] / out["pax_departures"].where(out["pax_departures"] > 0)
    out["long_haul_freight_share"] = out["long_haul_freight_lbs"] / out["freight_lbs"].where(out["freight_lbs"] > 0)
    return out


# --- BTS On-Time -------------------------------------------------------------

def ontime_metrics(df: pd.DataFrame) -> pd.DataFrame:
    """Per origin airport: delay %, cancel %, taxi-out, worst month, seasonality."""
    flown = df[df["CANCELLED"] == 0]
    monthly = flown.groupby(["ORIGIN", "YEAR", "MONTH"])["DEP_DEL15"].mean() * 100
    out = pd.DataFrame({
        "flights": df.groupby("ORIGIN").size(),
        "delay_pct": flown.groupby("ORIGIN")["DEP_DEL15"].mean() * 100,
        "cancel_pct": df.groupby("ORIGIN")["CANCELLED"].mean() * 100,
        "taxi_out_min": flown.groupby("ORIGIN")["TAXI_OUT"].mean(),
        "worst_month_delay_pct": monthly.groupby("ORIGIN").max(),
        "best_month_delay_pct": monthly.groupby("ORIGIN").min(),
    })
    worst = monthly.groupby("ORIGIN").idxmax()
    out["worst_month"] = worst.map(lambda k: f"{k[1]}-{k[2]:02d}")
    out["seasonality_pp"] = out["worst_month_delay_pct"] - out["best_month_delay_pct"]
    if "REPORTING_AIRLINE" in df:
        by_airline = df.groupby(["ORIGIN", "REPORTING_AIRLINE"]).size()
        top = by_airline.groupby("ORIGIN").idxmax()
        out["top_airline"] = top.map(lambda k: k[1])
        out["top_airline_share"] = by_airline.groupby("ORIGIN").max() / out["flights"]
    return out


def _period(months: list[tuple[int, int]]) -> str:
    (y1, m1), (y2, m2) = months[0], months[-1]
    return f"{y1}-{m1:02d} to {y2}-{m2:02d}"


# --- Assemble ----------------------------------------------------------------

def _get(df: pd.DataFrame, code: str, col: str) -> float:
    return float(df.at[code, col]) if code in df.index and pd.notna(df.at[code, col]) else float("nan")


def build(codes: list[str] | None = None) -> dict[str, Any]:
    """Snapshot for the given FAA codes, or all hubs when codes is None."""
    enp_latest = load_enplanements(sources.download(sources.ENPLANEMENT_URLS[2025], "enplanements_cy2025.xlsx"))
    enp_2019 = load_enplanements(sources.download(sources.ENPLANEMENT_URLS[2019], "enplanements_cy2019.xlsx"))
    enp_2019.index = apply_aliases(enp_2019.index.to_series())
    taf = load_taf_operations(sources.download(sources.TAF_URL, "taf_2025.zip"))
    taf["locid"] = apply_aliases(taf["locid"])
    oa_airports = pd.read_csv(sources.download(sources.OURAIRPORTS_AIRPORTS_URL, "ourairports_airports.csv"), keep_default_na=False, na_values=[""])
    oa_runways = pd.read_csv(sources.download(sources.OURAIRPORTS_RUNWAYS_URL, "ourairports_runways.csv"))
    if codes is None:
        codes = hub_codes(enp_latest)
    bts_codes = bts_code_map(codes, oa_airports)

    t100_months = sources.last_12_months(*sources.transtats_latest(sources.T100_TABLE))
    t100 = t100_metrics(read_transtats(
        [sources.transtats_month(sources.T100_TABLE, sources.T100_FIELDS, y, m) for y, m in t100_months], bts_codes, sources.T100_FIELDS))

    otp_months = sources.last_12_months(*sources.transtats_latest(sources.ONTIME_TABLE))
    otp_2019_months = [(BASELINE_YEAR, m) for m in range(1, 13)]
    otp = ontime_metrics(read_transtats(
        [sources.transtats_month(sources.ONTIME_TABLE, sources.ONTIME_FIELDS, y, m) for y, m in otp_months], bts_codes, sources.ONTIME_FIELDS))
    otp_2019 = ontime_metrics(read_transtats(
        [sources.transtats_month(sources.ONTIME_TABLE, sources.ONTIME_FIELDS, y, m) for y, m in otp_2019_months], bts_codes, sources.ONTIME_FIELDS))

    t100_as_of, otp_as_of = _period(t100_months), _period(otp_months)
    airports = []
    for code in codes:
        if code not in enp_latest.index:
            raise ValueError(f"{code} is not in the FAA enplanements file")
        faa = enp_latest.loc[code]
        oa = match_ourairports(oa_airports, code)
        lat = float(oa["latitude_deg"].iloc[0]) if not oa.empty else None
        lon = float(oa["longitude_deg"].iloc[0]) if not oa.empty else None
        m: dict[str, Metric] = {}

        e_now, e_2019 = _get(enp_latest, code, "enplanements"), _get(enp_2019, code, "enplanements")
        m["enplanements_latest"] = metric(e_now, "passengers/year", "faa_enplanements", "CY2025", "high")
        m["enplanements_2019"] = metric(e_2019, "passengers/year", "faa_enplanements", "CY2019", "high")
        growth = e_now / e_2019 - 1 if e_2019 > 0 else float("nan")
        m["enplanement_growth_since_2019"] = metric(growth, "fraction", "faa_enplanements", "CY2019 to CY2025", "high")

        for prefix, column, note in [
            ("taf_operations", "ops", "All operations (air carrier, air taxi, general aviation, military)"),
            ("taf_commercial_operations", "commercial_ops", "Air carrier + air taxi operations; used for runway utilization"),
        ]:
            proj = taf_projection(taf, code, column)
            if proj:
                base_year, base, future = proj
                m[f"{prefix}_base"] = metric(base, "operations/year", "faa_taf", f"FY{base_year} (actual)", "high", note=note)
                m[f"{prefix}_plus10"] = metric(future, "operations/year", "faa_taf", f"FY{base_year + FORECAST_HORIZON_YEARS} (forecast)", "medium", note=note)
                m[f"{prefix}_cagr"] = metric(cagr(base, future, FORECAST_HORIZON_YEARS), "fraction/year", "faa_taf",
                                             f"FY{base_year}-FY{base_year + FORECAST_HORIZON_YEARS}", "medium", note=note)
            else:
                for k in ["base", "plus10", "cagr"]:
                    m[f"{prefix}_{k}"] = metric(None, "", "faa_taf", "TAF 2025", "none", reason="Airport or forecast year not in TAF")

        layout = None if oa.empty else layout_for(oa_runways, oa["ident"].iloc[0])
        if layout:
            cap = capacity.annual_service_volume(layout.config)
            heavy = capacity.annual_service_volume(layout.config, "121-180")
            m["runway_config"] = metric(layout.config, "FAA config no.", "faa_ac_150_5060_5", "AC 150/5060-5 CHG 2 (1995)", "low",
                                        note=f"{layout.description} (Figure 2-1, p. {layout.page}); {layout.note}")
            m["runway_capacity"] = metric(cap.asv_per_year, "operations/year", "faa_ac_150_5060_5", "AC 150/5060-5 CHG 2 (1995)", "low",
                                          note=f"Estimate: Annual Service Volume, mix index {capacity.DEFAULT_MIX_BAND}; runways from OurAirports")
            m["runway_capacity_heavy_mix"] = metric(heavy.asv_per_year, "operations/year", "faa_ac_150_5060_5", "AC 150/5060-5 CHG 2 (1995)", "low",
                                                    note="Sensitivity: mix index 121-180 (many heavy aircraft)")
            m["runway_layout_exceeds_table"] = metric(layout.exceeds_table, "yes/no", "faa_ac_150_5060_5", "AC 150/5060-5 CHG 2 (1995)", "high",
                                                      note="Yes: more runways than Figure 2-1 covers (4 parallels + 1 crossing runway or pair), so capacity is likely understated")
        else:
            for k in ["runway_config", "runway_capacity", "runway_capacity_heavy_mix", "runway_layout_exceeds_table"]:
                m[k] = metric(None, "", "faa_ac_150_5060_5", "", "none", reason=f"No usable runway data (>= {capacity.MIN_RUNWAY_FT:,} ft) in OurAirports")

        m["passengers_departing_12m"] = metric(_get(t100, code, "passengers"), "passengers", "bts_t100", t100_as_of, "high")
        m["load_factor_12m"] = metric(_get(t100, code, "load_factor"), "fraction", "bts_t100", t100_as_of, "high")
        m["long_haul_pax_share_12m"] = metric(_get(t100, code, "long_haul_pax_share"), "fraction", "bts_t100", t100_as_of, "high",
                                              note=f"Departing passengers on segments >= {LONG_HAUL_MILES:,} miles")
        m["departures_12m"] = metric(_get(t100, code, "departures"), "flights", "bts_t100", t100_as_of, "high",
                                     note="Departures performed, passenger and cargo")
        m["long_haul_departures_12m"] = metric(_get(t100, code, "long_haul_departures"), "flights", "bts_t100", t100_as_of, "high",
                                               note=f"Departing flights (passenger and cargo) on segments >= {LONG_HAUL_MILES:,} miles")
        m["long_haul_departures_share_12m"] = metric(_get(t100, code, "long_haul_departures_share"), "fraction", "bts_t100", t100_as_of, "high",
                                                     note=f"Share of all departing flights (passenger and cargo) on segments >= {LONG_HAUL_MILES:,} miles")
        m["long_haul_pax_departures_share_12m"] = metric(_get(t100, code, "long_haul_pax_departures_share"), "fraction", "bts_t100", t100_as_of, "high",
                                                         note=f"Share of departing passenger flights on segments >= {LONG_HAUL_MILES:,} miles")
        m["freight_departing_12m"] = metric(_get(t100, code, "freight_lbs"), "lbs", "bts_t100", t100_as_of, "high")
        m["long_haul_freight_share_12m"] = metric(_get(t100, code, "long_haul_freight_share"), "fraction", "bts_t100", t100_as_of, "high",
                                                  note=f"Departing freight on segments >= {LONG_HAUL_MILES:,} miles")

        for suffix, df, as_of in [("12m", otp, otp_as_of), ("2019", otp_2019, str(BASELINE_YEAR))]:
            m[f"delay_pct_{suffix}"] = metric(_get(df, code, "delay_pct"), "% of departures 15+ min late", "bts_ontime", as_of, "high")
            m[f"taxi_out_min_{suffix}"] = metric(_get(df, code, "taxi_out_min"), "minutes", "bts_ontime", as_of, "high")
            m[f"cancel_pct_{suffix}"] = metric(_get(df, code, "cancel_pct"), "% of departures", "bts_ontime", as_of, "high")
        worst = otp.at[code, "worst_month"] if code in otp.index else None
        m["worst_month_delay_pct_12m"] = metric(_get(otp, code, "worst_month_delay_pct"), "% of departures 15+ min late", "bts_ontime", otp_as_of, "high",
                                                note=f"Worst month: {worst}" if worst else None)
        top_airline = otp.at[code, "top_airline"] if code in otp.index and "top_airline" in otp else None
        m["top_airline_share_12m"] = metric(_get(otp, code, "top_airline_share"), "fraction", "bts_ontime", otp_as_of, "medium",
                                            note=(f"Top airline: {top_airline} (operating carrier). BTS reporting carriers only; "
                                                  "regional partners count separately, so hub dominance is understated") if top_airline else None)
        m["seasonality_pp_12m"] = metric(_get(otp, code, "seasonality_pp"), "percentage points (worst - best month)", "bts_ontime", otp_as_of, "high")

        airports.append({
            "code": code, "name": str(faa["Airport Name"]), "city": str(faa["City"]), "state": str(faa["ST"]),
            "hub": str(faa["Hub"]), "lat": lat, "lon": lon,
            "country": None if oa.empty else str(oa["iso_country"].iloc[0]),
            "iata": None if oa.empty or pd.isna(oa["iata_code"].iloc[0]) else str(oa["iata_code"].iloc[0]),
            "metrics": m,
        })

    return {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "scope": codes,
        "sources": sources.SOURCES,
        "airports": airports,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--airports", help="Comma-separated FAA codes (default: all hubs)")
    args = parser.parse_args()
    codes = [c.strip().upper() for c in args.airports.split(",") if c.strip()] if args.airports else None
    snapshot = build(codes)
    errors = checks.run_checks(snapshot)
    if errors:
        raise SystemExit("Data checks failed; snapshot not written:\n- " + "\n- ".join(errors))
    if db.database_url():
        with db.connect() as conn:
            db.init_schema(conn)
            print(f"Saved snapshot {db.save_snapshot(conn, snapshot)} to the database, now current")
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(snapshot, indent=2) + "\n")
    print(f"Wrote {OUTPUT} ({len(snapshot['airports'])} airports)")


if __name__ == "__main__":
    main()
