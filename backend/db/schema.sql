-- Versioned snapshots: each pipeline run adds one; exactly one is current.
-- Safe to re-run.

CREATE TABLE IF NOT EXISTS snapshots (
    id           serial PRIMARY KEY,
    generated_at timestamptz NOT NULL,
    scope        jsonb NOT NULL,
    sources      jsonb NOT NULL,
    is_current   boolean NOT NULL DEFAULT false
);
CREATE UNIQUE INDEX IF NOT EXISTS one_current_snapshot ON snapshots (is_current) WHERE is_current;

CREATE TABLE IF NOT EXISTS airports (
    snapshot_id integer NOT NULL REFERENCES snapshots (id) ON DELETE CASCADE,
    code        text NOT NULL,
    name        text NOT NULL,
    city        text,
    state       text,
    hub         text,
    lat         double precision,
    lon         double precision,
    country     text,
    iata        text,
    PRIMARY KEY (snapshot_id, code)
);

CREATE TABLE IF NOT EXISTS metrics (
    snapshot_id integer NOT NULL,
    code        text NOT NULL,
    key         text NOT NULL,
    value_num   double precision,
    value_text  text,
    -- int, float, bool or str, so values come back with their JSON type; null when the value is null
    value_type  text CHECK (value_type IN ('int', 'float', 'bool', 'str')),
    unit        text NOT NULL,
    source      text NOT NULL,
    as_of       text NOT NULL,
    confidence  text NOT NULL,
    reason      text,
    note        text,
    PRIMARY KEY (snapshot_id, code, key),
    FOREIGN KEY (snapshot_id, code) REFERENCES airports (snapshot_id, code) ON DELETE CASCADE
);

-- RAG (v2 Step 4): method documents split into passages, with embeddings
-- (nomic-embed-text, 768 dimensions). Reloaded as a whole by python -m backend.rag.
CREATE EXTENSION IF NOT EXISTS vector SCHEMA public;

CREATE TABLE IF NOT EXISTS doc_chunks (
    id        serial PRIMARY KEY,
    source    text NOT NULL,
    title     text NOT NULL,
    url       text NOT NULL,
    section   text NOT NULL,
    text      text NOT NULL,
    embedding public.vector(768) NOT NULL
);

-- Usage limits for the public chat (backend/limits.py): questions per visitor per hour, tokens per day.
-- bucket is "tokens" or "visitor:<HMAC of the IP>", never the IP itself.
CREATE TABLE IF NOT EXISTS usage_counters (
    bucket  text NOT NULL,
    window_ text NOT NULL,
    count   bigint NOT NULL DEFAULT 0,
    updated timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (bucket, window_)
);
