# Databases and pgvector

## What is stored where

| Where | What | Used by |
|-------|------|---------|
| Supabase (hosted PostgreSQL) | Airport snapshots, method passages with embeddings, usage counters | The live site |
| PostgreSQL in Docker (`docker compose`, port 5433) | The same schema | Local development |
| `data/airports.json` | The current snapshot as JSON | Fallback when no database is set; an audit trail in git |

Schema: [`backend/db/schema.sql`](../backend/db/schema.sql).

| Table | One row per | Holds |
|-------|-------------|-------|
| `snapshots` | Data pipeline run | When it ran and which sources it used; exactly one is current, so older runs stay as history |
| `airports` | Airport per snapshot | The 144 hubs: code, name, city, state, hub size, location |
| `metrics` | Number per airport per snapshot | Value, unit, source, as-of date, confidence: every number the tools return |
| `doc_chunks` | Passage of the method docs | Source, title, URL, text, its embedding (pgvector) and its full-text form (`tsv`) |
| `usage_counters` | Visitor or day | Rate-limit counts; visitors are an HMAC of the IP, never the IP |

The pipeline runs locally, writes a new snapshot in one transaction and marks it current. The app only reads.

## Embeddings and pgvector

Two separate parts:

- **The embedding model** turns text into numbers. Ours is Azure OpenAI `text-embedding-3-small`, asked for 768 numbers per text (local Ollama `nomic-embed-text`, also 768, when Azure is not configured). Texts with similar meaning get similar lists, so "how is runway capacity estimated?" lands near a passage about "operations a runway can handle", even with few shared words.
- **pgvector** is a PostgreSQL extension that stores and searches those lists. It adds a column type, `vector(768)`, and distance operators; we use cosine distance, `<=>`. It does not create embeddings.

```mermaid
flowchart LR
  D[DESIGN.md, DATA.md,<br/>IATA guidance] -->|split into 43 passages| E1[Azure OpenAI<br/>text-embedding-3-small]
  E1 -->|768 numbers each| T[(doc_chunks<br/>pgvector)]
  Q[Method question] --> E2[Azure OpenAI] -->|768 numbers| S{{"ORDER BY embedding <=> question<br/>LIMIT 4"}}
  T --> S --> R[4 closest passages<br/>with title and URL] --> A[Agent cites them]
```

How we use it ([`backend/rag.py`](../backend/rag.py)), through the `search_methodology` tool:

1. **Load, once:** `python -m backend.rag` embeds the passages and stores them in `doc_chunks`.
2. **Ask:** the question is embedded the same way, and one SQL query returns the nearest passages and the best keyword matches (Postgres full-text), merged into the top 4: hybrid search, see [RETRIEVAL.md](RETRIEVAL.md).
3. **Answer:** the agent explains the method and cites each passage's title and URL. Passages explain the method only; airport numbers still come only from the data tools.

**Why pgvector and not a separate vector database:** one database, one connection, plain SQL, nothing extra to run or pay for. With 43 passages every search compares all rows exactly; an index (HNSW) only pays off at tens of thousands of rows.

**Which model:** Azure when `AZURE_OPENAI_EMBED_DEPLOYMENT` is set (locally and on Vercel), otherwise local Ollama. Passages and questions must come from the same model, so after switching, reload with `python -m backend.rag`. Azure's model is asked for 768 numbers, so the column size did not change. Until 2026-12-16 the embeddings came from Ollama, which Vercel cannot reach, so method search ran only locally.

## See it yourself

- **The data:** Supabase → Table Editor → `metrics` or `doc_chunks`.

<p align="center">
  <img src="../screenshots/supabase-metrics.jpg" alt="Supabase table editor: the metrics table, one row per number with its unit and source" width="560"><br>
  <sub>The <code>metrics</code> table: one row per number per airport per snapshot, with its unit and source (4,464 rows in the current snapshot).</sub>
</p>

- **The search, in SQL** (Supabase → SQL Editor, no model needed): the passages closest in meaning to passage 1.

  ```sql
  SELECT id, title, section,
         round((1 - (embedding <=> (SELECT embedding FROM doc_chunks WHERE id = 1)))::numeric, 3) AS similarity
  FROM doc_chunks
  ORDER BY embedding <=> (SELECT embedding FROM doc_chunks WHERE id = 1)
  LIMIT 5;
  ```

- **A real question**, straight from Python (with the `.env` settings):

  ```bash
  .venv/bin/python -c "from backend import db, rag; c=db.connect(); [print(r['score'], r['found_by'], r['title'], '|', r['section']) for r in rag.search(c, 'how is runway capacity estimated?')]"
  ```

  Or in the app: ask "How is runway capacity estimated?" and open "How the agent works" to see the `search_methodology` call.

Back to the [README](../README.md).
