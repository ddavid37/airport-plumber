"""Create the Sentinel side in Azure with the Azure CLI (az), then print the app settings for Vercel.

    az login
    python -m security.sentinel.provision --apim-name <your APIM> --apim-resource-group <its group>

Steps (running it again updates the same resources and issues a new app secret):
  1. Resource group and Log Analytics workspace, with a daily ingestion cap (default 0.1 GB).
  2. Microsoft Sentinel on that workspace (this starts the 31-day free trial); registers its resource providers first.
  3. Custom table AirplumbSecurity_CL, columns from backend/siem.py.
  4. Data collection rule (kind Direct, so it has its own ingestion endpoint) that writes to the table.
  5. An app (service principal) allowed only to send to that rule: role Monitoring Metrics Publisher.
  6. Optional: Azure API Management gateway logs to the same workspace.
  7. The analytics rules in rules/*.kql.

Docs: https://learn.microsoft.com/azure/azure-monitor/logs/tutorial-logs-ingestion-api
"""

from __future__ import annotations

import argparse
import json
import subprocess
from typing import Any

from backend.siem import COLUMNS, DEFAULT_STREAM
from security.sentinel import rules

TABLE = DEFAULT_STREAM.removeprefix("Custom-")
ARM = "https://management.azure.com"


def az(*args: str, parse: bool = True) -> Any:
    run = subprocess.run(["az", *args, "--output", "json"], capture_output=True, text=True)
    if run.returncode:  # show Azure's own reason, not only the exit code
        errors = [l for l in run.stderr.splitlines() if l.startswith(("ERROR", "Message", "Code"))]
        print("\n".join(errors or run.stderr.splitlines()[-5:]))
        raise subprocess.CalledProcessError(run.returncode, run.args, run.stdout, run.stderr)
    out = run.stdout
    return json.loads(out) if parse and out.strip() else None


def dcr_body(location: str, workspace_id: str) -> dict[str, Any]:
    columns = [{"name": n, "type": t} for n, t in COLUMNS.items()]
    return {"location": location, "kind": "Direct", "properties": {
        "streamDeclarations": {DEFAULT_STREAM: {"columns": columns}},
        "destinations": {"logAnalytics": [{"workspaceResourceId": workspace_id, "name": "workspace"}]},
        "dataFlows": [{"streams": [DEFAULT_STREAM], "destinations": ["workspace"], "transformKql": "source",
                       "outputStream": DEFAULT_STREAM}]}}


def table_columns() -> list[str]:
    return [f"{n}={t}" for n, t in COLUMNS.items()]


def main(a: argparse.Namespace) -> None:
    sub = az("account", "show")["id"]
    print("1/7 workspace")
    if not az("group", "exists", "-n", a.resource_group):  # an existing group keeps its own location
        az("group", "create", "-n", a.resource_group, "-l", a.location)
    ws = az("monitor", "log-analytics", "workspace", "create", "-g", a.resource_group, "-n", a.workspace,
            "-l", a.location, "--retention-time", "90", "--quota", str(a.daily_cap_gb))
    ws_id = ws["id"]
    print("2/7 Microsoft Sentinel")
    for provider in ("Microsoft.SecurityInsights", "Microsoft.OperationsManagement"):  # new subscriptions lack them
        az("provider", "register", "-n", provider, "--wait", parse=False)
    onboarding = f"{ARM}{ws_id}/providers/Microsoft.SecurityInsights/onboardingStates/default?api-version={rules.API_VERSION}"
    try:
        az("rest", "--method", "get", "--url", onboarding, parse=False)
        print("  already on")
    except subprocess.CalledProcessError:
        try:
            az("rest", "--method", "put", "--url", onboarding, "--body", json.dumps({"properties": {}}), parse=False)
        except subprocess.CalledProcessError:
            raise SystemExit(f"Turn on Sentinel for workspace '{a.workspace}' in the portal "
                             "(portal.azure.com > Microsoft Sentinel > Create > pick it > Add), then run this again.")
    print(f"3/7 table {TABLE}")
    table = ["-g", a.resource_group, "--workspace-name", a.workspace, "-n", TABLE, "--columns", *table_columns()]
    try:
        az("monitor", "log-analytics", "workspace", "table", "create", *table, parse=False)
    except subprocess.CalledProcessError:  # already there: bring its columns up to date
        az("monitor", "log-analytics", "workspace", "table", "update", *table, parse=False)
    print("4/7 data collection rule")
    dcr_id = f"/subscriptions/{sub}/resourceGroups/{a.resource_group}/providers/Microsoft.Insights/dataCollectionRules/{a.dcr}"
    az("rest", "--method", "put", "--url", f"{ARM}{dcr_id}?api-version=2023-03-11",
       "--body", json.dumps(dcr_body(a.location, ws_id)), parse=False)
    dcr = az("rest", "--method", "get", "--url", f"{ARM}{dcr_id}?api-version=2023-03-11")
    print("5/7 ingestion app")
    app = az("ad", "sp", "create-for-rbac", "-n", a.app_name, "--role", "Monitoring Metrics Publisher", "--scopes", dcr_id)
    if a.apim_name:
        print("6/7 API Management gateway logs")
        apim_id = az("apim", "show", "-n", a.apim_name, "-g", a.apim_resource_group or a.resource_group)["id"]
        az("monitor", "diagnostic-settings", "create", "-n", "to-sentinel", "--resource", apim_id, "--workspace", ws_id,
           "--export-to-resource-specific", "true", "--logs", json.dumps([{"category": "GatewayLogs", "enabled": True}]),
           parse=False)
    else:
        print("6/7 skipped: no --apim-name")
    print("7/7 analytics rules")
    rules.deploy(ws_id)
    print("\nAdd these in Vercel (Project > Settings > Environment Variables, Production), then redeploy.")
    print("The role can take up to 30 minutes to apply; events sent before that are refused and dropped.")
    print("Keep the secret out of chats and git.\n")
    print(f"SENTINEL_INGEST_ENDPOINT={dcr['properties']['endpoints']['logsIngestion']}")
    print(f"SENTINEL_DCR_ID={dcr['properties']['immutableId']}")
    print(f"SENTINEL_TENANT_ID={app['tenant']}")
    print(f"SENTINEL_CLIENT_ID={app['appId']}")
    print(f"SENTINEL_CLIENT_SECRET={app['password']}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--resource-group", default="airplumb-security")
    ap.add_argument("--location", default="eastus2",
                    help="a region your subscription allows (Azure for Students limits them)")
    ap.add_argument("--workspace", default="airplumb-sentinel")
    ap.add_argument("--dcr", default="airplumb-security-dcr")
    ap.add_argument("--app-name", default="airplumb-sentinel-ingest")
    ap.add_argument("--daily-cap-gb", type=float, default=0.1)
    ap.add_argument("--apim-name", help="Azure API Management instance whose gateway logs to collect (optional)")
    ap.add_argument("--apim-resource-group", help="its resource group, if not --resource-group")
    main(ap.parse_args())
