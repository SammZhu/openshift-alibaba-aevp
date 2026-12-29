BEGIN;
CREATE SCHEMA custody;
CREATE UNLOGGED TABLE custody.requests(job text PRIMARY KEY,owner_id text NOT NULL,intent text NOT NULL,
nonce text UNIQUE NOT NULL,requested timestamptz NOT NULL,approved timestamptz);
CREATE VIEW custody.eligible AS
\ir eligible.sql
;
COMMIT;
