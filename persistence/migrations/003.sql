CREATE TABLE registrations (
    name text PRIMARY KEY,
    uid text NOT NULL UNIQUE,
    source text NOT NULL CHECK (source IN ('Fixture','Kubernetes')),
    version text NOT NULL,
    checked_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE executions (
    id text PRIMARY KEY,
    request_key text NOT NULL UNIQUE,
    kind text NOT NULL CHECK (kind IN ('Review','Release')),
    target text NOT NULL,
    payload jsonb NOT NULL,
    phase text NOT NULL CHECK (phase IN ('Queued','Running','Cancelling','Cancelled','Failed','Succeeded')),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    logs text[] NOT NULL DEFAULT '{}'
);
CREATE INDEX executions_fifo ON executions (created_at, id) WHERE phase='Queued';
