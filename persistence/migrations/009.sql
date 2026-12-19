-- A signed observation never enters the execution queue.
CREATE TABLE site_events (
    execution text NOT NULL,
    attempt integer NOT NULL,
    target text NOT NULL,
    sequence integer NOT NULL CHECK (sequence>0),
    envelope jsonb NOT NULL,
    imported_by text NOT NULL,
    imported_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY(execution,attempt,target,sequence),
    FOREIGN KEY(execution,attempt) REFERENCES installation_attempts(execution,attempt)
);
