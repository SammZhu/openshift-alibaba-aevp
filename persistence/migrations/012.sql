-- Evidence has no dispatch authority. Only one reviewed report per terminal event.
CREATE TABLE field_reviews (
    subject text PRIMARY KEY,
    terminal text NOT NULL UNIQUE,
    packet jsonb NOT NULL,
    imported_by text NOT NULL,
    imported_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
