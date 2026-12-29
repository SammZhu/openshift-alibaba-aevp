"""Read committed Portal authorization before every synthetic EE proof."""
import os,sys,json,time,hashlib,subprocess,fcntl
from probe_agent import api,require,ROLE,ITEM,LOGIN,HERE

def active():
    sql=(HERE/'eligible.sql').read_text()
    rows=subprocess.check_output(['podman','exec',os.environ['AEVP_PG_CONTAINER'],'psql','-XAt','-v','ON_ERROR_STOP=1',
        '-h','/tmp/aevp-db/pg16','-U','aevp','aevp_a1','-c',sql],timeout=10).splitlines()
    return {hashlib.sha256(r).hexdigest() for r in rows if r}

def consume(ticket):
    p=subprocess.run([sys.executable,'-B',str(HERE/'probe_agent.py')],input=json.dumps(ticket).encode(),
                     capture_output=True,timeout=70,check=True)
    require(p.stdout.strip()==b'EE PASS')

def issue(m,call=api):
    token=call(LOGIN,body=dict(role_id=m['role_id'],secret_id=m['secret_id']))['auth']['client_token']
    sid=call(ROLE+'/secret-id',token,{})['data']['secret_id']
    return dict(role_id=m['target'],secret_id=sid)

def dispatch(history,now,eligible,grant,run):
    result={}
    for key in eligible():
        if key in history and 0<=now-history[key]<45:
            result[key]=history[key]
            continue
        if key not in eligible():
            continue
        ticket=grant()
        if key in eligible():
            run(ticket)
            result[key]=now
    return result

def main():
    os.umask(0o077)
    with (HERE/'dispatch.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        from rotate import capacity
        capacity()
        m=json.loads((HERE/'issuer.private').read_text())
        if sys.argv[1:]==['verify']:
            for path,body in [(ITEM,None),('sys/audit',None),('auth/aevp-probe/role/issuer/secret-id',{})]:
                token=api(LOGIN,body=dict(role_id=m['role_id'],secret_id=m['secret_id']))['auth']['client_token']
                api(path,token,body,(403,))
            consume(issue(m))
            print('restricted PASS')
            return
        from renewal import remaining
        from linked import serve
        remaining(HERE/'issuer.private', time.time())
        serve(lambda: issue(m), consume)
if __name__=='__main__':
    main()
