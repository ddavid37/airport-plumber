import math

import pytest

from backend import scoring as s


def test_utilization():
    assert s.utilization(150, 300) == 0.5
    assert s.utilization(None, 300) is None
    assert s.utilization(150, 0) is None


def test_years_to_capacity():
    # 100 -> 200 at 10%/yr: ln 2 / ln 1.1 = 7.27 years
    assert s.years_to_capacity(100, 200, 0.10) == pytest.approx(math.log(2) / math.log(1.1))
    assert s.years_to_capacity(300, 200, 0.10) == 0.0
    assert s.years_to_capacity(100, 200, 0.0) == math.inf
    assert s.years_to_capacity(100, 200, -0.01) == math.inf
    assert s.years_to_capacity(None, 200, 0.1) is None


def test_verdict():
    assert s.verdict(0) == s.NEED_NOW
    assert s.verdict(5) == s.NEED_NOW
    assert s.verdict(15) == s.NEED_LATER
    assert s.verdict(15.1) == s.NOT_NEEDED
    assert s.verdict(math.inf) == s.NOT_NEEDED
    assert s.verdict(None) == s.INSUFFICIENT
    assert s.verdict(7, lead_time=8) == s.NEED_NOW


def test_unmet_demand():
    assert s.unmet_demand(100, 120, 0.10, lead_time=5) == pytest.approx(100 * 1.1 ** 5 - 120)
    assert s.unmet_demand(100, 200, 0.01) == 0.0
    assert s.unmet_demand(100, None, 0.01) is None


def test_urgency():
    assert s.urgency(0) == 1.0
    assert s.urgency(7.5) == pytest.approx(0.5)
    assert s.urgency(math.inf) == 0.0
    assert s.urgency(None) is None


def test_terminal_pressure_uses_available_proxies():
    value, parts = s.terminal_pressure(0.80, 20.0, None, None)
    assert parts == {"load_factor": pytest.approx(0.5), "delay_pct": pytest.approx(0.5)}
    assert value == pytest.approx(0.5)
    assert s.terminal_pressure(None, None, None, None) == (None, {})


def test_scale():
    assert s.scale(100_000) == 0.0
    assert s.scale(50_000_000) == pytest.approx(1.0)
    assert s.scale(None) is None


def test_opportunity_score():
    comps = {"urgency": 1.0, "terminal": 0.5, "scale": 0.0}
    assert s.opportunity_score(comps) == pytest.approx(100 * (50 * 1 + 30 * 0.5) / 100)
    assert s.opportunity_score(comps, {"urgency": 0, "terminal": 1, "scale": 0}) == pytest.approx(50)
    assert s.opportunity_score({**comps, "scale": None}) is None


def _airport(**values):
    return {"code": "AAA", "metrics": {k: {"value": v} for k, v in values.items()}}


def test_score_airport_end_to_end():
    a = _airport(taf_commercial_operations_base=300_000, runway_capacity=250_000, taf_commercial_operations_cagr=0.02,
                 load_factor_12m=0.80, delay_pct_12m=20.0, taxi_out_min_12m=17.5, enplanement_growth_since_2019=0.0,
                 enplanements_latest=10_000_000)
    r = s.score_airport(a)
    assert r.verdict == s.NEED_NOW and r.years_to_capacity == 0.0 and r.urgency == 1.0
    assert r.terminal_pressure == pytest.approx(0.5)
    assert r.opportunity_score is not None


def test_score_airport_missing_capacity_is_insufficient():
    r = s.score_airport(_airport(taf_commercial_operations_base=1000, runway_capacity=None,
                                 taf_commercial_operations_cagr=0.02, enplanements_latest=1_000_000))
    assert r.verdict == s.INSUFFICIENT and r.opportunity_score is None


def test_verdict_robustness_uses_heavy_mix_capacity():
    base = dict(taf_commercial_operations_base=260_000, runway_capacity=250_000, taf_commercial_operations_cagr=0.0,
                load_factor_12m=0.8, enplanements_latest=5_000_000)
    fragile = s.score_airport(_airport(**base, runway_capacity_heavy_mix=400_000))
    assert fragile.verdict == s.NEED_NOW and fragile.verdict_heavy_mix == s.NOT_NEEDED and fragile.verdict_robust is False
    solid = s.score_airport(_airport(**base, runway_capacity_heavy_mix=255_000))
    assert solid.verdict_robust is True
    assert s.score_airport(_airport(**base, runway_layout_exceeds_table=True)).capacity_understated
