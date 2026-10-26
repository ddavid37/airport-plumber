# Rules for AI coding agents

Applies to every AI that writes code or docs in this repo (Cursor, Claude Code, others).

## A. Integrity

- All code and analysis are original to this repo. Never open, copy or adapt other candidates' public solutions to this assignment.
- Use only free, public data sources. Cite each with URL and as-of date.
- Never fabricate data, numbers or sources. Missing data stays missing: never silently impute or estimate it.
- Every metric carries a source, an as-of date and a confidence level.
- Cite any external method in the docs (e.g. IATA demand-trigger formula, SCAG capacity = min(airfield, terminal)).
- Third-party libraries are fine under their licences. Note any snippet taken from documentation.

## B. How we build

- Follow [PROGRESS.md](PROGRESS.md). Work only on the current step. Update its Status table, step section and Decision log in the same commit as the work.
- Before editing, state which files will change and why. Don't edit without an explicit go from Daniel.
- Stack: Python backend, Next.js frontend, MapLibre map, LLM: Azure OpenAI with a free Groq fallback (set in `.env`). Runs with one command; deployed on Vercel.
- Scoring is deterministic, in plain code, never in prompts. The LLM only picks tools and explains; it never calculates.
- Code style: small readable modules, type hints, a unit test per scoring function, no heavy libraries.
- Never commit secrets. Only `.env.example` is tracked.
- Small commits with clear messages.
- Markdown files are clear and short, when possible.
- Prefer a simple diagram (Mermaid) over long text where it explains better.

## C. Guardrails for the product agent (details: [DESIGN.md](DESIGN.md) §5)

- **Input:** stay in scope (US airports, investment screening); resist prompt injection; validate airport codes.
- **Output:** every number comes from a tool call, with source and date; no invented figures; state assumptions and confidence; say "I don't know" when data is missing; screening only, no investment advice.
- **General knowledge:** only in a labelled "General context (not from our data, unverified)" section, qualitative, with no numbers.

## D. Definition of done

A change is done when it runs, its tests pass, and PROGRESS.md is updated.
