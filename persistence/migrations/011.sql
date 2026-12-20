-- A running stop request is not a remote cancellation receipt.
ALTER TABLE site_runs ADD COLUMN stop_requested boolean NOT NULL DEFAULT false;
