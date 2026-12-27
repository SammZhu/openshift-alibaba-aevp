"""Offline projections and bounded checks. No controller URL, secrets or editable code."""
import fcntl
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
import yaml

from bootstrap import digest
from ledger import connect
from repository import Conflict
import deploy_plan
import install_guard as guard
import task_graph
import pipeline_fields
import workflow

ROOT = Path(__file__).resolve().parent/'automation'
VERSIONS = json.loads((ROOT/'versions.json').read_text())
LOCK = threading.RLock()
RUNNING = set()


def capture(space,intent,work):
    """Persist only the approved callback projection, outside the disposable job."""
    path=work/'events.jsonl'
    target=space.folder/'automation-events'
    seen=0
    def collect():
        nonlocal seen
        if not path.is_file():
            return
        rows=path.read_bytes().split(b'\n')[:-1]
        if len(rows)<=seen:
            return
        target.mkdir(mode=0o700,exist_ok=True)
        data=[json.loads(x) for x in rows[seen:]]
        with (target/(intent+'.jsonl')).open('a') as stream:
            for row in data:
                stream.write(json.dumps(row)+'\n')
        seen=len(rows)
    return collect


def operations(item):
    spec = dict(domain=item['route']['domain'], stages=item['stages'], diskTest=item['diskTest'],
                variables=dict(installation_method=item['method'], ccm_enabled=item['ccm'],
                               csi_disk_enabled=item['driver']['spec']['disk']['enabled'], oadp_enabled=False))
    return [node for node in task_graph.compile_nodes(spec) if node['kind']=='job']


def params(item):
    driver=item['driver']['spec']
    return dict(cluster_name=item['name'], region=item['region'], openshift_version=item['version'],
                target_arch=item['targetArch'], installation_method=item['method'], base_domain=item['domain'],
                vpc=item['vpc'], workers=item['workers'], ccm_enabled=item['ccm'],
                csi_disk_enabled=driver['disk']['enabled'], csi_nas_enabled=driver['nas']['enabled'],
                inventory_ref=item['route']['inventory'], simulation=True)


def save(folder, record):
    tmp=folder/'.next'
    with os.fdopen(os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600),'w') as stream:
        json.dump(record,stream)
    os.replace(tmp,folder/(record['id']+'.json'))


def history(folder):
    return [json.loads(p.read_text()) for p in sorted(folder.glob('*.json'), reverse=True)[:24]]


def state(run, count):
    result=dict(target=run['target'], domain=run['domain'], completed=count, source=run['revision'],
                simulation=True, run=run['id'], plan=run['plan'], provider=run['provider'])
    if 'inputs' in run:
        result['inputs_sha256']=digest(run['inputs'])
    for i in range(count):
        result.update([dict(region=run['params']['region']),dict(mirror_checked=True),
                       dict(method=run['params']['installation_method']),dict(ccm=run['params']['ccm_enabled']),
                       dict(worker_target=run['params']['workers']),dict(offline_checks=True)][i])
    return result


def checkpoint(run, count, actual):
    if actual!=state(run,count) or count!=len(run['snapshots']):
        raise Conflict()
    run['snapshots'].append(dict(data=actual,sha=digest(actual),text=yaml.safe_dump(actual,sort_keys=False)))


