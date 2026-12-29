"""Agent tools over the snapshot. Every number they return comes from the
snapshot (PostgreSQL, or data/airports.json without DATABASE_URL) or
backend/scoring.py, with source and as-of date.

Each tool returns a JSON-able dict. `map` tells the frontend which airports
to highlight.
"""

from __future__ import annotations

import os
import json
import math
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import psycopg
import requests

from backend import db, rag, scoring

SNAPSHOT = Path(__file__).resolve().parents[1] / "data" / "airports.json"

# Census Bureau regions and divisions, plus two common groupings.
REGIONS = {
    "new england": ["CT", "MA", "ME", "NH", "RI", "VT"],
    "mid-atlantic": ["NJ", "NY", "PA"],
    "northeast": ["CT", "MA", "ME", "NH", "RI", "VT", "NJ", "NY", "PA"],
    "midwest": ["IL", "IN", "MI", "OH", "WI", "IA", "KS", "MN", "MO", "NE", "ND", "SD"],
    "south": ["DE", "DC", "FL", "GA", "MD", "NC", "SC", "VA", "WV", "AL", "KY", "MS", "TN", "AR", "LA", "OK", "TX"],
    "southeast": ["FL", "GA", "NC", "SC", "VA", "AL", "MS", "TN"],
    "west": ["AZ", "CO", "ID", "MT", "NV", "NM", "UT", "WY", "AK", "CA", "HI", "OR", "WA"],
    "mountain": ["AZ", "CO", "ID", "MT", "NV", "NM", "UT", "WY"],
    "pacific": ["AK", "CA", "HI", "OR", "WA"],
    "east coast": ["ME", "NH", "MA", "RI", "CT", "NY", "NJ", "PA", "DE", "MD", "DC", "VA", "NC", "SC", "GA", "FL"],
    "west coast": ["CA", "OR", "WA"],
    "southwest": ["AZ", "NM", "NV", "TX", "OK"],
    "territories": ["PR", "GU", "VI", "MP", "AS"],
}
HUB_NAMES = {"L": "large hub", "M": "medium hub", "S": "small hub"}
VERDICT_ORDER = [scoring.NEED_NOW, scoring.NEED_LATER, scoring.NOT_NEEDED, scoring.INSUFFICIENT]

TOPICS = {
    "congestion": ["delay_pct_12m", "delay_pct_2019", "taxi_out_min_12m", "taxi_out_min_2019", "cancel_pct_12m",
                   "cancel_pct_2019", "worst_month_delay_pct_12m", "seasonality_pp_12m", "load_factor_12m"],
    "demand": ["enplanements_latest", "enplanements_2019", "enplanement_growth_since_2019",
               "taf_commercial_operations_base", "taf_commercial_operations_plus10", "taf_commercial_operations_cagr",
               "passengers_departing_12m"],
    "capacity": ["runway_config", "runway_capacity", "runway_capacity_heavy_mix", "runway_layout_exceeds_table",
                 "taf_commercial_operations_base",
                 "taf_operations_base"],
    "traffic_mix": ["top_airline_share_12m", "long_haul_departures_12m", "long_haul_departures_share_12m", "long_haul_pax_departures_share_12m", "long_haul_pax_share_12m",
                    "departures_12m", "freight_departing_12m", "long_haul_freight_share_12m"],
}


@lru_cache(maxsize=1)
def load_snapshot() -> dict[str, Any]:
    """The current snapshot from PostgreSQL when DATABASE_URL is set, else from data/airports.json."""
    if db.database_url():
        with db.connect() as conn:
            return db.load_current(conn)
    return json.loads(SNAPSHOT.read_text())


def airports() -> dict[str, dict[str, Any]]:
    return {a["code"]: a for a in load_snapshot()["airports"]}


def coverage() -> str:
    rows = airports().values()
    hubs = {h: sum(a["hub"] == h for a in rows) for h in HUB_NAMES}
    if len(rows) > 20:
        return (f"The snapshot covers {len(rows)} FAA hub airports ({hubs['L']} large, {hubs['M']} medium, "
                f"{hubs['S']} small); non-hub airports are out of scope.")
    return f"The snapshot covers {len(rows)} airports ({', '.join(airports())}); results rank only these."


# --- Formatting --------------------------------------------------------------

