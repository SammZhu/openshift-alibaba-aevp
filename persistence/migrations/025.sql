CREATE TABLE public_reads (
 mode text PRIMARY KEY CHECK (mode IN ('live','fixture')), state jsonb NOT NULL
);
CREATE TABLE public_read_events (
 mode text NOT NULL REFERENCES public_reads(mode), revision bigint NOT NULL,
 happened timestamptz NOT NULL DEFAULT now(), actor text NOT NULL,
 operation text NOT NULL, outcome text NOT NULL, PRIMARY KEY(mode, revision)
);