def local(run, gate, update, stopped):
    with tempfile.TemporaryDirectory(prefix='portal-check-') as tmp:
        home=Path(tmp)
        environment=gate['environment']
        if 'appliance' in environment or environment.get('image'):
            # Never bypass the appliance execution boundary.
            raise Conflict()
        else:
            command=guard.isolated_command(home,environment)
        (home/'callbacks').mkdir()
        shutil.copy(ROOT/'events.py',home/'callbacks/portal_events.py')
        shutil.copy(ROOT/'probe.yml',home/'probe.yml')
        (home/'ansible.cfg').write_text('[defaults]\ncallbacks_enabled=portal_events\ncallback_plugins=./callbacks\n')
        env=dict(HOME=tmp,TMPDIR=tmp,PATH='/usr/bin:/bin',ANSIBLE_CONFIG=tmp+'/ansible.cfg',
                 LANG='en_US.UTF-8' if os.uname().sysname=='Darwin' else 'C.UTF-8',
                 ANSIBLE_LIBRARY=tmp+'/lib',ANSIBLE_COLLECTIONS_PATH=tmp+'/collections',
                 ANSIBLE_PYTHON_INTERPRETER=os.sys.executable,ANSIBLE_LOCAL_TEMP=tmp+'/tmp',ANSIBLE_REMOTE_TEMP=tmp+'/remote')
        for i in range(len(run['snapshots'])-1,6):
            if stopped():
                return 'Cancelled'
            prior=run['snapshots'][-1]
            if digest(prior['data'])!=prior['sha'] or prior['data']!=state(run,i):
                raise Conflict()
            values=dict(simulation=True,target=run['target'],domain=run['domain'],stage=i,
                        pipeline_inputs=run['params'],workers=run['params']['workers'],fault=run['fault'],
                        operations=[n for n in run['nodes'] if n['stage']==i],
                        state_before=yaml.safe_load(prior['text']),state_after=state(run,i+1),
                        allowed=['ansible/playbooks/'+b+'.yml' for b in deploy_plan.CATALOG['books']])
            path=home/'events.jsonl'
            path.write_text('')
            result=subprocess.run([*command,'-i','localhost,','probe.yml','-e',json.dumps(values)],
                                  cwd=tmp,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL,timeout=60)
            events=[dict(event,stage=i) for event in map(json.loads,path.read_text().splitlines())]
            run['events'].extend(events)
            expected={n['identifier'] for n in values['operations']}
            if result.returncode or {e['node'] for e in events if 'node' in e}!=expected:
                return 'Failed'
            actual=yaml.safe_load((home/'state.yml').read_text())
            checkpoint(run,i+1,actual)
            update(None,i+1,'Running')
    return 'Passed'


def dispatch(space, item, intent, frozen, stopped, update, recheck, local_run):
    if item['route']['executor']=='AAP':
        return workflow.run(space.database,item,intent,frozen,stopped,update,recheck)
    if item['route']['executor']!='Local':
        raise Conflict()
    return local_run()


def execute(space,folder,handle,run,item,gate):
    def stopped():
        return (space.folder/'.maintenance').exists()
    def recheck():
        if stopped() or not guard.current(item,gate):
            raise Conflict()
    def update(remote,count,status):
        if remote:
            run['workflow']=remote
            if count==len(run['snapshots']):
                checkpoint(run,count,state(run,count))
                run['events'].append(dict(stage=count-1,at=int(time.time()),name='Controller 回环 · Job #'+str(remote*10+count-1),status='ok'))
        save(folder,run)
    try:
        run['status']=dispatch(space,item,digest([run['id'],run['plan']]),run['plan'],stopped,update,recheck,
                               lambda:local(run,gate,update,stopped))
    except Exception as exc:
        run.update(status='Failed',reason=type(exc).__name__)
    finally:
        with LOCK:
            run['finished']=int(time.time())
            try:
                save(folder,run)
            finally:
                RUNNING.discard(folder)
                handle.close()


