-- Each Portal account has a separate lab database.
CREATE TABLE bootstrap (
    account text PRIMARY KEY CHECK (account IN ('north', 'south')),
    record jsonb NOT NULL
);
