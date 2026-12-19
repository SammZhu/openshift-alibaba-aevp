"""Encrypted server-side state shared between Portal brokers for the same IdP and origin."""
import hashlib
import json
import time
from cryptography.fernet import Fernet
from executor.shared import lab_connection


class Sessions:
    def __init__(self, key, scope, purpose, limit):
        self.cipher = Fernet(key)
        self.scope = json.dumps([scope,purpose],sort_keys=True)
        self.limit = limit

    def identity(self, handle):
        return hashlib.sha256((self.scope+":"+handle).encode()).hexdigest()

    def put(self, handle, value, expiry):
        identity = self.identity(handle)
        body = self.cipher.encrypt(json.dumps([identity,value]).encode())
        with lab_connection("session_broker") as db:
            db.execute("SELECT pg_advisory_xact_lock(77013)")
            db.execute("DELETE FROM portal_sessions WHERE expires <= now()")
            if db.execute("SELECT count(*) FROM portal_sessions").fetchone()[0] >= self.limit:
                raise ValueError("session limit")
            db.execute("INSERT INTO portal_sessions VALUES (%s,%s,to_timestamp(%s))",(identity,body,expiry))

    def fetch(self, handle, consume=False):
        identity = self.identity(handle)
        sql = ("DELETE FROM portal_sessions WHERE id=%s AND expires>now() RETURNING ciphertext"
               if consume else "SELECT ciphertext FROM portal_sessions WHERE id=%s AND expires>now()")
        with lab_connection("session_broker") as db:
            row = db.execute(sql,(identity,)).fetchone()
        if not row:
            return None
        expected, value = json.loads(self.cipher.decrypt(bytes(row[0])))
        if expected != identity or value[0 if consume else 1] <= time.time():
            return None
        return value

    def pop(self, handle, default=None):
        with lab_connection("session_broker") as db:
            db.execute("DELETE FROM portal_sessions WHERE id=%s",(self.identity(handle),))