def display(value: Any, unit: str) -> str | None:
    """A human-readable value the agent can quote as is."""
    if value is None:
        return None
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, str):
        return value
    if unit.startswith("fraction"):
        return f"{value * 100:.1f}%" + ("/yr" if unit.endswith("/year") else "")
    if unit.startswith("%") or unit.startswith("percentage points"):
        return f"{value:.1f}" + ("%" if unit.startswith("%") else " pp")
    if unit == "minutes":
        return f"{value:.1f} min"
    if abs(value) >= 1000:
        return f"{value:,.0f}"
    return f"{value:g}"


def metric_view(m: dict[str, Any]) -> dict[str, Any]:
    out = {"display": display(m["value"], m["unit"]), "unit": m["unit"], "source": m["source"],
           "as_of": m["as_of"], "confidence": m["confidence"]}
    for k in ("note", "reason"):
        if m.get(k):
            out[k] = m[k]
    return out


def score_view(r: scoring.AirportScore) -> dict[str, Any]:
    years = r.years_to_capacity
    return {
        "source": "computed by backend/scoring.py from FAA TAF operations, AC 150/5060-5 runway capacity, BTS and FAA boardings",
        "verdict": r.verdict,
        "verdict_robust": r.verdict_robust,
        "verdict_check": None if r.verdict_robust is None else (
            "Robust: same verdict with the alternative (heavy-mix) runway capacity" if r.verdict_robust else
            f"Depends on the capacity estimate: {r.verdict_heavy_mix} with the alternative (heavy-mix) runway capacity"),
        "verdict_with_heavy_mix_capacity": r.verdict_heavy_mix,
        "capacity_caveat": "Layout exceeds the 1995 FAA table: capacity likely understated" if r.capacity_understated else None,
        "opportunity_score": None if r.opportunity_score is None else round(r.opportunity_score, 1),
        "runway_utilization": None if r.utilization is None else round(r.utilization, 2),
        "runway_utilization_display": None if r.utilization is None else f"{r.utilization * 100:.0f}% of runway capacity",
        "years_to_capacity": None if years is None else "never (forecast growth <= 0)" if years == math.inf else round(years, 1),
        "unmet_demand_ops_at_lead_time": None if r.unmet_demand_ops is None else round(r.unmet_demand_ops),
        "components_0_to_1": {
            "urgency": _r(r.urgency), "terminal_pressure": _r(r.terminal_pressure), "scale": _r(r.scale),
        },
        "weighted_points": weighted_points(r),
        "terminal_pressure_parts_0_to_1": {f"{k}_points": round(v, 2) for k, v in r.terminal_parts.items()},
        "lead_time_years": r.lead_time,
        "weights": r.weights,
        "confidence": "low (runway capacity is an estimate from the 1995 FAA ASV table; terminal capacity has no public data)",
    }


def weighted_points(r: scoring.AirportScore) -> dict[str, float] | None:
    """Each component's contribution to the Opportunity Score (they sum to it, up to rounding)."""
    comps = {"urgency": r.urgency, "terminal": r.terminal_pressure, "scale": r.scale}
    total = sum(r.weights.values())
    if any(v is None for v in comps.values()) or total <= 0:
        return None
    return {k: round(100 * r.weights[k] * comps[k] / total, 1) for k in comps}


def compact_view(m: dict[str, Any]) -> dict[str, Any]:
    """Value, source and date only: keeps comparisons small for token limits."""
    out = {"display": display(m["value"], m["unit"]), "source": m["source"], "as_of": m["as_of"]}
    if m.get("reason"):
        out["reason"] = m["reason"]
    return out


def _r(x: float | None) -> float | None:
    return None if x is None else round(x, 2)


def identity(a: dict[str, Any]) -> dict[str, Any]:
    return {"code": a["code"], "name": a["name"], "city": a["city"], "state": a["state"],
            "hub": HUB_NAMES.get(a["hub"], a["hub"])}


# --- Validation --------------------------------------------------------------

class ToolError(ValueError):
    pass


def check_code(code: str) -> dict[str, Any]:
    code = str(code).strip().upper()
    if not re.fullmatch(r"[A-Z]{3}", code):
        raise ToolError(f"'{code}' is not a 3-letter FAA/IATA airport code")
    if code not in airports():
        raise ToolError(f"{code} is not in the snapshot. {coverage()}")
    return airports()[code]


