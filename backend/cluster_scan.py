"""Tenant-local serialized Ansible fixture runner. No cloud credentials or remote inventory."""
import json
import os
from pathlib import Path
import secrets
import subprocess
import tempfile
import threading
import time
from ledger import connect
from native import Direct
from repository import Conflict

PLAY = Path(__file__).with_suffix('.yml').resolve()
OPERATORS = 'authentication dns ingress network storage kube-apiserver etcd machine-config'.split()


class Scans(threading.Thread):
    def __init__(self, space):
        super().__init__(daemon=True)
        self.space = space
        self.file = space.folder / 'cluster-scans.json'
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.data = json.loads(self.file.read_text()) if self.file.exists() else dict(
            interval=0, targets=[], due=0, jobs=[], baseline={}, identity={})
        for job in self.data['jobs']:
            if job['state'] == 'Running':
                job.update(state="Interrupted", issue=True, end=time.time())
                self.save()

    def save(self):
        tmp = self.file.with_suffix('.new')
        tmp.write_text(json.dumps(self.data))
        tmp.chmod(0o600)
        tmp.replace(self.file)

    def view(self):
        with self.lock:
            return {**self.data, 'jobs': self.data['jobs'][:40],
                    'alive': self.is_alive(), 'operators': OPERATORS}

    def submit(self, req, scheduled=False):
        with self.lock:
            names, mode = req['targets'], req['mode']
            if not isinstance(names, list) or len(names) > 2 or not names or len(set(names)) != len(names):
                raise ValueError()
            if set(req) - {'mode','targets','interval','fault'} or (mode=='identity' and len(names)!=1):
                raise ValueError()
            if not set(names) <= set(Direct.inventory()):
                raise ValueError()
            if mode == 'plan':
                n = req['interval']
                if type(n) != int or n not in (0, 5, 15, 60):
                    raise ValueError()
                self.data.update(interval=n, targets=names, due=time.time() if n else 0)
            else:
                fault = req.get('fault', 0)
                if mode not in ('scan','identity') or type(fault) != int or fault not in range(9):
                    raise ValueError()
                if fault and (len(names) != 1 or mode != 'scan'):
                    raise ValueError()
                if any(j['state'] in ('Queued','Running') for j in self.data['jobs']):
                    raise Conflict()
                if scheduled:
                    self.data['due'] = time.time() + self.data['interval'] * 60
                batch = secrets.token_hex(6)
                self.data['jobs'] = [dict(batch=batch, name=n, start=time.time(), mode=mode,
                    fault=fault, scheduled=scheduled, state='Queued') for n in names] + self.data['jobs'][:198]
            self.save()

    def inspect(self, job):
        name = job['name']
        with connect(self.space.database) as db:
            row = db.execute('SELECT uid,source FROM registrations WHERE name=%s',(name,)).fetchone()
        with tempfile.TemporaryDirectory() as folder:
            result = Path(folder)/'result.json'
            values = dict(alias=name, registered=row[0] if row else '', source=row[1] if row else '',
                observed=Direct.inventory()[name]['uid'], mode=job['mode'], fault=job['fault'],
                sample=dict(available=True, failing=False, progressing=False, operators=OPERATORS,
                            pods=126 if name=='public-lab' else 108, volumes=12 if name=='public-lab' else 9),
                output=str(result))
            env = dict(PATH=os.environ['PATH'], HOME=folder, LANG='C.UTF-8',
                       ANSIBLE_LOCAL_TEMP=folder+'/local',
                       ANSIBLE_REMOTE_TEMP=folder+'/remote')
            subprocess.run(['ansible-playbook','-i','localhost,',str(PLAY),'-e',json.dumps(values)],
                           cwd=folder,env=env,timeout=75,check=True,capture_output=True)
            checks = json.loads(result.read_text())
            if len(checks)!=8 or not all(isinstance(v,str) for v in checks):
                raise ValueError()
            return dict(state='Succeeded', checks=checks, uid=values['registered'],
                        issue=any(v.startswith('!') for v in checks))

    def run(self):
        while not self.stop.wait(1):
            try:
                with self.space.worker.lock, self.lock:
                    if (self.space.folder/'.maintenance').exists():
                        continue
                    d = self.data
                    job = next((j for j in d['jobs'] if j['state']=='Queued'),None)
                    if not job:
                        if d['interval'] and time.time() >= d['due']:
                            self.submit(dict(mode='scan',targets=d['targets']),True)
                        continue
                    job.update(state='Running', claim=time.time())
                    self.save()
                try:
                    outcome = self.inspect(job)
                except Exception as exc:
                    outcome = dict(state='Failed', issue=True, error=type(exc).__name__)
                    if isinstance(exc, subprocess.CalledProcessError):
                        print('cluster scan failed',exc.returncode,flush=True)
                with self.lock:
                    job.update(outcome,end=time.time())
                    if job['state']=='Succeeded' and not job['fault']:
                        d['identity' if job['mode']=='identity' else 'baseline'][job['name']] = job.copy()
                    self.save()
            except Exception as exc:
                print('cluster scheduler',type(exc).__name__,flush=True)
                self.stop.wait(10)
