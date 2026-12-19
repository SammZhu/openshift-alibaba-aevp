-- One PostgreSQL database per workspace. Preserve the inputs to every assessment.
CREATE TABLE inventories (
    digest text PRIMARY KEY,
    captured_at timestamptz UNIQUE NOT NULL,
    document jsonb NOT NULL
);
CREATE TABLE credential_versions (
    slot text NOT NULL,
    version integer NOT NULL,
    valid_until timestamptz NOT NULL,
    revoked boolean NOT NULL,
    PRIMARY KEY (slot,version)
);
CREATE TABLE assessments (
    digest text PRIMARY KEY,
    inventory text NOT NULL REFERENCES inventories(digest),
    request jsonb NOT NULL,
    result jsonb NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
