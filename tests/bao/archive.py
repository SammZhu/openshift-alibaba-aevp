"""Synthetic recovery helpers. No token or unseal share on stdout."""
import base64
import json
import os
import sys
import time
import urllib.request
from pathlib import Path
from broker import api, AUTH, ITEM, job


def snapshot(data=None):
    request=urllib.request.Request('http://127.0.0.1:8200/v1/sys/storage/raft/snapshot',
        headers={'X-Vault-Token':Path('/tmp/recovery').read_text(),'Content-Type':'application/octet-stream'},data=data)
    return urllib.request.urlopen(request,timeout=60).read()


def wait_leader():
    for _ in range(100):
        try:
            if api('sys/leader')['is_self']:
                return
        except Exception:
            pass
        time.sleep(.5)
    raise TimeoutError


def main(op):
    if op=='backup':
        record=api(ITEM,AUTH.read_text())['data']['data']
        print(json.dumps(dict(version=record['version'],blob=base64.b64encode(snapshot()).decode())))
    elif op=='restore':
        payload=json.load(sys.stdin)
        snapshot(base64.b64decode(payload['blob'],validate=True))
        for _ in range(100):
            try:
                if api('sys/seal-status')['sealed']:
                    print('sealed')
                    return
                if api(ITEM,AUTH.read_text())['data']['data']['version']==payload['version']:
                    break
            except Exception:
                pass
            time.sleep(.5)
        else:
            raise TimeoutError
        main('verify')
    elif op=='verify':
        record=api(ITEM,AUTH.read_text())['data']['data']
        job(record)
        print(record['version'])
    elif op=='lock':
        api('sys/seal',Path('/tmp/recovery').read_text(),{})
        assert api('sys/seal-status')['sealed']
    elif op in ('part1','part2'):
        # Disposable stand-ins only. Never accept browser-provided share indices or files.
        part=json.loads(Path('/tmp/shares').read_text())[int(op[-1])-1]
        state=api('sys/unseal',data={'key':part})
        if not state['sealed']:
            wait_leader()
        print(state['progress'])
    elif op=='state':
        s=api('sys/seal-status')
        print(json.dumps({k:s[k] for k in ('sealed','progress','t','n')}))
    else:
        raise ValueError


if __name__=='__main__':
    main(sys.argv[1])
