-- Reads never confer ownership. Only a local, fenced publication supplies identity.
CREATE TABLE media_usage (
    digest text PRIMARY KEY CHECK (digest ~ '^[a-f0-9]{64}$'),
    identity jsonb,
    hits bigint NOT NULL DEFAULT 0,
    fills bigint NOT NULL DEFAULT 0,
    reused_bytes bigint NOT NULL DEFAULT 0,
    touched timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE media_cleanup (
    id text PRIMARY KEY CHECK (id ~ '^[a-f0-9]{24}$'),
    revision text NOT NULL CHECK (revision ~ '^[a-f0-9]{64}$'),
    preview jsonb NOT NULL,
    phase text NOT NULL CHECK (phase IN ('Requested','Approved','Rejected','Cancelled','Expired','Released')),
    requester text NOT NULL,
    reviewer text CHECK (reviewer <> requester),
    eligible timestamptz,
    expires timestamptz NOT NULL,
    updated timestamptz NOT NULL DEFAULT clock_timestamp(),
    CHECK (phase NOT IN ('Approved','Released') OR (reviewer IS NOT NULL AND eligible IS NOT NULL))
);
CREATE UNIQUE INDEX media_one_cleanup ON media_cleanup ((true)) WHERE phase IN ('Requested','Approved');
