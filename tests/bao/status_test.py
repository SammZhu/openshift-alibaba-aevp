import json, tempfile, time, sys
from pathlib import Path
from types import SimpleNamespace
from email.message import Message
root=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(root/'backend'))
source=(root/'backend/server.py').read_text()
body=source[source.index('        if self.path in ("/api/v1/custody-approval"'):source.index('        if self.path == "/api/v1/otp" and')]
exec('def request(self,otp,role,enabled,leased,leases,token,actor,otp_data):\n'+body)
with tempfile.TemporaryDirectory() as tmp:
    p=Path(tmp)
    otp=SimpleNamespace(file=p/'bindings.enc')
    status=p/'bao-status.json'
    d=dict(initialized=True,sealed=False,standby=False,n=3,t=2,progress=0,observed=int(time.time()),extra='excluded')
    status.write_text(json.dumps(d))
    for role in ('engineer','reviewer'):
        h=Message()
        h['X-Portal-Expected-Role']=role
        r=SimpleNamespace(headers=h,path='/api/v1/custody-status',command='POST',reply=lambda code,v:(code,v))
        def call(user=role,token='otp',enabled=True,data=None):
            return request(r,otp,user,enabled,True,SimpleNamespace(otp={'otp'}),token,user,lambda:data or {})
        assert call()[0]==200 and 'extra' not in call()[1]
        assert call(token='other')[0]==call(enabled=False)[0]==call('other')[0]==call(data={'action':'unseal'})[0]==403
        r.path='/api/v1/custody-approval'
        assert call(data={'action':'submit'})[0]==409
    r.path='/api/v1/custody-status'
    status.write_text(json.dumps(dict(d,observed=0)))
    assert call()[0]==503
    status.unlink()
    assert call()[0]==503
print('PASS')
