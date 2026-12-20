CREATE TABLE site_agent_reports (
    anchor text PRIMARY KEY,
    packet jsonb NOT NULL,
    imported_by text NOT NULL,
    imported_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
