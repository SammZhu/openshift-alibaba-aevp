"""Read-only DR probes for the local teaching node. Publish summaries only."""
import hashlib
import json
import re
import subprocess
import tarfile
import time
from pathlib import Path

root = Path(__file__).resolve().parent
pod = (root/'source').read_text().strip()

state = json.loads((root/'state.json').read_text())
batch = state['batch']
if not re.fullmatch('dr-[a-f0-9]{24}', batch) or not re.fullmatch('aevp-[a-z0-9-]+',pod):
    raise ValueError('identity')
store = root.parent/batch/pod
clone=next(r['clone'] for r in json.loads((root/'catalog.json').read_text())['rows'] if r['batch']==batch)
sha = lambda b: hashlib.sha256(b).hexdigest()
out = dict(batch=batch, digest=state['digest'], at=time.time(), checks=[], errors=[])


def run(*args):
    return subprocess.check_output(args, timeout=30).decode().strip()


def check(group, name, old, live):
    out['checks'].append(dict(group=group,name=name,old=old,live=live))


def code():
    with tarfile.open(store/'backend.gz') as t:
        files = {f.name: sha(t.extractfile(f).read()) for f in t if f.isfile()
                 and f.name.endswith(('.js','.py','.css','.html'))}
    script = """import pathlib,json,hashlib
print(json.dumps({str(p):hashlib.sha256(p.read_bytes()).hexdigest()
 for p in pathlib.Path('backend').rglob('*') if p.suffix in ('.js','.py','.html','.css') and p.is_file()}))"""
    live = json.loads(run('podman','exec',pod+'-portal','python','-c',script))
    for m in (files,live):
        if 'backend/app.js' not in m:
            raise ValueError()
    def version(m):
        return sha(json.dumps(m,sort_keys=True).encode())
    check('code','Portal 代码',version(files),version(live))
    out['changed'] = sorted(k for k in files.keys()|live.keys() if files.get(k)!=live.get(k))


def git():
    with tarfile.open(store/'portal-data.gz') as t:
        for tenant in ('north','south'):
            for repo in ('git','delivery-v2'):
                d='web/'+tenant+'/'+repo
                before=t.extractfile('./'+d+'/.git/refs/heads/main').read().decode().strip()
                after=run('podman','exec',pod+'-portal','git','-C','artifacts/'+d,'rev-parse','main')
                if not all(re.fullmatch('[0-9a-f]{40,64}',v) for v in (before,after)):
                    raise ValueError()
                check('git',tenant+' / '+repo,before,after)
        name='./web/north/custody-v1.json'
        old=t.extractfile(name).read() if name in t.getnames() else b'[]'
        live=run('podman','exec',pod+'-portal','python','-c',
                 "from pathlib import Path;p=Path('artifacts/web/north/custody-v1.json');print(p.read_text() if p.exists() else '[]')")
        def summary(raw):
            records=json.loads(raw)
            return str(len(records))+' 条 · '+sha(json.dumps(records,sort_keys=True).encode())[:16]
        check('records','保管记录',summary(old),summary(live))


def images():
    ids=(store/'images').read_text().splitlines()
    if len(ids)!=4:
        raise ValueError()
    for role,old in zip(('portal','engine','ee','pg16'),ids):
        live=run('podman','inspect','--format','{{.Image}}',pod+'-'+role).removeprefix('sha256:')
        if not all(re.fullmatch('[0-9a-f]{64}',v) for v in (old,live)):
            raise ValueError()
        check('images',role,old,live)


def db(p, name):
    # One consistent, read-only snapshot per database. Never emit row values.
    sql = r"""BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL statement_timeout='8s';
SET LOCAL lock_timeout='1s';
SET LOCAL timezone='UTC';
SELECT format('SELECT %L,count(*),encode(sha256(convert_to(coalesce(string_agg(h, '''' order by h collate "C"),''''),''UTF8'')),''hex'') FROM (SELECT encode(sha256(convert_to(to_jsonb(t)::text,''UTF8'')),''hex'') h FROM public.%I t) s',tablename,tablename)
FROM pg_tables WHERE schemaname='public' ORDER BY tablename
\gexec
ROLLBACK;
"""
    raw=subprocess.check_output(['podman','exec','-i',p+'-pg16','psql','-XAtq','-v','ON_ERROR_STOP=1',
           '-h','/tmp/aevp-db/pg16','-U','aevp','-d',name],input=sql.encode(),timeout=35)
    if not raw or not all(re.fullmatch(rb'[a-z0-9_]+\|[0-9]+\|[0-9a-f]{64}',line) for line in raw.splitlines()):
        raise ValueError()
    return {x.split('|')[0]:x.split('|')[1:] for x in raw.decode().splitlines()}


def databases():
    if not state['copy'] or run('podman','pod','inspect',clone,'--format','{{.Id}}')!=(store/'test-id').read_text().strip():
        raise ValueError()
    out['tables']={}
    for name,label in [('aevp','平台'),('aevp_a1','north'),('aevp_b2','south')]:
        a,b=db(clone,name),db(pod,name)
        check('db',label,sha(json.dumps(a,sort_keys=True).encode()),sha(json.dumps(b,sort_keys=True).encode()))
        out['tables'][label]=dict(count=len(b),before=len(a),changed=sorted(k for k in a.keys()|b.keys() if a.get(k)!=b.get(k)))


if state['status']!='已验证' or sha((store/'SHA256SUMS').read_bytes())!=state['digest']:
    raise ValueError('batch not verified')
for probe in (code,git,images,databases):
    try:
        probe()
    except Exception as exc:
        out['errors'].append(probe.__name__)
        print(probe.__name__,type(exc).__name__)
if json.loads((root/'state.json').read_text())['batch']!=batch:
    raise ValueError('batch changed')
baseline=root/(batch+'.baseline')
if not baseline.exists() and not out['errors'] and len(out['checks'])==13:
    tmp=baseline.with_suffix('.staging')
    tmp.write_text(json.dumps(out['checks']))
    tmp.replace(baseline)
print([(x['name'],x['old']==x['live']) for x in out['checks']])
subprocess.run(['podman','exec','-i',pod+'-portal','python','-c',"""import pathlib,sys,os
os.umask(0o077)
p=pathlib.Path('/tmp/dr-observed.json')
t=p.with_suffix('.next')
t.write_bytes(sys.stdin.buffer.read())
t.replace(p)"""],input=json.dumps(out).encode(),timeout=15,check=True)
