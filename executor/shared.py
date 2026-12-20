"""PostgreSQL implementation of the AAP dispatch transaction boundary."""
from contextlib import contextmanager

import psycopg


class Shared:
    def __init__(self, connect):
        self.connect = connect

    @contextmanager
    def transaction(self, key):
        with self.connect() as db:
            # Excludes competing first inserts too, when SELECT FOR UPDATE has no row.
            db.execute("SET LOCAL lock_timeout = '10s'")
            db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 781))", (key,))
            yield lambda sql, params: db.execute(sql.replace("?", "%s"), params)


def lab_connection(role):
    import os
    socket = os.environ["PGHOST"]
    if not socket.startswith("/tmp/aevp-") or role not in {"audit_sink","audit_reader","aap_worker","recovery_reviewer","session_broker"}:
        raise ValueError("private lab roles only")
    return psycopg.connect(host=socket, port=5432, dbname="postgres", user=role,
                           options="-c search_path=public", connect_timeout=5)


def writable_pair(hosts, *, tls=None, lab=False):
    """One primary selected by libpq per transaction. Never retry an ambiguous launch."""
    from pathlib import Path
    import re
    if len(hosts) != 2 or hosts[0] == hosts[1]:
        raise ValueError("two distinct endpoints required")
    if lab:
        import os
        root = os.environ["PGHOST"]
        if (not re.fullmatch(r"/tmp/aevp-[\w-]+", root) or
                hosts != [root, root+"/secondary"] or tls is not None):
            raise ValueError("lab sockets required")
        options = {}
    else:
        if (not all(re.fullmatch(r"[a-zA-Z0-9.-]+", host) for host in hosts) or not tls
                or set(tls) != {"sslrootcert", "sslcert", "sslkey"}
                or not all(Path(s).is_absolute() for s in tls.values())):
            raise ValueError("explicit server names and TLS credentials required")
        options = dict(tls, sslmode="verify-full", gssencmode="disable")
    return psycopg.connect(host=",".join(hosts), port=5432, dbname="postgres", user="aap_worker",
                           target_session_attrs="read-write", connect_timeout=3,
                           options="-c search_path=public", **options)



class Worker(Shared):
    """One worker incarnation per job. After losing a lease this object must be discarded."""
    def __init__(self, connect, key, actor, ttl=60):
        super().__init__(connect)
        self.key,self.actor,self.ttl = key,actor,ttl
        self.epoch = None

    @contextmanager
    def transaction(self, key):
        if key != self.key:
            raise ValueError("wrong job")
        with super().transaction(key) as execute:
            epoch, = execute("SELECT dispatch_lease(?,?,?,?)",
                             (key,self.actor,self.epoch,self.ttl)).fetchone()
            yield execute
        self.epoch = epoch

    @contextmanager
    def takeover(self, expected, intent):
        """Require an existing unresolved intent and exactly one generation change."""
        if self.epoch is not None or type(expected) is not int or expected<1:
            raise ValueError("expected the last durable generation")
        with super().transaction(self.key) as execute:
            row=execute("SELECT intent,result FROM dispatch WHERE job=? FOR UPDATE",(self.key,)).fetchone()
            if row!=(intent,None):
                raise ValueError("missing or closed job")
            epoch,=execute("SELECT dispatch_lease(?,?,NULL,?)",(self.key,self.actor,self.ttl)).fetchone()
            if epoch!=expected+1:
                raise ValueError("stale takeover request")
            yield execute
        self.epoch=epoch

    def heartbeat(self):
        with self.transaction(self.key):
            pass