def check_weights(weights: dict[str, float] | None) -> dict[str, float] | None:
    if not weights:
        return None
    w = {k: float(weights.get(k, 0)) for k in scoring.DEFAULT_WEIGHTS}
    if any(v < 0 for v in w.values()) or sum(w.values()) <= 0:
        raise ToolError("Weights must be >= 0 and not all zero (keys: urgency, terminal, scale)")
    return w


def check_lead_time(lead_time: float | None) -> float:
    lt = scoring.DEFAULT_LEAD_TIME if lead_time is None else float(lead_time)
    if not 1 <= lt <= 15:
        raise ToolError("lead_time must be between 1 and 15 years")
    return lt


# --- Tools -------------------------------------------------------------------

# Keeps ranking results small enough for free-tier token limits (Groq: 8k/min).
DEFAULT_RANK_LIMIT = 20
SHORT_FIELDS = ["rank", "code", "name", "state", "hub", "verdict", "verdict_robust", "capacity_caveat",
                "opportunity_score", "boardings", "runway_utilization", "runway_utilization_display",
                "years_to_capacity", "unmet_demand_ops_at_lead_time", "components_0_to_1", "vs_default"]


def _short(row: dict[str, Any]) -> dict[str, Any]:
    return {k: row[k] for k in SHORT_FIELDS if k in row}


def _assign_ranks(rows: list[dict[str, Any]]) -> None:
    rows.sort(key=lambda x: (VERDICT_ORDER.index(x["verdict"]), -(x["opportunity_score"] or -1)))
    for i, row in enumerate(rows, 1):
        row["rank"] = i


def rank_airports(region: str | None = None, states: list[str] | None = None, weights: dict[str, float] | None = None,
                  lead_time: float | None = None, limit: int | None = DEFAULT_RANK_LIMIT,
                  sort_by: str = "need") -> dict[str, Any]:
    """Rank airports by verdict then Opportunity Score, or by boardings. Short rows; use explain_score for detail."""
    if sort_by not in ("need", "boardings"):
        raise ToolError("sort_by must be 'need' or 'boardings'")
    w, lt = check_weights(weights), check_lead_time(lead_time)
    wanted = set(s.upper() for s in states or [])
    if region:
        key = region.strip().lower()
        if key not in REGIONS:
            raise ToolError(f"Unknown region '{region}'. Known: {', '.join(REGIONS)}; or pass states")
        wanted |= set(REGIONS[key])
    rows = []
    for a in airports().values():
        if wanted and a["state"] not in wanted:
            continue
        r = scoring.score_airport(a, w, lt)
        rows.append({**identity(a), **score_view(r)})
    _assign_ranks(rows)
    if w is not None or lt != scoring.DEFAULT_LEAD_TIME:
        base = [{**identity(a), **score_view(scoring.score_airport(a))} for a in airports().values()
                if not wanted or a["state"] in wanted]
        _assign_ranks(base)
        before = {r["code"]: r for r in base}
        for row in rows:
            old = before[row["code"]]
            row["vs_default"] = {
                "default_rank": old["rank"], "rank_change": old["rank"] - row["rank"],
                "default_score": old["opportunity_score"], "default_verdict": old["verdict"],
                "score_change": None if row["opportunity_score"] is None or old["opportunity_score"] is None
                else round(row["opportunity_score"] - old["opportunity_score"], 1),
            }
    if sort_by == "boardings":
        boardings = {c: a["metrics"]["enplanements_latest"] for c, a in airports().items()}
        rows.sort(key=lambda x: -(boardings[x["code"]]["value"] or 0))
        for i, row in enumerate(rows, 1):
            row["rank"], row["boardings"] = i, metric_view(boardings[row["code"]])
            row.pop("vs_default", None)  # its ranks are by need
    total = len(rows)
    rows = [_short(r) for r in rows[: max(1, int(limit or DEFAULT_RANK_LIMIT))]]
    return {"filter": {"region": region, "states": sorted(wanted) or "all"}, "coverage": coverage(),
            "shown": f"{len(rows)} of {total} airports",
            "weights": w or scoring.DEFAULT_WEIGHTS, "lead_time_years": lt,
            "confidence": "low (runway capacity is an estimate from the 1995 FAA ASV table; terminal capacity has no public data)",
            "method": "Sorted by boardings (passengers boarding, FAA); scores shown for reference" if sort_by == "boardings" else
                      "Sorted by verdict (Need now > Need later > Not needed), then Opportunity Score. "
                      "With custom weights or lead time, vs_default gives rank and score changes against the defaults "
                      "(rank_change > 0 = moved up)",
            "airports": rows, "map": {"highlight": [r["code"] for r in rows]}}