def api(space,role,actor,body):
    folder=space.folder/'automation-checks'
    folder.mkdir(mode=0o700,exist_ok=True)
    with LOCK:
        records=history(folder)
        data=dict(versions=VERSIONS,records=records,stages=deploy_plan.STAGES)
        if body is None:
            data['schema']={d:pipeline_fields.schema(d=='apsara') for d in ['public','apsara']}
            previews={}
            with connect(space.database) as db:
                for key,result in db.execute('SELECT digest,result FROM assessments ORDER BY recorded_at DESC LIMIT 20'):
                    for item in result.get('deployment',{}).get('items',[]):
                        try:
                            previews[key+':'+item['name']]=operations(item)
                        except (KeyError,TypeError,ValueError):
                            continue
                import deployment
                data['executionEvents']={}
                data['progress']={}
                for batch in deployment.history(db):
                    data['progress'][batch['id']]=batch['targets']
                    for target in batch['targets']:
                        path=space.folder/'automation-events'/(target['intent']+'.jsonl')
                        if path.is_file():
                            data['executionEvents'][target['intent']]=[json.loads(x) for x in path.read_bytes().split(b'\n')[:-1][-100:]]
                    for item in batch['plan']['items']:
                        try:
                            previews[batch['id']+':'+item['name']]=operations(item)
                        except (KeyError,TypeError,ValueError):
                            continue
            data['previews']=previews
            data['mappings']=[{k:v for k,v in x.items() if k in ('template','inventory','instanceGroup')}
                              for x in json.loads((deploy_plan.ROOT/'config/install-scheduling.json').read_text()).values()]
            if folder not in RUNNING:
                for r in records:
                    if r['status']=='Running':
                        r['status']='Interrupted'
            for record in records:
                record['canResume']=record.pop('owner',None)==digest(actor) and role=='engineer'
            return data
        if role!='engineer':
            raise PermissionError()
        overrides=body.get('inputs')
        if ('inputs' in body and type(overrides) is not dict) or set(body)-{'inputs'}!={'plan','target','provider','fault','version','retry','workers'}:
            raise ValueError()
        if folder in RUNNING or (space.folder/'.maintenance').exists():
            raise Conflict()
        provider=body['provider']
        if any(type(body[k]) is not str or len(body[k])>128 for k in ('plan','target','retry')):
            raise ValueError()
        if (provider not in ('Local','AAP') or type(body['fault']) is not bool or
                (provider=='AAP' and body['fault']) or body['version'] not in ('base','candidate')
                or type(body['workers']) is not int or not 1<=body['workers']<=(9 if overrides is not None else 4)):
            raise ValueError()
        with connect(space.database) as db:
            row=db.execute('SELECT result FROM assessments WHERE digest=%s',(body['plan'],)).fetchone()
        if not row or 'deployment' not in row[0]:
            raise Conflict()
        plan=row[0]['deployment']
        if len(plan['items'])!=1:
            raise Conflict()
        item=next((x for x in plan['items'] if x['name']==body['target']),None)
        if not item or plan['pins']['source']!=VERSIONS['base']:
            raise Conflict()
        gate=plan['gate']
        guard.admit('Simulation',gate)
        if provider=='Local' and ('appliance' in gate['environment'] or gate['environment'].get('image')):
            raise Conflict()
        baseline=item['workers']
        if overrides is not None:
            item['inputs']=pipeline_fields.project(item,overrides)
            if item['workers']!=body['workers']:
                raise ValueError()
        route=item['route']
        domain=route['domain']
        binding=guard.binding(domain,plan['pins'],gate['environment'])
        route.update(executor=provider,template=binding['template'] if provider=='AAP' else None)
        route.pop('constraints',None)
        if provider=='AAP':
            route['constraints']=binding
        item['compatibility']=guard.compatibility(gate,item['version'],item['targetArch'],domain,item['method'],provider)
        guard.validate_route(item,gate,plan['pins'])
        nodes=operations(item)
        if body['version']=='candidate' and (provider!='Local' or VERSIONS['automation'] or
                any(Path(n['playbook']).stem not in VERSIONS['books'] for n in nodes)):
            raise Conflict()
        now=int(time.time())
        run=dict(id=str(time.time_ns())+'-'+secrets.token_hex(4),target=item['name'],provider=provider,
                 owner=digest(actor),plan=body['plan'],domain=domain,revision=VERSIONS[body['version']],
                 started=now,status='Running',fault=body['fault'],params=params(item),nodes=nodes,
                 events=[],snapshots=[],template=route['template'],workflow=None)
        if provider=='Local':
            run['params']['workers']=body['workers']
        elif body['workers']!=item['workers']:
            raise Conflict()
        run['baselineWorkers']=baseline
        if overrides is not None:
            run['inputs']=overrides
            run['params'].update(item['inputs'])
        if body['retry']:
            old=next((r for r in records if r['id']==body['retry']),None)
            if (not old or old['status']!='Failed' or not old['fault'] or len(old['snapshots'])!=2 or body['fault'] or
                    any(old[k]!=run[k] for k in ['plan','owner','target','revision','params','provider','nodes']) or
                    any(r.get('parent')==old['id'] for r in records)):
                raise Conflict()
            for i,snap in enumerate(old['snapshots']):
                if snap['data']!=state(old,i) or snap['sha']!=digest(snap['data']):
                    raise Conflict()
                checkpoint(run,i,state(run,i))
            run.update(parent=old['id'],resumed=len(old['snapshots'])-1)
            run['events']=[dict(e,inherited=True) for e in old['events'] if e['stage']<run['resumed']]
        else:
            checkpoint(run,0,state(run,0))
        handle=(folder/'lock').open('a')
        try:
            fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            handle.close()
            raise Conflict()
        save(folder,run)
        RUNNING.add(folder)
        threading.Thread(target=execute,args=(space,folder,handle,run,item,gate),daemon=True).start()
        return dict(id=run['id'])
