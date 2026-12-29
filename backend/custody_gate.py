"""Portal approves only a public recipient manifest. Never receives private material."""
import hashlib
import json
import os
import re
import time


def act(folder, role, actor, data):
    source=folder/'recipients.json'
    if not source.is_file():
        return {'state':'missing'}
    keys=json.loads(source.read_text())
    if set(keys)!={'A','B','C','admin'} or len(set(keys.values()))!=4 or not all(
            re.fullmatch('[0-9A-F]{40}',x) for x in keys.values()):
        raise ValueError
    digest=hashlib.sha256(json.dumps(keys,sort_keys=True).encode()).hexdigest()
    path=folder/'custody-approval.json'
    now=int(time.time())
    state=json.loads(path.read_text()) if path.exists() else {}
    if state.get('digest')!=digest or not now < state.get('until',0)<=now+900:
        state={'state':'ready','digest':digest}
    if data:
        if set(data)!={'action','digest'} or data['digest']!=digest:
            raise ValueError
        op=data['action']
        if op=='submit' and role=='engineer' and state['state']=='ready':
            state.update(state='pending',until=now+900,author=actor)
        elif op=='approve' and role=='reviewer' and state['state']=='pending' and state['author']!=actor:
            state.update(state='approved',reviewer=actor)
        elif op=='cancel' and role=='reviewer' and state['state'] in ('approved','pending'):
            state={'state':'ready','digest':digest}
        else:
            raise PermissionError
        tmp=path.with_suffix('.new')
        with tmp.open('w') as f:
            json.dump(state,f)
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(path)
    return dict(state=state['state'],digest=digest,keys=keys)


def snapshot(folder):
    d = json.loads((folder/'bao-status.json').read_text())
    if not isinstance(d, dict) or any(type(d[k]) is not bool for k in ('initialized','sealed','standby')):
        raise ValueError
    if any(type(d[k]) is not int for k in ('n','t','progress','observed')):
        raise ValueError
    if not 0 <= time.time()-d['observed'] <= 40:
        raise ValueError
    if d['initialized'] and not (1 <= d['t'] <= d['n'] <= 255 and 0 <= d['progress'] < d['t']):
        raise ValueError
    return {k:d[k] for k in ('initialized','sealed','standby','n','t','progress','observed')}


def desk(path,session,role,headers,data):
    import socket, hashlib
    fields={'login':{'seat','otp'},'state':set(),'logout':set(),'request':set(),
            'confirm':{'id'},'cancel':{'id'}}
    op=data.get('op')
    tokens=headers.get_all('X-Desk',[])
    if op not in fields or set(data)!=fields[op]|{'op'}:
        return 403,{}
    if op=='login':
        if tokens or data['seat'] not in ('A','B') or not re.fullmatch('[0-9]{6}',data['otp']):
            return 403,{}
    elif len(tokens)!=1 or not re.fullmatch('[a-zA-Z0-9_-]{43}',tokens[0]):
        return 403,{}
    if 'id' in data and not re.fullmatch('[a-f0-9]{32}',data['id']):
        return 403,{}
    binding=hashlib.sha256((session+'|'+role).encode()).hexdigest()
    with socket.socket(socket.AF_UNIX) as channel:
        channel.settimeout(5)
        channel.connect(str(path))
        channel.sendall(json.dumps([binding,tokens[0] if tokens else '',data]).encode()+b'\n')
        with channel.makefile('rb') as stream:
            return json.loads(stream.readline(8192))
