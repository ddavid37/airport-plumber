# Progress

Step-by-step build log for airport-plumber. Each step is updated as work lands: status, date, and what was done.

Status: ✅ done · 🔄 in progress · ⬜ not started

| # | Step | Status | Done on |
|---|------|--------|---------|
| 1 | Repo skeleton | ✅ | 2026-10-26 |
| 2 | Data sources: pick and document the public aviation datasets | ⬜ | |
| 3 | Data pipeline: download, clean and join into one airport table | ⬜ | |
| 4 | Scoring: deterministic investment score per airport | ⬜ | |
| 5 | Backend API: expose airports, scores and sources | ⬜ | |
| 6 | Chat agent: answers questions using the API as tools | ⬜ | |
| 7 | Frontend: interactive map and chat UI | ⬜ | |
| 8 | Tests and evaluation | ⬜ | |
| 9 | Deployment | ⬜ | |
| 10 | Final docs and submission | ⬜ | |

Steps 2–10 are a draft plan and may be renamed, split or reordered as we go.

## Step log

### 1. Repo skeleton ✅ (2026-10-26)
- Created the private GitHub repo `ddavid37/airport-plumber`.
- Added README.md, .gitignore (Python and Node, plus .env, logs/ and data/raw/) and .env.example (OPENAI_API_KEY, OPENAI_MODEL).
- Added empty backend/, frontend/, data/ and docs/ folders.
