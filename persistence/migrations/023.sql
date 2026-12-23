-- The workspace database is tenant-specific. Retain cleared rows to prevent stale edits.
CREATE TABLE fleet_groups (
    uid text PRIMARY KEY,
    label text NOT NULL CHECK (length(label) <= 24),
    revision bigint NOT NULL CHECK (revision > 0),
    actor text NOT NULL,
    updated timestamptz NOT NULL DEFAULT now()
);
