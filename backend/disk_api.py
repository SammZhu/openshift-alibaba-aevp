import os
import shutil
import json
import secrets
import time
from pathlib import Path
from disk_guard import publish


def dispatch(directory, mirror, role, actor, body):
    root=Path(directory)
    try:
        state=json.loads((root/'status').read_bytes())
        if abs(time.time()-state['heartbeat'])>15:
            return 503,{}
        if mirror:
            state['enabled']=False
        if body is None:
            state['pending']=(root/'request').exists()
            pool=Path('/opt/aevp-archives')
            if state.get('fixture') and os.getenv('AEVP_TEST_POOL'):
                pool=Path(os.environ['AEVP_TEST_POOL'])
            if pool.is_dir():
                try:
                    policy=json.loads((pool/'policy.json').read_text())
                    files=list(pool.glob('dr-*.zip'))
                    state['archive']=dict(count=len(files),size=sum(f.stat().st_size for f in files),
                        available=shutil.disk_usage(pool).free,keep=int(policy['keep']),
                        reserve=int(policy['reserve']))
                except (OSError,ValueError,KeyError,TypeError):
                    state['archiveError']=True
            return 200,state
        op=body['op']
        fields={'scan':(), 'policy':('values',), 'plan':(), 'approve':('id',),'run':('id',)}
        if not isinstance(op,str) or op not in fields or set(body)!={'op',*fields[op]}:
            return 400,{}
        if role!=('reviewer' if op in ('approve','policy') else 'engineer'):
            return 403,{}
        if op not in ('scan','policy') and not state['enabled']:
            return 403,{}
        if (root/'request').exists():
            return 409,{}
        nonce=secrets.token_hex(12)
        publish(root/'request',dict(body,actor=actor,role=role,nonce=nonce))
        return 202,dict(nonce=nonce)
    except (OSError,ValueError,KeyError,TypeError):
        return 503,{}
