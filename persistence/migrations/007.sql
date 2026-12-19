-- Checkpoints belong to the original execution and survive explicit retries.
CREATE TABLE deployment_targets (
    execution text NOT NULL REFERENCES executions(id),
    name text NOT NULL,
    intent text NOT NULL,
    provider text NOT NULL CHECK (provider IN ('Local','AAP')),
    state text NOT NULL CHECK (state IN ('Queued','Running','Reconciling','Succeeded','Failed','Cancelled')),
    completed int NOT NULL DEFAULT 0 CHECK (completed BETWEEN 0 AND 6),
    remote bigint,
    started timestamptz,
    updated timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (execution,name),
    UNIQUE (intent)
);
-- The mock controller has its own durable receiver inbox. No credentials or URL.
CREATE TABLE mock_workflows (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    intent text NOT NULL UNIQUE,
    template integer NOT NULL CHECK (template IN (41,42)),
    variables jsonb NOT NULL,
    status text NOT NULL CHECK (status IN ('pending','running','successful','canceled','failed')),
    completed int NOT NULL DEFAULT 0 CHECK (completed BETWEEN 0 AND 6)
);
