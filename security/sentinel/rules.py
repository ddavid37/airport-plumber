"""The KQL detections in rules/*.kql as Microsoft Sentinel scheduled analytics rules.

Each .kql file starts with "// key: value" lines (name, severity, frequency, period, tactics, entity,
description), then the query. deploy() creates or updates one rule per file through the Azure CLI,
so running it again changes the same rules instead of adding copies.

    python -m security.sentinel.rules --workspace-id /subscriptions/.../workspaces/<name>

API: https://learn.microsoft.com/rest/api/securityinsights/alert-rules/create-or-update
"""

from __future__ import annotations

import argparse
import json
import subprocess
import uuid
from pathlib import Path
from typing import Any

RULES_DIR = Path(__file__).parent / "rules"
API_VERSION = "2024-09-01"
REQUIRED = ("name", "severity", "frequency", "period", "tactics", "description")
SEVERITIES = {"Informational", "Low", "Medium", "High"}
_NAMESPACE = uuid.UUID("0f6e3c3a-6b1f-4c55-9a3e-0a1b2c3d4e5f")  # fixed, so each file keeps its rule id


def parse(text: str) -> tuple[dict[str, str], str]:
    """Split a rule file into its header (key: value) and its query."""
    meta: dict[str, str] = {}
    lines = text.splitlines()
    i = 0
    while i < len(lines) and lines[i].startswith("//"):
        key, _, value = lines[i][2:].partition(":")
        meta[key.strip()] = value.strip()
        i += 1
    query = "\n".join(lines[i:]).strip()
    missing = [k for k in REQUIRED if not meta.get(k)]
    if missing or not query:
        raise ValueError(f"rule is missing {missing or 'its query'}")
    if meta["severity"] not in SEVERITIES:
        raise ValueError(f"unknown severity {meta['severity']}")
    return meta, query


def rule_id(path: Path) -> str:
    return str(uuid.uuid5(_NAMESPACE, path.stem))


def body(meta: dict[str, str], query: str) -> dict[str, Any]:
    """The scheduled-rule resource: an alert per matching row, grouped into one incident per caller."""
    props: dict[str, Any] = {
        "displayName": meta["name"], "description": meta["description"], "severity": meta["severity"],
        "enabled": True, "query": query, "queryFrequency": meta["frequency"], "queryPeriod": meta["period"],
        "triggerOperator": "GreaterThan", "triggerThreshold": 0,
        "suppressionEnabled": False, "suppressionDuration": "PT1H",
        "tactics": [t.strip() for t in meta["tactics"].split(",") if t.strip()],
        "eventGroupingSettings": {"aggregationKind": "AlertPerResult"},
        "incidentConfiguration": {"createIncident": True, "groupingConfiguration": {
            "enabled": True, "reopenClosedIncident": False, "lookbackDuration": "PT5H",
            "matchingMethod": "AllEntities", "groupByEntities": [], "groupByAlertDetails": [], "groupByCustomDetails": []}},
    }
    if meta.get("entity"):  # the caller as an Account entity, so incidents and the graph show who it was
        props["entityMappings"] = [{"entityType": "Account",
                                    "fieldMappings": [{"identifier": "Name", "columnName": meta["entity"]}]}]
    return {"kind": "Scheduled", "properties": props}


def load() -> list[tuple[Path, dict[str, str], str]]:
    return [(p, *parse(p.read_text())) for p in sorted(RULES_DIR.glob("*.kql"))]


def deploy(workspace_id: str) -> None:
    for path, meta, query in load():
        url = (f"https://management.azure.com{workspace_id}/providers/Microsoft.SecurityInsights/alertRules/"
               f"{rule_id(path)}?api-version={API_VERSION}")
        subprocess.run(["az", "rest", "--method", "put", "--url", url, "--body", json.dumps(body(meta, query)),
                        "--output", "none"], check=True)
        print(f"rule ready: {meta['name']}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--workspace-id", required=True, help="Log Analytics workspace resource id")
    deploy(ap.parse_args().workspace_id)
