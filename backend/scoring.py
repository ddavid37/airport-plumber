"""Deterministic scoring: runway utilization, years to capacity, verdict,
unmet demand and Opportunity Score. Pure functions, no I/O, no LLM.

Method (see PROGRESS.md "Scoring design"):
- Years to capacity rearranges IATA's demand trigger, Trigger = Capacity / (1 + CAGR)^LeadTime
  (IATA, Demand Triggers for Airport Investments).
- Airfield demand is TAF air carrier + air taxi operations; capacity is the
  FAA AC 150/5060-5 Annual Service Volume for the runway layout.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any

DEFAULT_LEAD_TIME = 5
NEED_LATER_HORIZON = 10
DEFAULT_WEIGHTS = {"urgency": 50, "terminal": 30, "scale": 20}

NEED_NOW, NEED_LATER, NOT_NEEDED, INSUFFICIENT = "Need now", "Need later", "Not needed", "Insufficient data"

# Fixed reference scales for terminal-pressure proxies (stated assumptions).
# Each maps a raw value to 0..1 linearly between (low, high), clipped.
# Fixed rather than min-max over the airports in scope, so a score does not
# change when other airports are added.
PRESSURE_SCALES = {
    "load_factor": (0.70, 0.90),      # fraction of seats filled
    "delay_pct": (10.0, 30.0),        # % departures 15+ min late
    "taxi_out_min": (10.0, 25.0),     # minutes
    "growth_since_2019": (-0.20, 0.20),
}
# Scale: log10 of yearly boardings, 100k -> 0, 50M -> 1.
SCALE_RANGE = (5.0, math.log10(50_000_000))


def clip01(x: float) -> float:
    return max(0.0, min(1.0, x))


def linear(value: float, low: float, high: float) -> float:
    return clip01((value - low) / (high - low))


def utilization(operations: float | None, capacity: float | None) -> float | None:
    """Operations / runway capacity."""
    if operations is None or not capacity:
        return None
    return operations / capacity


def years_to_capacity(operations: float | None, capacity: float | None, cagr: float | None) -> float | None:
    """ln(capacity / ops) / ln(1 + CAGR). 0 if already at or over capacity.

    Returns math.inf when growth is zero or negative (never reaches capacity),
    None when an input is missing.
    """
    if operations is None or not capacity or cagr is None or operations <= 0:
        return None
    if operations >= capacity:
        return 0.0
    if cagr <= 0:
        return math.inf
    return math.log(capacity / operations) / math.log(1 + cagr)


def verdict(years: float | None, lead_time: float = DEFAULT_LEAD_TIME, horizon: float = NEED_LATER_HORIZON) -> str:
    """IATA trigger: Need now if capacity is reached within the build lead time;
    Need later if the trigger falls within the next `horizon` years."""
    if years is None:
        return INSUFFICIENT
    if years <= lead_time:
        return NEED_NOW
    if years - lead_time <= horizon:
        return NEED_LATER
    return NOT_NEEDED


def unmet_demand(operations: float | None, capacity: float | None, cagr: float | None,
                 lead_time: float = DEFAULT_LEAD_TIME) -> float | None:
    """Forecast operations at the end of the lead time above runway capacity, floored at 0."""
    if operations is None or not capacity or cagr is None:
        return None
    return max(0.0, operations * (1 + cagr) ** lead_time - capacity)


def urgency(years: float | None, lead_time: float = DEFAULT_LEAD_TIME, horizon: float = NEED_LATER_HORIZON) -> float | None:
    """1 when capacity is reached now, falling linearly to 0 at lead time + horizon."""
    if years is None:
        return None
    return clip01(1 - years / (lead_time + horizon))


def terminal_pressure(load_factor: float | None, delay_pct: float | None, taxi_out_min: float | None,
                      growth_since_2019: float | None) -> tuple[float | None, dict[str, float]]:
    """Mean of the available proxies, each on its fixed 0..1 scale. A signal, not a capacity measure."""
    raw = {"load_factor": load_factor, "delay_pct": delay_pct, "taxi_out_min": taxi_out_min,
           "growth_since_2019": growth_since_2019}
    parts = {k: linear(v, *PRESSURE_SCALES[k]) for k, v in raw.items() if v is not None}
    if not parts:
        return None, {}
    return sum(parts.values()) / len(parts), parts


def scale(enplanements: float | None) -> float | None:
    if not enplanements or enplanements <= 0:
        return None
    return linear(math.log10(enplanements), *SCALE_RANGE)


def opportunity_score(components: dict[str, float | None], weights: dict[str, float] | None = None) -> float | None:
    """0..100 weighted mean of urgency, terminal pressure and scale. None if any is missing."""
    weights = weights or DEFAULT_WEIGHTS
    if any(components.get(k) is None for k in weights):
        return None
    total = sum(weights.values())
    if total <= 0:
        return None
    return 100 * sum(weights[k] * components[k] for k in weights) / total


@dataclass
class AirportScore:
    code: str
    utilization: float | None
    years_to_capacity: float | None
    verdict: str
    unmet_demand_ops: float | None
    urgency: float | None
    terminal_pressure: float | None
    terminal_parts: dict[str, float]
    scale: float | None
    opportunity_score: float | None
    lead_time: float
    weights: dict[str, float]
    # Robustness: the verdict again with the heavy-mix capacity (same FAA table, more
    # heavy aircraft). Robust when both agree; otherwise it depends on the capacity estimate.
    verdict_heavy_mix: str = INSUFFICIENT
    verdict_robust: bool | None = None
    capacity_understated: bool = False

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        if d["years_to_capacity"] == math.inf:
            d["years_to_capacity"] = "never (forecast growth <= 0)"
        return d


def score_airport(airport: dict[str, Any], weights: dict[str, float] | None = None,
                  lead_time: float = DEFAULT_LEAD_TIME) -> AirportScore:
    """Score one snapshot row (data/airports.json format)."""
    v = {k: m["value"] for k, m in airport["metrics"].items()}
    ops, cap, cagr = v.get("taf_commercial_operations_base"), v.get("runway_capacity"), v.get("taf_commercial_operations_cagr")
    years = years_to_capacity(ops, cap, cagr)
    alt = verdict(years_to_capacity(ops, v.get("runway_capacity_heavy_mix"), cagr), lead_time)
    base = verdict(years, lead_time)
    urg = urgency(years, lead_time)
    pressure, parts = terminal_pressure(v.get("load_factor_12m"), v.get("delay_pct_12m"),
                                        v.get("taxi_out_min_12m"), v.get("enplanement_growth_since_2019"))
    sc = scale(v.get("enplanements_latest"))
    weights = weights or DEFAULT_WEIGHTS
    return AirportScore(
        code=airport["code"],
        utilization=utilization(ops, cap),
        years_to_capacity=years,
        verdict=base,
        unmet_demand_ops=unmet_demand(ops, cap, cagr, lead_time),
        urgency=urg,
        terminal_pressure=pressure,
        terminal_parts=parts,
        scale=sc,
        opportunity_score=opportunity_score({"urgency": urg, "terminal": pressure, "scale": sc}, weights),
        lead_time=lead_time,
        weights=dict(weights),
        verdict_heavy_mix=alt,
        verdict_robust=None if INSUFFICIENT in (base, alt) else base == alt,
        capacity_understated=bool(v.get("runway_layout_exceeds_table")),
    )
