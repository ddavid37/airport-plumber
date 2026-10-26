"""Runway capacity estimate (method A).

Each airport's runway layout is mapped to one of the 19 runway-use
configurations in FAA AC 150/5060-5 (Change 2, 1995), Figure 2-1, and the
Annual Service Volume (ASV) for that configuration is used as its annual
airfield capacity.

Values were transcribed by hand from Figure 2-1, pages 8-11:
https://www.faa.gov/documentLibrary/media/Advisory_Circular/150_5060_5.pdf
"""

from __future__ import annotations

import math
from dataclasses import dataclass

SOURCE_URL = "https://www.faa.gov/documentLibrary/media/Advisory_Circular/150_5060_5.pdf"

# Mix index = %C + 3 x %D (aircraft classes by weight). Commercial hubs are
# dominated by class C airliners, so 81-120 is the default band. 121-180 is
# kept for a sensitivity check (hubs with many heavy widebodies).
MIX_BANDS = ("81-120", "121-180")
DEFAULT_MIX_BAND = "81-120"


@dataclass(frozen=True)
class Capacity:
    vfr_per_hour: int
    ifr_per_hour: int
    asv_per_year: int


# config -> (description, figure page, {mix band: Capacity})
ASV_TABLE: dict[int, tuple[str, int, dict[str, Capacity]]] = {
    1: ("Single runway", 8, {"81-120": Capacity(55, 53, 210_000), "121-180": Capacity(51, 50, 240_000)}),
    2: ("Two parallel runways, 700-2,499 ft apart", 8, {"81-120": Capacity(105, 59, 285_000), "121-180": Capacity(94, 60, 340_000)}),
    3: ("Two parallel runways, 2,500-4,299 ft apart", 8, {"81-120": Capacity(111, 70, 300_000), "121-180": Capacity(103, 75, 365_000)}),
    4: ("Two parallel runways, 4,300+ ft apart", 8, {"81-120": Capacity(111, 105, 315_000), "121-180": Capacity(103, 99, 370_000)}),
    5: ("Four parallel runways, two close pairs", 8, {"81-120": Capacity(149, 70, 310_000), "121-180": Capacity(129, 75, 375_000)}),
    6: ("Three parallel runways, close pair + intermediate", 9, {"81-120": Capacity(161, 70, 315_000), "121-180": Capacity(146, 75, 385_000)}),
    7: ("Three parallel runways, close pair + independent", 9, {"81-120": Capacity(161, 117, 510_000), "121-180": Capacity(146, 120, 645_000)}),
    8: ("Four parallel runways, two independent close pairs", 9, {"81-120": Capacity(210, 117, 565_000), "121-180": Capacity(189, 120, 675_000)}),
    9: ("Single runway + crossing runway", 9, {"81-120": Capacity(76, 59, 225_000), "121-180": Capacity(72, 60, 265_000)}),
    10: ("Close parallels + crossing runway", 9, {"81-120": Capacity(105, 59, 285_000), "121-180": Capacity(94, 60, 340_000)}),
    11: ("Intermediate parallels + crossing runway", 10, {"81-120": Capacity(111, 70, 300_000), "121-180": Capacity(103, 75, 365_000)}),
    12: ("Independent parallels + crossing runway", 10, {"81-120": Capacity(111, 105, 315_000), "121-180": Capacity(103, 99, 370_000)}),
    13: ("Two close parallel pairs, crossing", 10, {"81-120": Capacity(138, 59, 295_000), "121-180": Capacity(125, 60, 350_000)}),
}

# Runways shorter than this are not used by airline traffic in this estimate.
MIN_RUNWAY_FT = 5_000
# Headings within this many degrees count as one orientation (parallel).
PARALLEL_TOLERANCE_DEG = 15
CLOSE_FT = 2_500
INDEPENDENT_FT = 4_300


