"""Tenant-local, immutable teaching branches. Only the fixed offline probe can run."""
from pathlib import Path
import secrets
import time
import yaml

from bootstrap import digest
from repository import Conflict
import check_protocol
import install_guard

BOOKS={
    'platform-worker-client':dict(key='worker_client_action',label='Worker 管理身份',
        choices={'inspect':'检查身份期限','renew':'到期续期','rotate':'轮换身份','create':'初始化身份'}),
    'platform-regression':dict(key='regression_mode',label='回归检查',
        choices={'inspect':'只读检查','recover':'恢复演练资源','live':'模拟读写流程'}),
    'platform-health':dict(key=None,label='控制器与 CSI 健康检查',choices={'inspect':'只读检查'}),
}


def branch(body, records, actor, gate, folder, save):
    if set(body)!=set('action source index sha replicas ccm book option'.split()):
        raise ValueError()
    r=next((x for x in records if x['id']==body['source'] and x.get('owner')==digest(actor)),None)
    i=body['index']
    if not r or type(i)!=int or not 0<=i<len(r['snapshots']):
        raise Conflict()
    snap=r['snapshots'][i]
    if snap['sha']!=body['sha'] or digest(snap['data'])!=snap['sha'] or snap['data']['target']!=r['target']:
        raise Conflict()
    spec=BOOKS.get(str(body['book']))
    if (not spec or body['option'] not in list(spec['choices']) or type(body['replicas'])!=int or
            not 1<=body['replicas']<=9 or type(body['ccm'])!=bool or body['action'] not in ('save','check')):
        raise ValueError()
    values={spec['key']:body['option']} if spec['key'] else {}
    data=dict(snap['data'],worker_target=body['replicas'],ccm=body['ccm'])
    result=dict(id=str(time.time_ns())+'-'+secrets.token_hex(4),source=r['id'],index=i,
                target=r['target'],owner=digest(actor),book=body['book'],variables=values,
                parent=snap['sha'],data=data,sha=digest(data),text=yaml.safe_dump(data,sort_keys=False),
                status='Draft',events=[])
    if body['action']=='check':
        if i!=6 or r['status']!='Passed':
            raise Conflict()
        install_guard.admit('Simulation',gate)
        env=gate['environment']
        before=dict(data,provider='Local',completed=5,run=result['id'])
        args=dict(simulation=True,target=r['target'],domain=r['domain'],stage=5,
                  pipeline_inputs=dict(cluster_name=r['target'],workers=data['worker_target'],ccm_enabled=data['ccm']),
                  workers=data['worker_target'],fault=False,
                  operations=[dict(identifier='s5-00',stage=5,playbook='ansible/playbooks/'+body['book']+'.yml',variables=values)],
                  state_before=before,state_after=dict(before,completed=6))
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            cmd=None if 'appliance' in env or env.get('image') else install_guard.isolated_command(Path(tmp),env)
            reply=check_protocol.dispatch(args,env,lambda:(folder.parent.parent/'.maintenance').exists(),cmd)
        if not reply['passed'] or reply['state']!=args['state_after'] or not any(e.get('node')=='s5-00' for e in reply['events']):
            raise Conflict()
        result.update(status='Checked',events=reply['events'])
    folder.mkdir(mode=0o700,exist_ok=True)
    save(folder,result)
    return dict(id=result['id'])
