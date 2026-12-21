-- Last authenticated inventory remains pinned through feed failures and restarts.
CREATE TABLE media_feed (
    singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
    revision bigint NOT NULL, stamp text NOT NULL, expires timestamptz NOT NULL,
    clusters int NOT NULL, maintenance text[] NOT NULL, rollback_keys text[] NOT NULL
);
CREATE TABLE media_outbox (
    alert bigint REFERENCES media_alerts(id),
    subscription text NOT NULL,
    attempts int NOT NULL DEFAULT 0,
    due timestamptz NOT NULL DEFAULT clock_timestamp(),
    delivered timestamptz,
    PRIMARY KEY(alert,subscription)
);
CREATE INDEX media_due ON media_outbox(due,alert) WHERE delivered IS NULL;
CREATE INDEX media_pending ON media_outbox(subscription,alert) WHERE delivered IS NULL;
CREATE INDEX media_recent ON media_alerts(kind,id DESC);
CREATE INDEX media_owned ON media_usage(touched,digest) WHERE identity IS NOT NULL;
CREATE TABLE media_totals (
    singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
    hits numeric NOT NULL, fills numeric NOT NULL, saved numeric NOT NULL
);
INSERT INTO media_totals SELECT true,coalesce(sum(hits),0),coalesce(sum(fills),0),
    coalesce(sum(reused_bytes),0) FROM media_usage;
CREATE FUNCTION media_total_delta() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    UPDATE media_totals SET hits=hits+coalesce(NEW.hits,0)-coalesce(OLD.hits,0),
        fills=fills+coalesce(NEW.fills,0)-coalesce(OLD.fills,0),
        saved=saved+coalesce(NEW.reused_bytes,0)-coalesce(OLD.reused_bytes,0);
    RETURN NULL;
END $$;
CREATE TRIGGER media_count AFTER INSERT OR UPDATE OF hits,fills,reused_bytes OR DELETE ON media_usage
    FOR EACH ROW EXECUTE FUNCTION media_total_delta();
