from backend import guardrails as g


def test_numbers_parse_commas_decimals_suffixes():
    vals = [v for _, v, _ in g.numbers("21,021,153 boardings, 81.3% and 21.0M")]
    assert vals == [21021153, 81.3, 21_000_000]


def test_rounded_tool_numbers_pass():
    evidence = ['{"display": "81.3%", "ops": "371,876", "boardings": "21,021,153"}']
    assert g.unverified_numbers("Load factor 81.3%, 371,876 ops, about 21.0M boardings", evidence) == []


def test_computed_numbers_are_flagged():
    evidence = ['{"score": 86.6, "other": 24.6}']
    assert g.unverified_numbers("BOS 86.6 vs PVD 24.6, a gap of 62.0 points", evidence) == ["62.0"]


def test_small_ints_and_years_are_ignored():
    assert g.unverified_numbers("1. In 2019, 5 years lead time", []) == []


def test_space_grouped_thousands():
    assert [v for _, v, _ in g.numbers("194 552 ops and 21 021 seats")] == [194552, 21021]
    assert g.unverified_numbers("Unmet demand 194 552 ops", ['{"unmet": 194552}']) == []


def test_checked_numbers_skips_small_counts_and_years():
    from backend.guardrails import checked_numbers
    assert checked_numbers("Top 5 airports in 2025: DFW 92.0, 41.3M boardings") == 2
