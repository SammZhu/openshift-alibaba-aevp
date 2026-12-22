-- Serialize reservations per tenant without holding the maintenance lock during HTTPS.
CREATE TABLE media_dispatch (
    singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
    next_slot timestamptz NOT NULL DEFAULT 'epoch'
);
INSERT INTO media_dispatch DEFAULT VALUES;
ALTER TABLE media_outbox ADD COLUMN lease text;
ALTER TABLE media_outbox ADD COLUMN failure text;
ALTER TABLE media_outbox ADD COLUMN claimed timestamptz;
