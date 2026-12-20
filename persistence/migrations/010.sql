-- Site reservations outlive the simulation that produced the signed handoff.
CREATE TABLE site_runs (
    id text PRIMARY KEY,
    execution text NOT NULL,
    attempt integer NOT NULL,
    target text NOT NULL,
    grant_digest text NOT NULL UNIQUE,
    actor text NOT NULL,
    state text NOT NULL CHECK(state IN ('Queued','Running','Passed','Failed','Unknown','Stopped')),
    reservation jsonb NOT NULL,
    completed integer NOT NULL DEFAULT 0 CHECK(completed BETWEEN 0 AND 6),
    claim text,
    logs jsonb NOT NULL DEFAULT '[]',
    created timestamptz NOT NULL DEFAULT clock_timestamp(),
    updated timestamptz NOT NULL DEFAULT clock_timestamp(),
    released timestamptz,
    FOREIGN KEY(execution,attempt) REFERENCES installation_attempts(execution,attempt)
);
CREATE TABLE site_usage (
    subject text NOT NULL,
    sequence int NOT NULL CHECK(sequence > 0),
    packet jsonb NOT NULL,
    reservation jsonb NOT NULL,
    imported_by text NOT NULL,
    recorded timestamptz NOT NULL DEFAULT clock_timestamp(),
    released timestamptz,
    PRIMARY KEY(subject,sequence)
);
CREATE UNIQUE INDEX current_site_usage ON site_usage(subject) WHERE released IS NULL;
