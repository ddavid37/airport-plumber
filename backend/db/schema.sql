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

-- Keyword search (hybrid RAG): English full-text of each passage, kept up to date by Postgres
-- itself (a generated column), with a GIN index. Additive: existing rows fill in on ALTER.
ALTER TABLE doc_chunks ADD COLUMN IF NOT EXISTS tsv tsvector
    GENERATED ALWAYS AS (to_tsvector('english', section || ' ' || text)) STORED;
CREATE INDEX IF NOT EXISTS doc_chunks_tsv ON doc_chunks USING gin (tsv);

-- Usage limits for the public chat (backend/limits.py): questions per visitor per hour, tokens per day.
-- bucket is "tokens" or "visitor:<HMAC of the IP>", never the IP itself.
CREATE TABLE IF NOT EXISTS usage_counters (
    bucket  text NOT NULL,
    window_ text NOT NULL,
    count   bigint NOT NULL DEFAULT 0,
    updated timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (bucket, window_)
);

-- Accounts (Supabase Auth, email sign-in). id is the Supabase auth user id; the role lives here,
-- never in the browser. Only the API reads and writes these tables (it verifies the sign-in first).
CREATE TABLE IF NOT EXISTS app_users (
    id         uuid PRIMARY KEY,
    email      text NOT NULL UNIQUE,
    name       text,
    role       text NOT NULL DEFAULT 'analyst' CHECK (role IN ('viewer', 'analyst', 'admin')),
    disabled   boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(),
    last_seen  timestamptz NOT NULL DEFAULT now()
);

-- Saved research: one row per chat, its messages in order.
CREATE TABLE IF NOT EXISTS conversations (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id    uuid NOT NULL REFERENCES app_users (id) ON DELETE CASCADE,
    title      text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS conversations_by_user ON conversations (user_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS messages (
    id              bigserial PRIMARY KEY,
    conversation_id uuid NOT NULL REFERENCES conversations (id) ON DELETE CASCADE,
    role            text NOT NULL CHECK (role IN ('user', 'assistant')),
    content         text NOT NULL,
    meta            jsonb NOT NULL DEFAULT '{}',   -- tools, model, flow facts of an answer
    created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS messages_by_conversation ON messages (conversation_id, id);

-- Row-level security on, with no policies: Supabase's public data API (anon and signed-in roles)
-- can read none of these rows. The API connects as the database owner and filters by user id itself.
ALTER TABLE app_users ENABLE ROW LEVEL SECURITY;
ALTER TABLE conversations ENABLE ROW LEVEL SECURITY;
ALTER TABLE messages ENABLE ROW LEVEL SECURITY;

-- Audit log: one row per question (answered, blocked, limited or failed) and per admin action.
-- Append-only: a trigger rejects any UPDATE, and any DELETE or TRUNCATE of rows younger than
-- AUDIT_RETENTION (90 days), so a record can't be changed or removed while it is in use.
CREATE TABLE IF NOT EXISTS audit_log (
    id         bigserial PRIMARY KEY,
    at         timestamptz NOT NULL DEFAULT now(),
    kind       text NOT NULL,           -- question | admin.update_user
    actor_id   uuid,                    -- the signed-in user, null for a visitor
    actor      text NOT NULL,           -- email, or visitor:<HMAC of the IP> (never the IP)
    role       text,
    status     text,                    -- answered | blocked | limited | error | ok
    detail     jsonb NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS audit_log_at ON audit_log (at DESC);

CREATE OR REPLACE FUNCTION audit_log_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'UPDATE' THEN
        RAISE EXCEPTION 'audit_log is append-only';
    ELSIF TG_OP = 'TRUNCATE' THEN
        RAISE EXCEPTION 'audit_log can not be truncated';
    ELSIF OLD.at > now() - interval '90 days' THEN
        RAISE EXCEPTION 'audit_log rows are kept for 90 days';
    END IF;
    RETURN OLD;
END $$;
DROP TRIGGER IF EXISTS audit_log_no_change ON audit_log;
CREATE TRIGGER audit_log_no_change BEFORE UPDATE OR DELETE ON audit_log FOR EACH ROW EXECUTE FUNCTION audit_log_append_only();
DROP TRIGGER IF EXISTS audit_log_no_truncate ON audit_log;
CREATE TRIGGER audit_log_no_truncate BEFORE TRUNCATE ON audit_log FOR EACH STATEMENT EXECUTE FUNCTION audit_log_append_only();
ALTER TABLE audit_log ENABLE ROW LEVEL SECURITY;
