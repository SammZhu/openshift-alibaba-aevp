ALTER TABLE public_read_events ADD COLUMN context jsonb NOT NULL DEFAULT '{}';
