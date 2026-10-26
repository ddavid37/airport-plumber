from backend.pipeline import checks


def _metric(value, **kw):
    return {"value": value, "unit": "", "source": "s", "as_of": "a", "confidence": "high", **kw}


def _airport(code="AAA", **over):
    a = {"code": code, "name": "A", "state": "MA", "hub": "L", "lat": 42.0, "lon": -71.0, "country": "US",
         "metrics": {"load_factor_12m": _metric(0.8)}}
    a.update(over)
    return a


def test_clean_snapshot_passes():
    assert checks.run_checks({"scope": ["AAA"], "airports": [_airport()]}) == []


def test_missing_airport_and_foreign_match_fail():
    errors = checks.run_checks({"scope": ["AAA", "BBB"], "airports": [_airport(country="CO")]})
    assert any("missing: BBB" in e for e in errors) and any("outside the US" in e for e in errors)


def test_range_and_null_without_reason_fail():
    a = _airport(metrics={"load_factor_12m": _metric(1.5), "delay_pct_12m": {**_metric(None)}})
    errors = checks.run_checks({"scope": ["AAA"], "airports": [a]})
    assert any("load_factor_12m" in e and "outside" in e for e in errors)
    assert any("null without a reason" in e for e in errors)
