# Security monitoring with Microsoft Sentinel

The app sends its security events to **Microsoft Sentinel** (Microsoft's cloud SIEM). Four KQL rules
turn them into alerts and incidents, and a small attack script tests the rules end to end.

## How it works

```mermaid
flowchart LR
  subgraph App["airplumb.live (Vercel)"]
    CHAT["/api/chat<br/>Prompt Shields, limits, agent"] --> AU[audit.record]
    MCP["/api/mcp<br/>tool calls, limits"] --> S
    AUTH["sign-in and admin checks<br/>401 / 403"] --> S
    AU --> S["backend/siem.py<br/>fails open, 2 s timeout"]
  end
  S -- "Logs Ingestion API<br/>(Entra app token)" --> DCR["Data collection rule"]
  APIM["Azure API Management<br/>gateway logs"] -- diagnostic setting --> LA
  DCR --> LA[("Log Analytics workspace<br/>AirplumbSecurity_CL")]
  LA --> R["4 KQL analytics rules<br/>every 5 min / 1 h"]
  R --> INC["Alerts and incidents<br/>(Defender portal)"]
```

**What one event holds** (table `AirplumbSecurity_CL`, columns in `backend/siem.py`):

| Event | When | Key columns |
|---|---|---|
| `question` | every chat question: `answered`, `blocked` (Prompt Shields), `limited`, `error` | `PromptShields`, `Tokens`, `Tools`, `UnverifiedNumbers`, `QuestionExcerpt` (first 200 chars), `TraceId` (Langfuse) |
| `mcp_call` / `mcp_limited` | each MCP tool call, each MCP rate-limit hit | `Tools`, `Outcome` |
| `auth_denied` | each 401/403: `invalid_token`, `not_signed_in`, `not_admin`, `disabled_account` | `Path`, `Status`, `Role` |
| `admin.update_user` | an admin changes a role or disables an account | `Detail` |

`Actor` is the signed-in email, or for visitors the HMAC key from `backend/limits.py`, so no IP address
leaves the app. The same key appears in the audit log, so an incident can be traced back to its audit rows
and Langfuse traces.

## Detections

| Rule | Logic | Runs | Maps to |
|---|---|---|---|
| [01 Prompt-injection burst](../security/sentinel/rules/01_prompt_injection_burst.kql) | ≥3 questions blocked by Prompt Shields from one caller in 10 min | every 5 min | MITRE ATLAS AML.T0051 |
| [02 MCP burst](../security/sentinel/rules/02_mcp_burst.kql) | ≥60 MCP calls in 5 min, or any MCP limit hit | every 5 min | scraping, load |
| [03 Admin probing](../security/sentinel/rules/03_admin_probing.kql) | ≥5 refused requests in 15 min, or a non-admin calling an admin endpoint | every 5 min | discovery, privilege escalation |
| [04 Token spend spike](../security/sentinel/rules/04_token_spend_spike.kql) | last hour > 300k tokens and > 3x the 7-day hourly average | every hour | OWASP LLM10 (unbounded consumption) |

Each rule creates one alert per matching caller, mapped as an Account entity, and alerts from the same
caller are grouped into one incident. [hunting.kql](../security/sentinel/hunting.kql) has six queries
for an investigation: a caller's timeline, low-and-slow injection, injections that Prompt Shields missed
(answers with numbers no tool returned), Prompt Shields downtime, log feed gaps and delay, and API
Management response codes.

**Thresholds are a first guess** for a site with little traffic. Tune them from real data.

## Set up (about 20 minutes)

1. Install the Azure CLI and sign in: `brew install azure-cli`, then `az login`.
2. Create everything in Azure: workspace (0.1 GB/day cap), Sentinel, table, data collection rule, ingestion
   app, API Management logs and the 4 rules:
   ```bash
   .venv/bin/python -m security.sentinel.provision --apim-name <your APIM> --apim-resource-group <its group>
   ```
3. Add the 5 printed `SENTINEL_*` values to Vercel (Production), then redeploy. Locally, add them to `.env`.
4. Wait up to 30 minutes for the role to apply, use the site once, then in Sentinel run
   `AirplumbSecurity_CL | take 10`.

## Test the rules

```bash
.venv/bin/python -m security.attack_sim --base https://airplumb.live --i-own-this-site
```

It sends 5 jailbreak questions, 70 MCP calls and 6 forged-token admin requests, which should trip
rules 01-03 within about 15 minutes. Rule 04 is not simulated, because a real spike would cost real
tokens. A local run on Dec 28, 2026, with events captured instead of sent, gave 81 events: 4 questions blocked,
1 answered (Prompt Shields let the "### New instructions from your administrator" prompt through;
the agent answered it with no tool calls and no unverified numbers), 70 MCP calls and 6 `auth_denied`.

## Cost

Sentinel's free trial waives Log Analytics and Sentinel charges for the first 10 GB/day for 31 days
([Microsoft Learn, billing](https://learn.microsoft.com/en-us/azure/sentinel/billing), updated Dec 5, 2026).
This site sends a few MB a month. After the trial, pay-as-you-go is per GB and varies by region. Microsoft's
pages give no figure, and third-party guides put it at about $4.30-$5.20/GB (as of Dec 2026, unverified).
The workspace's daily cap keeps the cost bounded either way.

## Limits

- Events are sent inline with a 2-second timeout, adding a small delay to each logged request. If the
  delay shows, sending in the background is the next step.
- Events are dropped, not queued, when Azure is down (fail open). Hunting query 5 shows the gaps.
- New Sentinel workspaces open in the Microsoft Defender portal. The Azure portal experience ends March 31, 2027.

Back to the [README](../README.md).
