-- Provisioned once in an isolated database, never through an application connection.
CREATE ROLE audit_sink LOGIN;
CREATE ROLE audit_reader LOGIN;
CREATE ROLE aap_worker LOGIN;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
CREATE TABLE dispatch (
    job text PRIMARY KEY,
    intent text NOT NULL,
    remote bigint UNIQUE,
    result text CHECK (result IN ('Succeeded','Failed')),
    cancelled integer NOT NULL DEFAULT 0 CHECK (cancelled BETWEEN 0 AND 2)
);
GRANT SELECT, INSERT(job,intent,remote), UPDATE(remote,result,cancelled) ON dispatch TO aap_worker;

CREATE TABLE audit_stream (
    seq bigint PRIMARY KEY,
    event_id text UNIQUE NOT NULL,
    payload jsonb NOT NULL,
    previous text NOT NULL,
    digest text NOT NULL
);
REVOKE ALL ON audit_stream FROM PUBLIC;
GRANT SELECT ON audit_stream TO audit_reader;
CREATE FUNCTION append_event(data jsonb) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
    head public.audit_stream%ROWTYPE;
    pos bigint;
    parent text;
BEGIN
    LOCK TABLE public.audit_stream IN SHARE ROW EXCLUSIVE MODE;
    IF EXISTS (SELECT FROM public.audit_stream WHERE event_id=data->>'auditID') THEN
        IF NOT EXISTS (SELECT FROM public.audit_stream WHERE event_id=data->>'auditID' AND payload=data) THEN
            RAISE EXCEPTION 'audit replay mismatch';
        END IF;
        RETURN;
    END IF;
    SELECT * INTO head FROM public.audit_stream ORDER BY seq DESC LIMIT 1;
    pos := coalesce(head.seq,0)+1;
    parent := coalesce(head.digest,repeat('0',64));
    INSERT INTO public.audit_stream VALUES (pos,data->>'auditID',data,parent,
        encode(sha256(convert_to(parent || ':' || pos || ':' || data::text,'UTF8')),'hex'));
END $$;
REVOKE ALL ON FUNCTION append_event(jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION append_event(jsonb) TO audit_sink;

-- Reviewer must first attest to fencing and remote absence outside the database.
CREATE ROLE recovery_reviewer LOGIN;
CREATE TABLE recovery_log (
    job text PRIMARY KEY REFERENCES dispatch(job),
    intent text NOT NULL,
    ticket text NOT NULL UNIQUE,
    reviewer text NOT NULL,
    closed_at timestamptz NOT NULL DEFAULT now()
);
CREATE FUNCTION close_unlaunched(job_key text, expected text, ticket_id text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
BEGIN
    IF ticket_id IS NULL OR ticket_id !~ '^AEVP-[0-9]{4,12}$' THEN
        RAISE EXCEPTION 'review ticket required';
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended(job_key, 781));
    UPDATE public.dispatch SET cancelled=2,result='Failed'
        WHERE job=job_key AND intent=expected AND remote IS NULL AND result IS NULL AND cancelled=1;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'not a cancelled unresolved claim';
    END IF;
    INSERT INTO public.recovery_log(job,intent,ticket,reviewer)
        VALUES(job_key,expected,ticket_id,session_user);
END $$;
REVOKE ALL ON FUNCTION close_unlaunched(text,text,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION close_unlaunched(text,text,text) TO recovery_reviewer;
GRANT SELECT ON dispatch, recovery_log TO recovery_reviewer;
