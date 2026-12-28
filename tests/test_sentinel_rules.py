"""The Sentinel side: every rule file parses into a valid scheduled rule, and the table matches the app's rows."""

import pytest

from backend import audit, siem
from security.sentinel import provision, rules


def test_every_rule_parses_into_a_scheduled_rule():
    loaded = rules.load()
    assert len(loaded) == 4
    for path, meta, query in loaded:
        body = rules.body(meta, query)
        props = body["properties"]
        assert body["kind"] == "Scheduled" and "AirplumbSecurity_CL" in props["query"] and props["severity"] in rules.SEVERITIES
        assert props["queryFrequency"].startswith("PT") and props["tactics"]
        assert props["incidentConfiguration"]["createIncident"]


def test_rule_ids_are_stable_so_redeploying_updates_the_same_rule():
    path = rules.load()[0][0]
    assert rules.rule_id(path) == rules.rule_id(path)
    assert len({rules.rule_id(p) for p, _, _ in rules.load()}) == 4


def test_caller_rules_map_the_actor_as_an_account_entity():
    for path, meta, query in rules.load():
        props = rules.body(meta, query)["properties"]
        if meta.get("entity"):
            assert props["entityMappings"][0]["fieldMappings"][0]["columnName"] == "Actor"
            assert "by Actor" in query
        else:
            assert "entityMappings" not in props


def test_bad_rule_header_is_refused():
    with pytest.raises(ValueError):
        rules.parse("// name: x\nAirplumbSecurity_CL")
    with pytest.raises(ValueError):
        rules.parse("// name: x\n// severity: Huge\n// frequency: PT5M\n// period: PT5M\n// tactics: Impact\n"
                    "// description: d\nAirplumbSecurity_CL")


def test_rows_only_use_columns_the_table_has():
    detail = audit.question_detail("q", {"tool_calls": [{"name": "rank_airports", "args": {}}], "trace_id": "t",
                                         "flow": {"ms": 5, "prompt_shields": "passed"}}, [], None)
    rows = [siem.from_audit("question", "a", "answered", detail, "analyst"),
            siem.from_audit("admin.update_user", "a", "ok", {"role": "viewer"}, "admin"),
            siem.event("auth_denied", "not_admin", "a", "auth", Role="viewer", Path="/api/admin/users", Status=403)]
    for row in rows:
        assert set(row) <= set(siem.COLUMNS)


def test_data_collection_rule_declares_every_column():
    body = provision.dcr_body("eastus", "/subscriptions/s/resourceGroups/g/providers/Microsoft.OperationalInsights/workspaces/w")
    declared = body["properties"]["streamDeclarations"][siem.DEFAULT_STREAM]["columns"]
    assert [c["name"] for c in declared] == list(siem.COLUMNS) and body["kind"] == "Direct"
    assert provision.table_columns()[0] == "TimeGenerated=datetime"
