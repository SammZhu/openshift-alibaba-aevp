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
    if not socket.startswith("/tmp/aevp-") or role not in {"audit_sink","audit_reader","aap_worker"}:
        raise ValueError("private lab roles only")
    return psycopg.connect(host=socket, port=5432, dbname="postgres", user=role,
                           options="-c search_path=public", connect_timeout=5)
