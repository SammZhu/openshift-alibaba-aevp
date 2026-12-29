"""Run only inside a disposable Portal pod with a fresh loopback database."""
from psycopg.types.json import Jsonb
import psycopg,sys
from unittest.mock import patch
from bootstrap import digest
import install_gate as gate
import execution
from pathlib import Path
op,binding=sys.argv[1:]
doc={'assessment':'offline','result':{}}
key=digest([doc,'engineer'])
with psycopg.connect('host=127.0.0.1 dbname=postgres user=postgres') as db:
    if op=='prepare':
        db.execute("""
CREATE TABLE executions(id text,phase text,kind text,claim text,request_key text,payload jsonb,updated_at timestamptz,logs text[]);
CREATE TABLE installation_attempts(execution text,attempt int,frozen text,actor text,released timestamptz,acquired timestamptz);
CREATE TABLE deployment_confirmations(frozen text,attempt int,actor text,consumed timestamptz);
CREATE TABLE frozen_plans(digest text,decision text,author text,reviewer text,manifest jsonb,submitted_at timestamptz,decided_at timestamptz);
CREATE TABLE deployment_targets(execution text,intent text,provider text,state text);
""")
        db.execute("INSERT INTO frozen_plans VALUES(%s,NULL,'engineer',NULL,%s,now(),NULL)",(key,Jsonb(doc)))
        folder=Path('/tmp')
        db.execute((folder/'link.sql').read_text().replace(r'\ir eligible.sql',(folder/'eligible.sql').read_text()).replace('BEGIN;','').replace('COMMIT;',''))
        with patch.object(gate,'manifest',return_value=doc):
            try:
                gate.handle(db,None,'approve-install',{'digest':key},'engineer')
            except gate.Conflict:
                pass
            else:
                raise AssertionError
    elif op=='cancel':
        execution.cancel(db,'j1')
    else:
        n=int(op)
        if n==2:
            assert db.execute("SELECT phase FROM executions WHERE id='j1'").fetchone()[0]=='Cancelling'
            db.execute("UPDATE installation_attempts SET released=now()")
            db.execute("UPDATE frozen_plans SET decision=NULL,reviewer=NULL")
        with patch.object(gate,'manifest',return_value=doc):
            gate.handle(db,None,'approve-install',{'digest':key},'reviewer')
        j='j'+op
        db.execute("INSERT INTO executions VALUES(%s,'Running','Installation',%s,%s,%s)",(j,j,'install-'+key,Jsonb({'frozen':key})))
        db.execute("INSERT INTO installation_attempts VALUES(%s,%s,%s,'engineer',NULL,now())",(j,n,key))
        db.execute("INSERT INTO deployment_confirmations VALUES(%s,%s,'engineer',now())",(key,n))
        db.execute("INSERT INTO deployment_targets VALUES(%s,%s,'Local','Running')",(j,binding))
