-- One database per tenant. A row represents a digest in a particular storage domain.
CREATE TABLE media_objects (
    store text NOT NULL CHECK (store IN ('PVC','OCI','OSS','S3')),
    digest text NOT NULL CHECK (digest ~ '^[0-9a-f]{64}$'),
    phase text NOT NULL CHECK (phase IN ('Claimed','Ready','Failed')),
    generation bigint NOT NULL CHECK (generation > 0),
    holder text,
    deadline timestamptz,
    size_bytes bigint CHECK (size_bytes > 0),
    observed timestamptz,
    PRIMARY KEY(store,digest),
    CHECK ((phase='Claimed' AND holder IS NOT NULL AND deadline IS NOT NULL)
        OR (phase<>'Claimed' AND holder IS NULL AND deadline IS NULL)),
    CHECK ((phase='Ready') = (observed IS NOT NULL))
);
-- A plan can be frozen before content exists. A missing artifact remains protected.
CREATE TABLE media_pins (
    frozen text NOT NULL REFERENCES frozen_plans(digest) ON DELETE RESTRICT,
    digest text NOT NULL CHECK (digest ~ '^[0-9a-f]{64}$'),
    PRIMARY KEY(frozen,digest)
);
CREATE INDEX media_pin_digest ON media_pins(digest);
CREATE FUNCTION protect_media() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_TABLE_NAME='media_pins' THEN
        RAISE EXCEPTION 'Frozen reference is immutable';
    END IF;
    IF TG_OP='UPDATE' THEN
        IF NEW.digest<>OLD.digest OR NEW.store<>OLD.store THEN
            RAISE EXCEPTION 'Cannot rebind an artifact';
        END IF;
        RETURN NEW;
    END IF;
    IF OLD.phase='Claimed' OR EXISTS (SELECT 1 FROM media_pins WHERE digest=OLD.digest) THEN
        RAISE EXCEPTION 'Media in use';
    END IF;
    RETURN OLD;
END $$;
CREATE TRIGGER media_no_rebind BEFORE UPDATE OR DELETE ON media_objects
    FOR EACH ROW EXECUTE FUNCTION protect_media();
CREATE TRIGGER media_no_unpin BEFORE UPDATE OR DELETE ON media_pins
    FOR EACH ROW EXECUTE FUNCTION protect_media();

-- Backfill references from pre-upgrade plans without changing the signed manifest.
WITH items AS (
    SELECT digest frozen, i, manifest #> '{result,deployment,gate,reports}' reports
    FROM frozen_plans CROSS JOIN LATERAL jsonb_array_elements(manifest #> '{result,deployment,items}') i
), identities AS (
    SELECT frozen, pair.value->>0 AS object_id FROM items
    CROSS JOIN LATERAL jsonb_each(i #> '{toolchain,archives}') pair
    UNION
    SELECT frozen, i #>> '{compatibility,mirror}' FROM items
    UNION
    SELECT frozen, report.value->'releases'->>(i #>> '{route,domain}') FROM items
    CROSS JOIN LATERAL jsonb_each(reports) report
)
INSERT INTO media_pins(frozen,digest)
SELECT frozen, regexp_replace(object_id, '^sha256:', '') FROM identities WHERE object_id IS NOT NULL
ON CONFLICT DO NOTHING;
