"""Only consume explicitly pending, live offline requests."""
import os, subprocess
import re
from probe_agent import require

QUERY = """SELECT r.nonce FROM custody.requests r JOIN custody.eligible e
ON (r.job,r.owner_id,r.intent)=(e.id,e.claim,e.intent)
WHERE r.approved IS NULL AND r.requested BETWEEN clock_timestamp()-interval '40 seconds' AND clock_timestamp()"""


def query(sql):
    return subprocess.check_output(['podman','exec',os.environ['AEVP_PG_CONTAINER'],'psql','-XAtq','-v','ON_ERROR_STOP=1',
        '-h','/tmp/aevp-db/pg16','-U','aevp','aevp_a1','-c',sql],timeout=10).decode().splitlines()


def serve(grant, consume, sql=query):
    for nonce in sql(QUERY):
        require(re.fullmatch('[a-f0-9]{32}', nonce))
        ticket = grant()
        if nonce not in sql(QUERY):
            continue
        consume(ticket)
        sql("UPDATE custody.requests SET approved=clock_timestamp() WHERE nonce='"+nonce+
            "' AND approved IS NULL AND nonce IN ("+QUERY+")")
