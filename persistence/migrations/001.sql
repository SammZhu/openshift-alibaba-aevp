CREATE TABLE runs (
    tenant text NOT NULL,
    namespace text NOT NULL,
    run_uid text NOT NULL,
    sample text NOT NULL,
    request_key text NOT NULL,
    plan_hash text NOT NULL,
    snapshot jsonb NOT NULL,
    PRIMARY KEY (tenant, namespace, run_uid),
    UNIQUE (tenant, namespace, sample, request_key)
);
CREATE TABLE jobs (
    tenant text NOT NULL,
    namespace text NOT NULL,
    run_uid text NOT NULL,
    job_id text UNIQUE NOT NULL,
    plan_digest text NOT NULL,
    phase text NOT NULL CHECK (phase IN ('Running','Succeeded','Cancelled','Failed')),
    PRIMARY KEY (tenant, namespace, run_uid),
    FOREIGN KEY (tenant, namespace, run_uid) REFERENCES runs
);
CREATE TABLE outbox (
    job_id text PRIMARY KEY REFERENCES jobs(job_id),
    state text NOT NULL CHECK (state IN ('Pending','Sent','Cancelled'))
);
CREATE TABLE mock_receipts (
    job_id text PRIMARY KEY REFERENCES jobs(job_id),
    received_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE releases (
    job_id text PRIMARY KEY REFERENCES jobs(job_id),
    application_set jsonb NOT NULL,
    application jsonb NOT NULL,
    delivery jsonb NOT NULL,
    release jsonb NOT NULL
);
CREATE TABLE events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    namespace text NOT NULL,
    run_uid text NOT NULL,
    event text NOT NULL,
    phase text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (tenant, namespace, run_uid) REFERENCES runs
);
