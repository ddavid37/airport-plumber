import pytest

from backend import tools


def test_rank_new_england_filters_by_state():
    r = tools.call_tool("rank_airports", {"region": "New England"})
    assert {a["state"] for a in r["airports"]} <= set(tools.REGIONS["new england"])
    assert [a["rank"] for a in r["airports"]] == list(range(1, len(r["airports"]) + 1))
    assert r["map"]["highlight"] == [a["code"] for a in r["airports"]]


def test_unknown_or_bad_codes_return_errors():
    assert "not in the snapshot" in tools.call_tool("get_airport_profile", {"code": "ZZZ"})["error"]
    assert "3-letter" in tools.call_tool("get_airport_profile", {"code": "B0S1"})["error"]
    assert "Unknown tool" in tools.call_tool("drop_tables", {})["error"]


def test_compare_needs_two_to_six():
    assert "error" in tools.call_tool("compare_airports", {"codes": ["BOS"]})
    r = tools.call_tool("compare_airports", {"codes": ["LAX", "SNA"], "topic": "congestion"})
    assert "delay_pct_12m" in r["airports"][0]["metrics"]


def test_weights_change_score():
    a = tools.call_tool("explain_score", {"code": "BOS"})["result"]["opportunity_score"]
    b = tools.call_tool("explain_score", {"code": "BOS", "weights": {"urgency": 0, "terminal": 0, "scale": 1}})["result"]["opportunity_score"]
    assert a != b
    assert "error" in tools.call_tool("explain_score", {"code": "BOS", "weights": {"urgency": -1}})


def test_display_formats():
    assert tools.display(0.8131, "fraction") == "81.3%"
    assert tools.display(0.0224, "fraction/year") == "2.2%/yr"
    assert tools.display(21021153.0, "passengers/year") == "21,021,153"
    assert tools.display(None, "x") is None


def test_custom_weights_report_changes_vs_default():
    r = tools.call_tool("rank_airports", {"region": "New England", "weights": {"urgency": 50, "terminal": 0, "scale": 20}})
    rows = {a["code"]: a for a in r["airports"]}
    bos = rows["BOS"]["vs_default"]
    assert bos["score_change"] == round(rows["BOS"]["opportunity_score"] - bos["default_score"], 1)
    assert all(a["vs_default"]["rank_change"] == a["vs_default"]["default_rank"] - a["rank"] for a in r["airports"])
    assert "vs_default" not in tools.call_tool("rank_airports", {"region": "New England"})["airports"][0]


def test_rank_rows_are_short_and_limited():
    r = tools.call_tool("rank_airports", {"limit": 3})
    assert len(r["airports"]) == 3 and r["shown"].startswith("3 of ")
    assert "terminal_pressure_parts_0_to_1" not in r["airports"][0]


def test_find_airport_by_city_and_code():
    r = tools.call_tool("find_airport", {"query": "Santa Ana"})
    assert [m["code"] for m in r["matches"]] == ["SNA"]
    assert tools.call_tool("find_airport", {"query": "sfo"})["matches"][0]["code"] == "SFO"
    assert tools.call_tool("find_airport", {"query": "Atlantis"})["matches"] == []


def test_find_airport_prefers_exact_matches_and_aliases():
    assert [m["code"] for m in tools.call_tool("find_airport", {"query": "LA"})["matches"]] == ["LAX"]
    assert [m["code"] for m in tools.call_tool("find_airport", {"query": "Hartford"})["matches"]] == ["BDL"]


def test_find_airport_handles_state_suffix_and_suburb_airports():
    def codes(q):
        return [m["code"] for m in tools.call_tool("find_airport", {"query": q})["matches"]]
    assert codes("Charlotte, North Carolina") == ["CLT"]
    assert codes("Providence") == ["PVD"]
    assert codes("Boston Logan") == ["BOS"]
    assert codes("Knoxville") == ["TYS"]
    assert codes("Dallas Fort Worth") == ["DFW"]
    assert codes("Atlantis, Nowhere") == []


def test_weighted_points_sum_to_score():
    r = tools.call_tool("explain_score", {"code": "LGA"})["result"]
    assert abs(sum(r["weighted_points"].values()) - r["opportunity_score"]) <= 0.2


def test_compare_is_compact():
    m = tools.call_tool("compare_airports", {"codes": ["LGA", "DCA"], "topic": "all"})["airports"][0]["metrics"]
    assert set(next(iter(m.values()))) <= {"display", "source", "as_of", "reason"}


def test_metro_area_and_group_totals():
    assert tools.call_tool("find_airport", {"query": "New York City"})["metro_area"] == "New York"
    r = tools.call_tool("find_airport", {"query": "NYC"})
    assert r["metro_area"] == "New York" and [m["code"] for m in r["matches"]] == ["JFK", "LGA", "EWR"]
    c = tools.call_tool("compare_airports", {"codes": ["JFK", "LGA", "EWR"], "topic": "traffic_mix"})
    total = c["group_totals"]["long_haul_departures_12m"]
    raw = sum(tools.airports()[x]["metrics"]["long_haul_departures_12m"]["value"] for x in ["JFK", "LGA", "EWR"])
    assert total["display"] == tools.display(raw, "flights")


def test_verdict_check_is_plain_language():
    clt = tools.call_tool("explain_score", {"code": "CLT"})["result"]
    assert clt["verdict_robust"] is False and clt["verdict_check"].startswith("Depends on the capacity estimate")


def test_runway_utilization_has_a_quotable_display():
    sfo = tools.call_tool("explain_score", {"code": "SFO"})["result"]
    u = sfo["runway_utilization"]
    assert sfo["runway_utilization_display"] == f"{u * 100:.0f}% of runway capacity"
    row = tools.rank_airports(limit=1)["airports"][0]
    assert row["runway_utilization_display"].endswith("% of runway capacity")


def test_rank_by_boardings_keeps_default_scores():
    out = tools.rank_airports(sort_by="boardings", limit=5)["airports"]
    values = [tools.airports()[r["code"]]["metrics"]["enplanements_latest"]["value"] for r in out]
    assert values == sorted((a["metrics"]["enplanements_latest"]["value"] or 0 for a in tools.airports().values()), reverse=True)[:5]
    assert [r["rank"] for r in out] == [1, 2, 3, 4, 5]
    scores = {r["code"]: r["opportunity_score"] for r in tools.rank_airports(limit=200)["airports"]}
    assert all(r["opportunity_score"] == scores[r["code"]] and r["boardings"]["as_of"] for r in out)
    with pytest.raises(tools.ToolError):
        tools.rank_airports(sort_by="size")
