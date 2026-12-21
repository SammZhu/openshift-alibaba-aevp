-- Separate job records keep the original requester/reviewer authorization immutable.
CREATE TABLE media_checks (
    id text PRIMARY KEY REFERENCES media_cleanup(id),
    worker text, epoch bigint NOT NULL DEFAULT 0,
    state text NOT NULL CHECK(state IN ('Queued','Verifying','Committing','Completed','Interrupted','Failed')),
    verified bigint NOT NULL DEFAULT 0 CHECK(verified>=0),
    updated timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE media_windows (
    bucket timestamptz PRIMARY KEY,
    hits bigint NOT NULL, fills bigint NOT NULL, reused_bytes bigint NOT NULL
);
CREATE FUNCTION media_increment() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP='UPDATE' AND NEW.hits=OLD.hits AND NEW.fills=OLD.fills THEN RETURN NEW; END IF;
    INSERT INTO media_windows VALUES (date_trunc('hour',clock_timestamp()),
        NEW.hits-coalesce(OLD.hits,0), NEW.fills-coalesce(OLD.fills,0),
        NEW.reused_bytes-coalesce(OLD.reused_bytes,0))
    ON CONFLICT(bucket) DO UPDATE SET hits=media_windows.hits+excluded.hits,
        fills=media_windows.fills+excluded.fills,reused_bytes=media_windows.reused_bytes+excluded.reused_bytes;
    RETURN NEW;
END $$;
CREATE TRIGGER media_delta AFTER INSERT OR UPDATE ON media_usage
    FOR EACH ROW EXECUTE FUNCTION media_increment();
CREATE TABLE media_alerts (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    kind text NOT NULL, detail text NOT NULL,
    created timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE media_dependencies (
    batch text NOT NULL REFERENCES media_batches(id),
    cluster_name text NOT NULL, domain text NOT NULL CHECK(domain IN ('public','apsara')),
    digest text NOT NULL CHECK(digest ~ '^[a-f0-9]{64}$'),
    PRIMARY KEY(batch,cluster_name,domain,digest)
);
CREATE TABLE media_capacity_sample (
    singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
    policy text NOT NULL, limits jsonb NOT NULL, measured timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE media_transfers (
    inventory text PRIMARY KEY CHECK(inventory ~ '^[a-f0-9]{64}$'),
    receipt jsonb NOT NULL, verified timestamptz NOT NULL DEFAULT clock_timestamp()
);
