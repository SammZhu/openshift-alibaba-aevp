-- Never reroute a queued file event when the destination changes.
ALTER TABLE media_outbox ADD COLUMN gateway text;
ALTER TABLE media_outbox ADD COLUMN acknowledgement text;
ALTER TABLE media_outbox ADD CONSTRAINT media_ack_state CHECK (
    (gateway IS NULL AND acknowledgement IS NULL) OR
    (gateway IS NOT NULL AND ((delivered IS NULL AND acknowledgement IS NULL) OR
      (delivered IS NOT NULL AND acknowledgement IS NOT NULL AND acknowledgement ~ '^[a-f0-9]{64}$'))));
CREATE INDEX media_retention ON media_alerts(created,id);
CREATE INDEX media_ack_due ON media_outbox(gateway,subscription,alert) WHERE delivered IS NULL;
