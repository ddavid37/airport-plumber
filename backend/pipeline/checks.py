"""Data input checks run before a snapshot is written (DATA.md, "Data input checks").

Freshness and drift compare against the previous snapshot; they come with the
monthly refresh job.
"""

from __future__ import annotations

from typing import Any

US_COUNTRIES = {"US", "PR", "GU", "VI", "MP", "AS"}
IDENTITY_FIELDS = ["code", "name", "state", "hub", "lat", "lon", "country"]
METRIC_KEYS = {"value", "unit", "source", "as_of", "confidence"}
# metric -> (min, max) for non-null values
RANGES = {
    "load_factor_12m": (0, 1.05),
    "delay_pct_12m": (0, 100),
    "delay_pct_2019": (0, 100),
    "taxi_out_min_12m": (0, 60),
    "taxi_out_min_2019": (0, 60),
    "cancel_pct_12m": (0, 100),
    "long_haul_departures_share_12m": (0, 1),
}
UTILIZATION_RANGE = (0, 2)


def run_checks(snapshot: dict[str, Any]) -> list[str]:
    """All failures as readable messages; empty means pass."""
    errors: list[str] = []
    rows = snapshot.get("airports", [])
    present = [a.get("code") for a in rows]
    missing = sorted(set(snapshot.get("scope", [])) - set(present))
    if missing:
        errors.append(f"Completeness: airports in scope but missing: {', '.join(missing)}")
    dupes = sorted({c for c in present if present.count(c) > 1})
    if dupes:
        errors.append(f"Completeness: duplicate airports: {', '.join(dupes)}")
    for a in rows:
        code = a.get("code", "?")
        for f in IDENTITY_FIELDS:
            if a.get(f) in (None, ""):
                errors.append(f"{code}: identity field '{f}' is empty")
        if a.get("country") and a["country"] not in US_COUNTRIES:
            errors.append(f"{code}: matched an airport outside the US ({a['country']})")
        metrics = a.get("metrics", {})
        for k, m in metrics.items():
            if not METRIC_KEYS <= set(m):
                errors.append(f"{code}.{k}: schema, missing {sorted(METRIC_KEYS - set(m))}")
            elif m["value"] is None and not m.get("reason"):
                errors.append(f"{code}.{k}: null without a reason")
        for k, (lo, hi) in RANGES.items():
            v = metrics.get(k, {}).get("value")
            if v is not None and not lo <= v <= hi:
                errors.append(f"{code}.{k}: {v} outside {lo}-{hi}")
        ops = metrics.get("taf_commercial_operations_base", {}).get("value")
        cap = metrics.get("runway_capacity", {}).get("value")
        if ops is not None and cap:
            lo, hi = UTILIZATION_RANGE
            if not lo <= ops / cap <= hi:
                errors.append(f"{code}: runway utilization {ops / cap:.2f} outside {lo}-{hi}")
    return errors
