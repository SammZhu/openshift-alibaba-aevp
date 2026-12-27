import sys,tempfile,json,hashlib,types
from pathlib import Path
sys.path[:0]=['backend','persistence']
import recovery
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
with tempfile.TemporaryDirectory() as folder:
 s=types.SimpleNamespace(folder=Path(folder),account='north',signer=Ed25519PrivateKey.generate())
 path=s.folder/'custody-v1.json'
 path.write_text(json.dumps([dict(id='a'*16,source=dict(method='异地离线介质',retrieved=True,actualPackageVerified=True,actualDecryption=True),sha='a'*64,demo=True,state='draft',events=[],versions=[])]))
 def act(op,actor,ref='DR-07',fail=False,**kw):
  old=path.read_bytes()
  x=json.loads(old)[0]
  d=dict(op=op,id=x['id'],version=len(x['events']),sites=['A','B'],confirmed=True,ref=ref,evidence=hashlib.sha256((ref+' simulated evidence').encode()).hexdigest(),digest=x['versions'][-1]['digest'] if x['versions'] else '')
  d.update(kw)
  try:r=recovery.custody(s,'engineer' if op=='submit' else 'reviewer',actor,d)
  except (ValueError,PermissionError,recovery.Conflict):
   assert fail and path.read_bytes()==old
   return
  assert not fail
  return r[0]
 act('submit','a',sites=['A','A'],fail=True)
 act('submit','a')
 act('approve','a',fail=True)
 act('approve','b',version=0,fail=True)
 act('return','b',note='需补充凭据')
 act('submit','a',note='重复凭据',fail=True)
 act('submit','a','DR-08',note='已更新凭据',sites=['A','C'])
 act('approve','b',fail=True)
 r=act('approve','b','DR-08')
 assert r['state']=='approved' and r['versions'][1]['plan']['previousDigest']==r['versions'][0]['digest']
 print('PASS temporary approval and 5 rejection cases')
