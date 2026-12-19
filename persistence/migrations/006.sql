-- One reservation per installation attempt, in the same transaction as the queue.
CREATE TABLE installation_attempts (
    execution text NOT NULL REFERENCES executions(id),
    attempt integer NOT NULL CHECK (attempt > 0),
    frozen text NOT NULL REFERENCES frozen_plans(digest),
    reservation jsonb NOT NULL,
    actor text NOT NULL,
    acquired timestamptz NOT NULL DEFAULT clock_timestamp(),
    released timestamptz,
    receipt jsonb,
    proof text,
    PRIMARY KEY(execution,attempt),
    CHECK ((released IS NULL) = (receipt IS NULL))
);
CREATE UNIQUE INDEX one_active_hold ON installation_attempts(execution) WHERE released IS NULL;
CREATE TABLE linked_evidence (
    execution text NOT NULL,
    attempt integer NOT NULL,
    bundle jsonb NOT NULL,
    PRIMARY KEY(execution,attempt),
    FOREIGN KEY(execution,attempt) REFERENCES installation_attempts(execution,attempt)
);
-- Legacy jobs were never reserved. Do not replay them or fabricate receipts.
UPDATE executions SET phase='Failed',logs=array_append(logs,'Upgrade requires a fresh plan')
 WHERE kind='Installation' AND phase IN ('Queued','Running','Cancelling');