@dataclass(frozen=True)
class Runway:
    ident: str
    length_ft: float
    heading_deg: float
    lat1: float
    lon1: float
    lat2: float
    lon2: float


@dataclass(frozen=True)
class Layout:
    config: int
    description: str
    page: int
    runways_used: tuple[str, ...]
    note: str
    # Figure 2-1 covers at most 4 parallel runways plus one crossing runway or pair;
    # bigger layouts (e.g. DFW, ORD, BOS) map to the nearest config, understating capacity.
    exceeds_table: bool = False


def _to_feet(lat: float, lon: float, lat0: float) -> tuple[float, float]:
    """Local flat projection, accurate enough within one airport."""
    ft_per_deg = 364_000.0
    return lon * ft_per_deg * math.cos(math.radians(lat0)), lat * ft_per_deg


def centerline_separation_ft(a: Runway, b: Runway) -> float:
    """Perpendicular distance from the midpoint of b to the centerline of a."""
    lat0 = a.lat1
    ax1, ay1 = _to_feet(a.lat1, a.lon1, lat0)
    ax2, ay2 = _to_feet(a.lat2, a.lon2, lat0)
    bx1, by1 = _to_feet(b.lat1, b.lon1, lat0)
    bx2, by2 = _to_feet(b.lat2, b.lon2, lat0)
    mx, my = (bx1 + bx2) / 2, (by1 + by2) / 2
    dx, dy = ax2 - ax1, ay2 - ay1
    return abs(dy * (mx - ax1) - dx * (my - ay1)) / math.hypot(dx, dy)


def _same_orientation(h1: float, h2: float) -> bool:
    diff = abs(h1 % 180 - h2 % 180)
    return min(diff, 180 - diff) <= PARALLEL_TOLERANCE_DEG


def group_by_orientation(runways: list[Runway]) -> list[list[Runway]]:
    """Groups of parallel runways, largest group (then longest) first."""
    groups: list[list[Runway]] = []
    for rw in runways:
        for g in groups:
            if _same_orientation(g[0].heading_deg, rw.heading_deg):
                g.append(rw)
                break
        else:
            groups.append([rw])
    return sorted(groups, key=lambda g: (len(g), sum(r.length_ft for r in g)), reverse=True)


def classify_layout(runways: list[Runway]) -> Layout | None:
    """Map a runway layout to the closest FAA Figure 2-1 configuration."""
    usable = [r for r in runways if r.length_ft >= MIN_RUNWAY_FT]
    if not usable:
        return None
    groups = group_by_orientation(usable)
    main, others = groups[0], groups[1:]
    crossing = len(others) > 0
    seps = sorted(
        centerline_separation_ft(main[i], main[j])
        for i in range(len(main))
        for j in range(i + 1, len(main))
    )
    n = len(main)
    if n == 1:
        config = 9 if crossing else 1
    elif n == 2:
        s = seps[0]
        base = 2 if s < CLOSE_FT else 3 if s < INDEPENDENT_FT else 4
        if crossing and len(others[0]) >= 2 and base == 2:
            config = 13
        else:
            config = base + 8 if crossing else base
    elif n == 3:
        config = 7 if seps[-1] >= INDEPENDENT_FT else 6
    else:
        config = 8 if seps[-1] >= INDEPENDENT_FT else 5
    desc, page, _ = ASV_TABLE[config]
    note = f"{n} parallel runway(s) >= {MIN_RUNWAY_FT:,} ft"
    if seps:
        note += f", separations {', '.join(f'{s:,.0f} ft' for s in seps)}"
    if crossing:
        note += f"; {sum(len(g) for g in others)} crossing runway(s)"
    crossing_count = sum(len(g) for g in others)
    exceeds = n > 4 or crossing_count > 2
    return Layout(config, desc, page, tuple(r.ident for r in usable), note, exceeds)


def annual_service_volume(config: int, mix_band: str = DEFAULT_MIX_BAND) -> Capacity:
    return ASV_TABLE[config][2][mix_band]
