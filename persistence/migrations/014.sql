CREATE TABLE workspace_repairs (
    ticket text PRIMARY KEY,
    snapshot text NOT NULL,
    issue text NOT NULL,
    requested_by text NOT NULL,
    reviewed_by text,
    applied_by text,
    phase text NOT NULL CHECK (phase IN ('Requested','Approved','Rejected','Applied','Failed','Expired')),
    created timestamptz NOT NULL DEFAULT clock_timestamp(),
    expires timestamptz NOT NULL DEFAULT clock_timestamp() + interval '10 minutes',
    updated timestamptz NOT NULL DEFAULT clock_timestamp()
);
