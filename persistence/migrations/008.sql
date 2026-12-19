-- A confirmation authorizes one simulation attempt, never a live launch.
CREATE TABLE deployment_confirmations (
    frozen text NOT NULL REFERENCES frozen_plans(digest),
    attempt integer NOT NULL CHECK (attempt > 0),
    actor text NOT NULL,
    preview text NOT NULL,
    confirmed timestamptz NOT NULL DEFAULT clock_timestamp(),
    consumed timestamptz,
    PRIMARY KEY(frozen,attempt)
);
ALTER TABLE executions ADD COLUMN claim text;
ALTER TABLE deployment_targets ADD COLUMN worker text;
