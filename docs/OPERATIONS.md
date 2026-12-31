# Operations: production stack, CI and configuration

## Production stack

| Layer | Tool | What it does here |
|---|---|---|
| Hosting | Vercel | Frontend and Python API; a preview deploy per pull request |
| Data | Supabase (Postgres + pgvector) | Versioned airport snapshots, method-doc vectors, usage counters |
| Model | Azure OpenAI `gpt-4.1-mini` | Chosen by evals: 17 of 17 vs 13 of 17 for `gpt-4.1`, which skipped tools and invented numbers |
| Gateway | Azure API Management | All model calls; 60 calls/min limit; direct Azure and Groq as fallbacks |
| Safety | Azure Content Safety (Prompt Shields) | Blocks injection and jailbreak attempts before the agent runs |
| Limits | Postgres counters | 20 questions/hour per visitor (HMAC of IP, never stored), 2M tokens/day |
| Tracing | Langfuse | Every answer: model and tool calls, tokens, latency, cost |
| Agent interface | MCP (`/api/mcp`) | The 6 tools for any MCP client, read-only and rate-limited |
| CI | GitHub Actions | Tests and build on every PR; 18 evals when the agent changes |
| Security monitoring | Microsoft Sentinel | Security events (blocked injections, MCP bursts, refused admin requests, token use) and 4 KQL detections ([details](SECURITY_MONITORING.md)) |
| Monitoring | UptimeRobot + `/api/health`; Azure budget alert | Down alerts; spending alerts at 50% and 80% |

```mermaid
flowchart LR
  PR[Pull request] --> CI{GitHub Actions}
  CI --> TE[Unit tests]
  CI --> FB[Frontend build]
  CI --> EV[18 evals on Azure<br/>if agent, prompt or tools changed]
  TE & FB & EV --> PV[Vercel preview]
  PV --> MG[Merge] --> PD[Production]
  PD --> OB[Langfuse · UptimeRobot · budget alert]
```

### What it looks like

<p align="center">
  <img src="../screenshots/github-actions.jpg" alt="GitHub Actions: tests, frontend build and evals all green on a pull request" width="480"><br>
  <sub>Every pull request runs the tests, the frontend build and, when the agent changes, the evals.</sub>
</p>

<p align="center">
  <img src="../screenshots/vercel-deployments.jpg" alt="Vercel deployments: a preview for each pull request and production from main" width="480"><br>
  <sub>Vercel builds a preview for each push to a pull request; merging to <code>main</code> deploys production.</sub>
</p>

## Configuration for production

Each feature is off until its keys are set (see `.env.example`):

- **Usage limits:** `CHAT_QUESTIONS_PER_HOUR`, `CHAT_TOKENS_PER_DAY`. Over a limit, the chat says when to come back. They fail open if the counter store is down.
- **Health:** `GET /api/health` checks data, database and model configuration without calling a model; 503 when something is wrong.
- **Prompt Shields:** `AZURE_CONTENT_SAFETY_ENDPOINT`, `AZURE_CONTENT_SAFETY_KEY`. Fails open after 4 s; the agent's own guardrails still apply.
- **Gateway:** `APIM_ENDPOINT`, `APIM_KEY`, `LLM_PROVIDERS=apim,azure,groq`. Any OpenAI-compatible gateway (Portkey, LiteLLM) also works as `gateway`.
- **Method search (RAG):** `AZURE_OPENAI_EMBED_DEPLOYMENT` (e.g. `text-embedding-3-small`) with the Azure OpenAI endpoint and key; then reload the passages once with `python -m backend.rag`.
- **Tracing and errors:** `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL`; `SENTRY_DSN` (optional).
- **Sentinel:** `SENTINEL_INGEST_ENDPOINT`, `SENTINEL_DCR_ID`, `SENTINEL_TENANT_ID`, `SENTINEL_CLIENT_ID`, `SENTINEL_CLIENT_SECRET`, printed by `python -m security.sentinel.provision`. Fails open after 2 s.
- **Failures:** 30 s per model call, 60 s per answer, 75 s in the browser; the chat shows clear messages and a "Try again" button.

Back to the [README](../README.md).
