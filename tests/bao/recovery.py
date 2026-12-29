"""Disposable Shamir custodians co-located for testing only."""
from broker import *
import hashlib

def recover():
    keys=json.loads(Path('/tmp/shares').read_text())
    token=Path('/tmp/recovery').read_text()
    path='sys/storage/raft/snapshot'
    def snapshot(body=None):
        url='http://127.0.0.1:8200/v1/'+path
        request=urllib.request.Request(url,headers={'X-Vault-Token':token,'Content-Type':'application/octet-stream'},data=body)
        return urllib.request.urlopen(request,timeout=60).read()
    raw=snapshot()
    digest=hashlib.sha256(raw).digest()
    assert len(raw)>512
    def restore(blob):
        if not secrets.compare_digest(hashlib.sha256(blob).digest(),digest):
            return False
        snapshot(blob)
        return True
    assert not restore(raw[:-1])
    current=api(ITEM,AUTH.read_text())['data']
    api(ITEM,AUTH.read_text(),{'data':{'version':999,'used':True},'options':{'cas':current['metadata']['version']}})
    assert api(ITEM,AUTH.read_text())['data']['data']['version']==999
    assert restore(raw)
    for _ in range(90):
        try:
            if api('sys/seal-status')['sealed']:
                unlock(keys)
            if api(ITEM,AUTH.read_text())['data']['data']==current['data']:
                break
        except Exception:
            pass
        time.sleep(.5)
    else:
        raise RuntimeError('restore')
    api('sys/seal',token,{})
    assert api('sys/seal-status')['sealed']
    unlock(keys)
    record=api(ITEM,AUTH.read_text())['data']['data']
    assert record==current['data']
    job(record)
    print('PASS snapshot, damaged archive rejected, restore, reseal, quorum and sample verification',len(raw))

if __name__=='__main__':
    recover()
