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

-- A leased dispatch cannot be resumed by an unfenced legacy worker.
CREATE TABLE dispatch_owner (
    job text PRIMARY KEY,
    worker text NOT NULL,
    epoch bigint NOT NULL,
    deadline timestamptz NOT NULL
);
CREATE TABLE dispatch_history (
    seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    job text NOT NULL, worker text NOT NULL, epoch bigint NOT NULL,
    action text NOT NULL, recorded timestamptz NOT NULL DEFAULT clock_timestamp(),
    intent text, remote bigint, result text
);
GRANT SELECT ON dispatch_history TO audit_reader;

CREATE FUNCTION dispatch_lease(key text, actor text, expected bigint, ttl int) RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
    owner public.dispatch_owner%ROWTYPE;
    generation bigint;
BEGIN
    IF key !~ '^[0-9a-f]{64}$' OR actor !~ '^[a-z0-9-]{1,64}$' OR ttl NOT BETWEEN 2 AND 300 THEN
        RAISE EXCEPTION 'invalid lease';
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended(key,781));
    SELECT * INTO owner FROM public.dispatch_owner WHERE job=key FOR UPDATE;
    IF expected IS NULL THEN
        IF owner.deadline > clock_timestamp() OR EXISTS
           (SELECT FROM public.dispatch WHERE job=key AND (result IS NOT NULL OR owner.job IS NULL)) THEN
            RAISE EXCEPTION 'dispatch already in use';
        END IF;
        generation := coalesce(owner.epoch,0)+1;
        INSERT INTO public.dispatch_owner VALUES(key,actor,generation,clock_timestamp()+make_interval(secs=>ttl))
          ON CONFLICT(job) DO UPDATE SET worker=actor, epoch=generation, deadline=excluded.deadline;
        INSERT INTO public.dispatch_history(job,worker,epoch,action)
            VALUES(key,actor,generation,CASE WHEN generation=1 THEN 'Claim' ELSE 'Takeover' END);
    ELSE
        UPDATE public.dispatch_owner SET deadline=clock_timestamp()+make_interval(secs=>ttl)
            WHERE job=key AND epoch=expected AND worker=actor AND deadline>clock_timestamp();
        IF NOT FOUND THEN RAISE EXCEPTION 'stale dispatch worker'; END IF;
        generation := expected;
    END IF;
    PERFORM set_config('aevp.fence',key||':'||actor||':'||generation,true);
    RETURN generation;
END $$;
REVOKE ALL ON FUNCTION dispatch_lease(text,text,bigint,int) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION dispatch_lease(text,text,bigint,int) TO aap_worker;

CREATE FUNCTION guard_dispatch() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
    owner public.dispatch_owner%ROWTYPE;
BEGIN
    SELECT * INTO owner FROM public.dispatch_owner WHERE job=NEW.job FOR UPDATE;
    IF FOUND THEN
        IF session_user <> 'recovery_reviewer' AND
           (owner.deadline<=clock_timestamp() OR current_setting('aevp.fence',true) IS DISTINCT FROM
            NEW.job||':'||owner.worker||':'||owner.epoch) THEN
            RAISE EXCEPTION 'unfenced ledger write';
        END IF;
        INSERT INTO public.dispatch_history(job,worker,epoch,action,intent,remote,result)
            VALUES(NEW.job,owner.worker,owner.epoch,session_user||':'||TG_OP,NEW.intent,NEW.remote,NEW.result);
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER guard_dispatch BEFORE INSERT OR UPDATE ON dispatch
    FOR EACH ROW EXECUTE FUNCTION guard_dispatch();
