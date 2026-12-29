"""Offline north Local gate. No credentials enter the Portal database."""
import secrets
import time


class Lease:
    def __init__(self, exchange, stopped, clock=time.monotonic, wait=time.sleep):
        self.exchange, self.stopped = exchange, stopped
        self.clock, self.wait = clock, wait
        self.until = self.poll = 0
        self.nonce = None
        self.failed = False

    def check(self):
        if self.failed or self.stopped():
            return True
        now = self.clock()
        if self.until and now >= self.until:
            self.failed = True
            return True
        if now < self.poll:
            return False
        try:
            if not self.nonce and self.until - now <= 30:
                self.nonce = secrets.token_hex(16)
                self.exchange('request', self.nonce)
            ttl = self.exchange('check', self.nonce)
            self.poll = now + 1
            if ttl:
                if not 0 < ttl <= 60:
                    raise ValueError()
                self.until = now + ttl
                self.nonce = None
            if self.until and self.clock() >= self.until:
                raise ValueError()
            return False
        except Exception:
            self.failed = True
            return True

    def execute(self, run):
        deadline = self.clock() + 40
        try:
            while self.clock() < deadline:
                if self.check():
                    break
                if self.until:
                    result = run(self.check)
                    return 'Failed' if self.check() else result
                self.wait(.25)
            return 'Failed'
        finally:
            self.exchange('close', None)


def linked(connect, space, ident, claim, intent, stopped, run):
    def exchange(op, nonce):
        with connect(space.database) as db:
            args = (ident, claim, intent)
            if op == 'close':
                db.execute('DELETE FROM custody.requests WHERE job=%s AND owner_id=%s AND intent=%s', args)
                return
            if not db.execute('SELECT 1 FROM custody.eligible WHERE id=%s AND claim=%s AND intent=%s', args).fetchone():
                raise ValueError()
            if op == 'request':
                db.execute("""INSERT INTO custody.requests VALUES (%s,%s,%s,%s,clock_timestamp(),NULL)
                    ON CONFLICT(job) DO UPDATE SET owner_id=excluded.owner_id,intent=excluded.intent,
                    nonce=excluded.nonce,requested=excluded.requested,approved=NULL""", (*args, nonce))
            elif nonce:
                row = db.execute("""SELECT floor(extract(epoch FROM approved+interval '60 seconds'-clock_timestamp()))
                    FROM custody.requests WHERE job=%s AND owner_id=%s AND intent=%s AND nonce=%s""",
                    (*args, nonce)).fetchone()
                if not row or row[0] is not None and row[0] <= 0:
                    raise ValueError()
                return float(row[0] or 0)
    return Lease(exchange, stopped).execute(run)
