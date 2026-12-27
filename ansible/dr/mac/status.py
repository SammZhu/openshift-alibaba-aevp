import sys,json,os,urllib.request,hashlib
from pathlib import Path
class Direct(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None
root=Path.home()/'.aevp-mac-vault'
client=urllib.request.build_opener(urllib.request.ProxyHandler({}),Direct())
def api(body=None):
    req=urllib.request.Request('http://127.0.0.1:58769/api/v1/mac',data=json.dumps(body).encode() if body else None,
        headers={'Authorization':'Bearer '+(root/'reader').read_text().strip(),'Content-Type':'application/json'})
    return json.load(client.open(req,timeout=45))
if __name__=='__main__':
    if sys.argv[1]=='list':
        state=api()
        if not state['online']:sys.exit('offline')
        print(json.dumps(state['batches']))
    elif sys.argv[1]=="failure":
        api(dict(batch=sys.argv[2],phase="failed",done=0))
    else:
        batch,phase,tag,size=sys.argv[2:]
        api(dict(batch=batch,phase=phase,digest=tag,done=int(size)))
