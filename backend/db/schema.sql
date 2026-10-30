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