def get_airport_profile(code: str, weights: dict[str, float] | None = None, lead_time: float | None = None) -> dict[str, Any]:
    """All metrics for one airport, with provenance, plus its score."""
    a = check_code(code)
    r = scoring.score_airport(a, check_weights(weights), check_lead_time(lead_time))
    return {**identity(a), "score": score_view(r),
            "metrics": {k: metric_view(m) for k, m in a["metrics"].items()},
            "map": {"highlight": [a["code"]]}}


def compare_airports(codes: list[str], topic: str = "all", weights: dict[str, float] | None = None,
                     lead_time: float | None = None) -> dict[str, Any]:
    """Side-by-side metrics for 2-6 airports on one topic."""
    if not 2 <= len(codes) <= 6:
        raise ToolError("Compare 2 to 6 airports")
    if topic != "all" and topic not in TOPICS:
        raise ToolError(f"Unknown topic '{topic}'. Known: all, {', '.join(TOPICS)}")
    keys = [k for t in (TOPICS if topic == "all" else [topic]) for k in TOPICS[t]]
    keys = list(dict.fromkeys(keys))
    w, lt = check_weights(weights), check_lead_time(lead_time)
    out = []
    for c in codes:
        a = check_code(c)
        out.append({**identity(a), "score": score_view(scoring.score_airport(a, w, lt)),
                    "metrics": {k: compact_view(a["metrics"][k]) for k in keys if k in a["metrics"]}})
    totals = {}
    for k in SUMMABLE:
        metrics = [airports()[a["code"]]["metrics"].get(k) for a in out]
        if k in keys and all(m and m["value"] is not None for m in metrics):
            totals[k] = {"display": display(sum(m["value"] for m in metrics), metrics[0]["unit"]),
                         "airports": [a["code"] for a in out]}
    return {"topic": topic, "airports": out, "group_totals": totals, "map": {"highlight": [a["code"] for a in out]}}


def explain_score(code: str, weights: dict[str, float] | None = None, lead_time: float | None = None) -> dict[str, Any]:
    """How the verdict and Opportunity Score were computed, step by step."""
    a = check_code(code)
    w, lt = check_weights(weights) or scoring.DEFAULT_WEIGHTS, check_lead_time(lead_time)
    r = scoring.score_airport(a, w, lt)
    used = ["taf_commercial_operations_base", "taf_commercial_operations_cagr", "runway_capacity", "runway_config",
            "load_factor_12m", "delay_pct_12m", "taxi_out_min_12m", "enplanement_growth_since_2019", "enplanements_latest"]
    return {
        **identity(a),
        "inputs": {k: metric_view(a["metrics"][k]) for k in used},
        "result": score_view(r),
        "method": {
            "runway_utilization": "commercial operations / runway capacity",
            "years_to_capacity": "ln(capacity / operations) / ln(1 + CAGR); 0 if already over capacity (IATA demand trigger, rearranged)",
            "verdict": f"Need now if years to capacity <= lead time ({lt:g}); Need later if within {scoring.NEED_LATER_HORIZON} more years; else Not needed",
            "unmet_demand": f"operations x (1 + CAGR)^{lt:g} - capacity, floored at 0",
            "urgency": f"1 - years to capacity / {lt + scoring.NEED_LATER_HORIZON:g}, clipped 0..1",
            "terminal_pressure": "mean of proxies on fixed scales: " + "; ".join(
                f"{k} {lo:g}->0, {hi:g}->1" for k, (lo, hi) in scoring.PRESSURE_SCALES.items()),
            "scale": "log10(boardings): 100,000 -> 0, 50,000,000 -> 1",
            "opportunity_score": f"100 x weighted mean of urgency, terminal pressure, scale; weights {w}",
        },
        "map": {"highlight": [a["code"]]},
    }


# Multi-airport metro areas (fixed list): a city name alone misses e.g. Newark for New York.
METROS = {"new york": ["JFK", "LGA", "EWR"], "washington": ["DCA", "IAD", "BWI"],
          "chicago": ["ORD", "MDW"], "bay area": ["SFO", "OAK", "SJC"]}
