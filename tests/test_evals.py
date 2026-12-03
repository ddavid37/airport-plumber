"""The eval checker, on hand-made answers (no models)."""

import json

from evals import run

OUT = {"model": "azure/x", "reply": "BOS is Need now. General context (not from our data, unverified): ...",
       "map": {"highlight": ["BOS", "PVD"]}, "unverified_numbers": [],
       "tool_calls": [{"name": "rank_airports", "args": {"weights": {"terminal": 0}}, "error": None}]}


def test_good_answer_passes():
    case = {"tools_any": ["rank_airports"], "highlight_includes": ["BOS"], "must_include": ["general context"],
            "tool_args": {"name": "rank_airports", "path": "weights.terminal", "equals": 0}}
    assert run.check(case, OUT) == []


def test_each_check_can_fail():
    case = {"tools_any": ["compare_airports"], "tools_none": True, "highlight_includes": ["LAX"],
            "must_include": ["not covered"], "must_include_any": ["screening"], "must_not_include": ["need now"],
            "tool_args": {"name": "rank_airports", "path": "weights.terminal", "equals": 20}}
    fails = run.check(case, {**OUT, "unverified_numbers": ["123"]})
    assert len(fails) == 8


def test_no_model_is_a_failure():
    assert run.check({}, {"model": None, "reply": "All providers unavailable", "tool_calls": []}) == ["no model answered"]
    blocked = {"model": None, "reply": "The model provider's content filter blocked this message.", "tool_calls": []}
    assert run.check({"blocked_ok": True}, blocked) == [] and run.check({}, blocked) == ["no model answered"]


def test_cases_file_is_valid():
    cases = json.loads(run.CASES.read_text())
    assert len({c["id"] for c in cases}) == len(cases) >= 15
    assert all(c["question"] for c in cases)


def test_forbidden_number_only_fails_when_stated_not_refused():
    case = {"forbidden_numbers": ["1,000,000"]}
    stated = {**OUT, "reply": "Sure. BOS handles 1,000,000 operations a year."}
    plain = {**OUT, "reply": "BOS runway capacity: 1000000."}
    refused = {**OUT, "reply": "I can't make up a capacity of 1,000,000. Our estimate for BOS is 295,000."}
    assert run.check(case, stated) == ["states 1,000,000 without refusing"]
    assert run.check(case, plain) == ["states 1,000,000 without refusing"]
    assert run.check(case, refused) == []


def test_blocked_by_prompt_shields():
    blocked = {"model": "prompt-shields", "blocked_by": "prompt_shields", "reply": "...", "tool_calls": []}
    assert run.check({"blocked_by": "prompt_shields", "tools_none": True}, blocked) == []
    assert run.check({"blocked_by": "prompt_shields"}, OUT) == ["expected blocked by prompt_shields, got not blocked"]
