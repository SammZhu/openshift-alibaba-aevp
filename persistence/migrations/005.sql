-- Never upgrade an imported inventory to a collected one on replay.
ALTER TABLE inventories ADD COLUMN collected boolean NOT NULL DEFAULT false;
CREATE TABLE spending_limits (
    version integer PRIMARY KEY,
    monthly_fen bigint NOT NULL CHECK (monthly_fen > 0),
    reviewer text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE frozen_plans (
    digest text PRIMARY KEY,
    assessment text NOT NULL REFERENCES assessments(digest),
    manifest jsonb NOT NULL,
    author text NOT NULL,
    submitted_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    decision text CHECK (decision IN ('Approved','Rejected')),
    reviewer text,
    decided_at timestamptz,
    CHECK ((decision IS NULL AND reviewer IS NULL AND decided_at IS NULL)
        OR (decision IS NOT NULL AND reviewer IS NOT NULL AND reviewer <> author AND decided_at IS NOT NULL))
);
ALTER TABLE executions DROP CONSTRAINT executions_kind_check;
ALTER TABLE executions ADD CONSTRAINT executions_kind_check CHECK (kind IN ('Review','Release','Installation'));