# Counts that can be added up across airports; compare_airports returns their totals.
SUMMABLE = ["departures_12m", "long_haul_departures_12m", "passengers_departing_12m", "freight_departing_12m",
            "enplanements_latest"]

# Common names that are not substrings of the FAA city field.
PLACE_ALIASES = {"la": "los angeles", "nyc": "new york", "sf": "san francisco", "dc": "washington",
                 "vegas": "las vegas", "philly": "philadelphia", "hartford": "windsor locks",
                 "new york city": "new york", "washington dc": "washington", "washington, dc": "washington",
                 "san francisco bay area": "bay area", "providence": "warwick", "boston logan": "boston",
                 "knoxville": "alcoa", "dallas fort worth": "fort worth", "dallas-fort worth": "fort worth"}


def find_airport(query: str) -> dict[str, Any]:
    """Resolve a city, airport name, state or code to snapshot airports, best matches first."""
    q = str(query).strip().lower()
    if not q:
        raise ToolError("Empty query")
    q = PLACE_ALIASES.get(q, q)
    if q in METROS:
        hits = [{**identity(airports()[c]), "iata": airports()[c].get("iata")} for c in METROS[q] if c in airports()]
        return {"query": query, "metro_area": q.title(), "matches": hits, "map": {"highlight": [h["code"] for h in hits]}}
    ranked = []
    for a in airports().values():
        codes = {a["code"].lower(), (a.get("iata") or "").lower()}
        city, name, state = a["city"].lower(), a["name"].lower(), a["state"].lower()
        if q in codes:
            rank = 0
        elif q == city:
            rank = 1
        elif city.startswith(q) or q in name:
            rank = 2
        elif q == state:
            rank = 3
        elif len(q) >= 4 and q in city:
            rank = 4
        else:
            continue
        ranked.append((rank, a["code"], {**identity(a), "iata": a.get("iata")}))
    ranked.sort(key=lambda x: (x[0], x[1]))
    best = [r for r in ranked if r[0] == ranked[0][0]] if ranked else []
    hits = [h for _, _, h in best][:10]
    if not hits and "," in q:  # "Charlotte, North Carolina" -> "Charlotte"
        place = find_airport(q.split(",")[0])
        if place["matches"]:
            return {**place, "query": query}
    if not hits:
        return {"query": query, "matches": [], "note": "No name match (names are matched literally), which does not mean not covered. "
                "If you know the airport's code, call compare_airports or get_airport_profile with it now; "
                f"say not covered only if that fails. {coverage()}"}
    return {"query": query, "matches": hits, "map": {"highlight": [h["code"] for h in hits]}}


def search_methodology(query: str) -> dict[str, Any]:
    """Passages from the method documents (hybrid RAG: keyword + semantic): how scores, capacity and forecasts work, and their sources."""
    if not db.database_url():
        raise ToolError("Method search needs the database (DATABASE_URL), which is not configured here.")
    try:
        with db.connect() as conn:
            found = rag.search(conn, str(query))
    except (psycopg.Error, requests.RequestException) as e:
        raise ToolError(f"Method search is unavailable right now ({type(e).__name__}).") from e
    if not found:
        raise ToolError("No method passages are loaded: run python -m backend.rag")
    return {"query": query, "passages": found, "map": {},
            "note": "Method text with its source. Cite title and url; airport numbers come only from the data tools."}


TOOLS = {
    "find_airport": find_airport,
    "rank_airports": rank_airports,
    "get_airport_profile": get_airport_profile,
    "compare_airports": compare_airports,
    "explain_score": explain_score,
    "search_methodology": search_methodology,
}

_WEIGHTS_SCHEMA = {
    "type": "object", "description": "Opportunity Score weights (default urgency 50, terminal 30, scale 20)",
    "properties": {
        "urgency": {"type": "number", "description": "Runway capacity timing: years to capacity vs lead time"},
        "terminal": {"type": "number", "description": "Congestion / terminal pressure: load factor, delays, taxi-out, growth since 2019"},
        "scale": {"type": "number", "description": "Passenger volume (boardings)"},
    },
}
_LEAD_SCHEMA = {"type": "number", "description": "Build lead time in years, 1-15 (default 5)"}
_CODE_SCHEMA = {"type": "string", "description": "3-letter FAA airport code, e.g. BOS"}

