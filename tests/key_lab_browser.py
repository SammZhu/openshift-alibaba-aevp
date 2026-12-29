"""Disposable fixture, no actual cloud credentials or phone seed."""
import os,subprocess,sys,secrets,time,pathlib
sys.path.insert(0,'backend')
from portal_otp import code
from credential_lab import rpc,allowed
root=pathlib.Path(os.environ['PGHOST'])
assert allowed(root)
seed=secrets.token_bytes(32)
other=secrets.token_bytes(32)
dual=os.environ['PROFILE']=='enhanced'
def custodian(v):
 data=['custodian',dict(op='approve',version=v,otp=code(other,int(time.time())//30).decode())]
 def send():
  return subprocess.run(['podman','exec','-i','aevp-broker-test','/opt/ee/bin/python','/opt/read/broker.py','request'],
      input=json.dumps(data).encode()+b'\n',capture_output=True,check=True).stdout
 assert json.loads(send())=={'approved':True}
 assert json.loads(send())=={'error':'denied'}

assert not (root/"key.sock").exists() and not (root/"sealed.json").exists()
proc=subprocess.Popen([sys.executable,'backend/credential_lab.py'],stdin=subprocess.PIPE)
proc.stdin.write(seed+other)
proc.stdin.close()
try:
 exec(pathlib.Path('tests/public_read_browser.py').read_text().split('with sync_playwright() as pw:')[0])
 with sync_playwright() as pw:
  browser=pw.chromium.launch(channel='chrome',args=['--disable-background-networking'])
  e,r=login('engineer'),login('reviewer')
  def press(p,op):
   p.locator('[data-cloud='+op+']').click(timeout=8000)
  def shot(p,name):
   p.locator('.keyLab').screenshot(path=out/(name+'.png'))
  for p in (e,r):
   act(p,'live',True)
   press(p,'kl')
  assert not e.locator('[data-cloud=klNew]').count()
  assert rpc(root,'engineer',dict(op='seal',version=0))=={'error':'denied'}
  press(r,'klNew')
  r.locator('#klSecret').wait_for()
  shot(r,'entry')
  r.screenshot(path=out/'review.png')
  r.click('#klEye')
  assert r.locator('#klSecret').get_attribute('type')=='text'
  r.locator('#klSecret[type=password]').wait_for(timeout=11500)
  canary=r.locator('#klSecret').input_value()
  if time.time()%30>27:time.sleep(3)
  otp=code(seed,int(time.time())//30).decode()
  r.fill('#klOtp',otp)
  with r.expect_request(lambda q:q.url.endswith('key-lab') and q.post_data_json['op']=='seal') as event:
   press(r,'klSeal')
  packet=event.value.post_data_json
  assert canary not in str(packet)
  r.locator('[data-cloud=klNew]').wait_for()
  assert 'v1' in r.locator('#klBody').inner_text()
  shot(r,'sealed')
  assert not (root/'sealed.json').exists()
  assert rpc(root,'reviewer',dict(packet,version=1))=={'error':'denied'}
  assert rpc(root,'reviewer',dict(op='probe',version=1))=={'error':'denied'}
  press(e,'kl')
  if dual:
   e.locator('#klBody').get_by_text('等待独立授权',exact=False).wait_for()
   shot(e,'pending')
   assert rpc(root,'engineer',dict(op='probe',version=1))=={'error':'denied'}
   assert rpc(root,'reviewer',dict(op='approve',version=1))=={'error':'denied'}
   from credential_lab import relay
   assert relay('custodian',dict(op='approve',version=1))=={'error':'denied'}
   if os.getenv('CUSTODY_DESK')=='yes':
    sys.path.insert(0,'tests/bao')
    from flow import flow
    def deny():
     assert rpc(root,'engineer',dict(op='probe',version=1))=={'error':'denied'}
    flow(browser,out,root,other,deny)
   else:
    custodian(1)
   press(e,'kl')
  e.locator('[data-cloud=klProbe]:enabled').wait_for()
  shot(e,'approved')
  press(e,'klProbe')
  e.locator('[data-cloud=klProbe]:disabled').wait_for()
  e.wait_for_function('document.querySelector("#klMsg").textContent.includes("模拟执行成功")')
  assert '模拟执行成功' in e.locator('#klMsg').inner_text()
  shot(e,'used')
  e.screenshot(path=out/'engineer.png')
  assert rpc(root,'engineer',dict(op='probe',version=1))=={'error':'denied'}
  if not r.locator('[data-cloud=klNew]').count():
   press(r,'kl')
  press(r,'klNew')
  r.locator('#klSecret').wait_for()
  assert r.locator('#klSecret').input_value()!=canary
  while code(seed,int(time.time())//30).decode()==otp or time.time()%30>27:
   time.sleep(.25)
  second=r.locator('#klSecret').input_value()
  r.fill('#klOtp',code(seed,int(time.time())//30).decode())
  press(r,'klSeal')
  r.locator('[data-cloud=klNew]').wait_for()
  assert 'v2' in r.locator('#klBody').inner_text()
  assert rpc(root,'engineer',dict(op='probe',version=1))=={'error':'denied'}
  if dual or os.environ["PROFILE"]=="lite":
   restore=subprocess.run(['podman','exec','aevp-broker-test','/opt/ee/bin/python','/opt/read/recovery.py'],capture_output=True,timeout=160)
   if restore.returncode:
    print(restore.stderr.decode()[-450:])
    raise RuntimeError('restore')
   print(restore.stdout.decode())
   assert not rpc(root,'engineer',dict(op='status'))['approved']
  # Privileged synthetic test only. Never return the token, key or plaintext.
  boundary="""from broker import *
t=AUTH.read_text()
r=api(ITEM,t)['data']
assert r['metadata']['version']==3
p=r['data']
assert set(p)=={'version','used','cipher','iv','wrapped'}
job(p)
p['cipher']=('A' if p['cipher'][0]!='A' else 'B')+p['cipher'][1:]
api(ITEM,t,dict(data=p,options={'cas':3}))
print('admin-can-use')
"""
  result=subprocess.run(['podman','exec','-i','aevp-broker-test','/opt/ee/bin/python','-'],
                        input=boundary.encode(),capture_output=True)
  assert result.stdout.strip()==b'admin-can-use'
  if dual:
   time.sleep(30-time.time()%30+.2)
   custodian(2)
  assert rpc(root,'engineer',dict(op='probe',version=2))=={'error':'denied'}
  for name in ('aevp-bao-test','aevp-broker-test'):
   logs=subprocess.run(['podman','logs',name],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,check=True).stdout
   assert all(x.encode() not in logs for x in (canary,second))
  for f in (root/'log',pathlib.Path('.ansible/safe-server.log')):
   assert all(x not in f.read_text() for x in (canary,second))
  print('PASS OpenBao KV versions, administrator can invoke test job')
  print('PASS rotation, stale version, altered ciphertext, log scan')
  assert not errors
  print('PASS roles, OTP, mask, seal, probe, replay, replacement form')
finally:
 proc.terminate()
 proc.wait()
 (root/'key.sock').unlink(missing_ok=True)
