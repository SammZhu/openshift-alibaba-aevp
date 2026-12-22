-- Preserve every head and its original destination while automatic retries are paused.
ALTER TABLE media_outbox ADD COLUMN retry_base int NOT NULL DEFAULT 0;
ALTER TABLE media_outbox ADD CONSTRAINT retry_window CHECK(retry_base BETWEEN 0 AND attempts);
CREATE TABLE media_redrives (
    alert bigint NOT NULL, subscription text NOT NULL, attempts int NOT NULL,
    reviewer text NOT NULL, reviewed timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (alert,subscription,attempts)
);
CREATE TABLE media_patrol (
    singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
    config text NOT NULL, state text NOT NULL, revision bigint NOT NULL,
    inspected timestamptz NOT NULL DEFAULT clock_timestamp()
);