TOOL_SCHEMAS = [
    {"type": "function", "function": {
        "name": "find_airport",
        "description": "Find hub airports by city, airport name, state or code (e.g. 'Santa Ana', 'Hartford', 'TX'). Use it before other tools when the user names a place instead of a code.",
        "parameters": {"type": "object", "properties": {"query": {"type": "string", "description": "City, airport name, US state (code or name), FAA code, or metro area such as 'New York' or 'Bay Area'"}}, "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "rank_airports",
        "description": "Rank airports for renovation/expansion need: verdict (Need now / Need later / Not needed) then Opportunity Score 0-100. Filter by region or states. For the busiest or largest airports use sort_by 'boardings', never custom weights.",
        "parameters": {"type": "object", "properties": {
            "region": {"type": "string", "enum": [r.title() for r in REGIONS], "description": "US region to rank within; omit for all 144 hubs"},
            "states": {"type": "array", "items": {"type": "string"}, "description": "2-letter state codes to rank within, e.g. [\"CA\", \"NV\"]; combined with region if both are given"},
            "weights": _WEIGHTS_SCHEMA, "lead_time": _LEAD_SCHEMA,
            "limit": {"type": "integer", "description": f"Max rows (default {DEFAULT_RANK_LIMIT})"},
            "sort_by": {"type": "string", "enum": ["need", "boardings"], "description": "need (default) or boardings (busiest first)"}}}}},
    {"type": "function", "function": {
        "name": "get_airport_profile",
        "description": "Every metric for one airport (demand, forecast, runway capacity, load factor, delays, traffic mix, freight) with source and as-of date, plus its score.",
        "parameters": {"type": "object", "properties": {"code": _CODE_SCHEMA, "weights": _WEIGHTS_SCHEMA, "lead_time": _LEAD_SCHEMA},
                       "required": ["code"]}}},
    {"type": "function", "function": {
        "name": "compare_airports",
        "description": "Compare 2-6 airports side by side on one topic: congestion (delays, taxi-out, cancellations, load factor), demand, capacity, traffic_mix (long-haul share, freight), or all.",
        "parameters": {"type": "object", "properties": {
            "codes": {"type": "array", "items": {"type": "string"}, "description": "2-6 FAA airport codes, e.g. [\"LAX\", \"SNA\"]; use find_airport first for city names"},
            "topic": {"type": "string", "enum": ["all", *TOPICS], "description": "Which metrics to compare: congestion, demand, capacity, traffic_mix, or all (default)"},
            "weights": _WEIGHTS_SCHEMA, "lead_time": _LEAD_SCHEMA}, "required": ["codes"]}}},
    {"type": "function", "function": {
        "name": "explain_score",
        "description": "Step-by-step breakdown of how one airport's verdict, unmet demand and Opportunity Score were computed, with every input and formula.",
        "parameters": {"type": "object", "properties": {"code": _CODE_SCHEMA, "weights": _WEIGHTS_SCHEMA, "lead_time": _LEAD_SCHEMA},
                       "required": ["code"]}}},
]


def call_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    """Run a tool by name. Errors come back as {"error": ...} for the agent to report."""
    if name not in TOOLS:
        return {"error": f"Unknown tool {name}"}
    try:
        return TOOLS[name](**args)
    except ToolError as e:
        return {"error": str(e)}
    except TypeError as e:
        return {"error": f"Bad arguments for {name}: {e}"}

SEARCH_SCHEMA = {"type": "function", "function": {
    "name": "search_methodology",
    "description": "Search the method documents (our DESIGN.md and DATA.md, IATA demand-trigger guidance) for how scores, "
                   "verdicts, runway capacity and forecasts work, and the limits of the data. Returns passages with title and url.",
    "parameters": {"type": "object", "properties": {"query": {"type": "string", "description": "A question about the method, definitions or data limits, e.g. 'how is runway capacity estimated?'"}}, "required": ["query"]}}}


def tool_schemas() -> list[dict[str, Any]]:
    """The tools offered to the model: method search only when the database is configured and an
    embedding model is reachable (Azure if configured; Ollama locally, or on Vercel if OLLAMA_BASE_URL is set)."""
    embeddings = rag.azure_embeddings() or not os.environ.get("VERCEL") or os.environ.get("OLLAMA_BASE_URL")
    return TOOL_SCHEMAS + ([SEARCH_SCHEMA] if db.database_url() and embeddings else [])
