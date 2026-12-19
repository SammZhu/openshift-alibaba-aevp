DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='session_broker') THEN
        CREATE ROLE session_broker LOGIN;
    END IF;
END $$;
CREATE TABLE IF NOT EXISTS public.portal_sessions (
    id text PRIMARY KEY,
    ciphertext bytea NOT NULL,
    expires timestamptz NOT NULL
);
GRANT SELECT, INSERT, DELETE ON public.portal_sessions TO session_broker;
