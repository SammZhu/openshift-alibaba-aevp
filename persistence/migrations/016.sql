-- One tenant database and one physical media pool per tenant.
CREATE TABLE media_batches (
    id text PRIMARY KEY CHECK (id ~ '^[a-f0-9]{24}$'),
    revision text NOT NULL CHECK (revision ~ '^[a-f0-9]{64}$'),
    requester text NOT NULL,
    reviewer text CHECK (reviewer <> requester),
    phase text NOT NULL CHECK (phase IN
        ('Requested','Queued','Running','Cancelling','Cancelled','Rejected','Expired','Failed','Succeeded')),
    summary jsonb NOT NULL,
    reserved bigint NOT NULL DEFAULT 0 CHECK (reserved>=0),
    completed integer NOT NULL DEFAULT 0 CHECK (completed>=0),
    stage text NOT NULL DEFAULT 'Review' CHECK (stage IN ('Review','Dispatch','Validate','Validated','Restore','Restored','Verify','Complete')),
    worker text,
    job_uid text,
    created timestamptz NOT NULL DEFAULT clock_timestamp(),
    expires timestamptz NOT NULL,
    updated timestamptz NOT NULL DEFAULT clock_timestamp(),
    CHECK (phase IN ('Queued','Running','Cancelling') OR reserved=0),
    CHECK (phase NOT IN ('Queued','Running','Cancelling','Succeeded') OR reviewer IS NOT NULL)
);
CREATE UNIQUE INDEX media_single_reservation ON media_batches ((true))
    WHERE phase IN ('Queued','Running','Cancelling');
CREATE UNIQUE INDEX media_single_request ON media_batches (revision) WHERE phase='Requested';
