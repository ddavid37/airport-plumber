import math
import zipfile

import pandas as pd
import pytest

from backend.pipeline import build, capacity, sources


def rw(ident: str, heading: float, lat: float, lon: float, length: float = 9_000) -> capacity.Runway:
    """A runway centred at (lat, lon) along a heading, about 9,000 ft long."""
    half = length / 2 / 364_000
    dlat = half * math.cos(math.radians(heading))
    dlon = half * math.sin(math.radians(heading)) / math.cos(math.radians(lat))
    return capacity.Runway(ident, length, heading, lat - dlat, lon - dlon, lat + dlat, lon + dlon)


# 1,000 ft north is about 0.00275 degrees of latitude.
FT = 1 / 364_000


def test_single_runway_is_config_1():
    layout = capacity.classify_layout([rw("09/27", 90, 40, -70)])
    assert layout.config == 1
    assert capacity.annual_service_volume(1).asv_per_year == 210_000


def test_single_plus_crossing_is_config_9():
    layout = capacity.classify_layout([rw("09/27", 90, 40, -70), rw("18/36", 180, 40, -70)])
    assert layout.config == 9


@pytest.mark.parametrize("sep_ft, config", [(1_000, 2), (3_000, 3), (5_000, 4)])
def test_parallel_separation_bands(sep_ft, config):
    a = rw("09L/27R", 90, 40, -70)
    b = rw("09R/27L", 90, 40 - sep_ft * FT, -70)
    assert capacity.centerline_separation_ft(a, b) == pytest.approx(sep_ft, rel=0.02)
    assert capacity.classify_layout([a, b]).config == config


def test_four_parallels_with_independent_pairs_is_config_8():
    lat = 33.94
    rws = [rw(f"R{i}", 83, lat - s * FT, -118.4) for i, s in enumerate([0, 800, 5_000, 5_800])]
    assert capacity.classify_layout(rws).config == 8


def test_short_runways_are_ignored():
    assert capacity.classify_layout([rw("01/19", 10, 40, -70, length=3_000)]) is None


def test_metric_keeps_missing_as_null_with_reason():
    m = build.metric(float("nan"), "fraction", "bts_t100", "2026", "high")
    assert m["value"] is None and m["reason"]
    with pytest.raises(ValueError):
        build.metric(None, "fraction", "bts_t100", "2026", "high")


def test_cagr():
    assert build.cagr(100, 200, 10) == pytest.approx(2 ** 0.1 - 1)
    assert build.cagr(0, 200, 10) is None


def test_last_12_months_wraps_year():
    months = sources.last_12_months(2026, 7)
    assert months[0] == (2025, 8) and months[-1] == (2026, 7) and len(months) == 12


def test_t100_metrics():
    df = pd.DataFrame({
        "ORIGIN": ["AAA", "AAA", "AAA"],
        "CLASS": ["F", "F", "G"],
        "PASSENGERS": [80, 90, 0],
        "SEATS": [100, 100, 0],
        "FREIGHT": [10, 30, 60],
        "DISTANCE": [500, 3_500, 4_000],
        "DEPARTURES_PERFORMED": [3, 1, 2],
    })
    out = build.t100_metrics(df).loc["AAA"]
    assert out["long_haul_departures_share"] == pytest.approx(3 / 6)
    assert out["long_haul_pax_departures_share"] == pytest.approx(1 / 4)
    assert out["load_factor"] == pytest.approx(170 / 200)
    assert out["long_haul_pax_share"] == pytest.approx(90 / 170)
    assert out["long_haul_freight_share"] == pytest.approx(90 / 100)


def test_ontime_metrics():
    df = pd.DataFrame({
        "ORIGIN": ["AAA"] * 4,
        "YEAR": [2026] * 4,
        "MONTH": [1, 1, 2, 2],
        "DEP_DEL15": [1.0, 0.0, 0.0, float("nan")],
        "CANCELLED": [0, 0, 0, 1],
        "TAXI_OUT": [20.0, 10.0, 15.0, float("nan")],
    })
    out = build.ontime_metrics(df).loc["AAA"]
    assert out["delay_pct"] == pytest.approx(100 / 3)
    assert out["cancel_pct"] == pytest.approx(25)
    assert out["taxi_out_min"] == pytest.approx(15)
    assert out["worst_month"] == "2026-01"
    assert out["seasonality_pp"] == pytest.approx(50)


def test_read_transtats_matches_camelcase_columns(tmp_path):
    """On-Time zips come with every column in CamelCase; keep only the fields asked for."""
    path = tmp_path / "otp.zip"
    csv = "Year,Month,Origin,OriginAirportID,DepDel15,Cancelled,TaxiOut\n2026,8,BOS,1,1.0,0,20\n2026,8,JFK,2,0.0,0,30\n"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("On_Time_2026_8.csv", csv)
        z.writestr("readme.html", "")
    df = build.read_transtats([path], ["BOS"], sources.ONTIME_FIELDS)
    assert sorted(df.columns) == sorted(sources.ONTIME_FIELDS)
    assert df["ORIGIN"].tolist() == ["BOS"] and df["TAXI_OUT"].iloc[0] == 20
