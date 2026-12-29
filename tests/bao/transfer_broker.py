"""Networkless fixture only. Never mint a real cloud credential."""
import http.client,json,os,secrets,socket,struct,sys,time
from dispatch import issue
from probe_agent import ITEM,LOGIN,require

def call(path,token='',body=None):
    c=http.client.HTTPConnection('127.0.0.1',8200,timeout=3)
    try:
        c.request('GET' if body is None else 'POST','/v1/'+path,
                  None if body is None else json.dumps(body),{'X-Vault-Token':token,'Content-Type':'application/json'})
        r=c.getresponse()
        require(r.status==200)
        return json.loads(r.read())
    finally:
        c.close()

def serve():
    require(socket.if_nameindex()==[(1,'lo')])
    material,binding=json.loads(sys.stdin.readline())
    expected=dict(operation='oss:PutObject',binding=binding)
    os.umask(0o077)
    lifecycle=sys.argv[1:]==["lifecycle"]
    events=[]
    end=time.monotonic()+90
    with socket.socket(socket.AF_UNIX) as server:
        server.bind('/run/aevp-job/sts.sock')
        server.listen(1)
        server.settimeout(75)
        print('READY',flush=True)
        while lifecycle or len(events)<5:
            conn,_=server.accept()
            with conn:
                conn.settimeout(3)
                _,uid,_=struct.unpack('3i',conn.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
                with conn.makefile('rb') as f:
                    req=json.loads(f.readline(1024))
                response=dict(binding='',operation='')
                event='deny'
                valid=uid==os.getuid() and time.monotonic()<end
                if lifecycle and valid:
                    print('ELIGIBLE',flush=True)
                    valid=sys.stdin.readline()=='yes\n'
                    if req==dict(expected,operation='check'):
                        response=dict(active=valid,binding=binding)
                if valid and req==expected:
                    token=call(LOGIN,body=issue(material,call))['auth']['client_token']
                    state=call(ITEM,token)['data']['data']
                    event='revoked'
                    if state==dict(expected,active=True):
                        event='allow'
                        response=dict(expected,AccessKeyId='offline'+secrets.token_hex(10),
                            AccessKeySecret=secrets.token_hex(24),SecurityToken=secrets.token_hex(24),
                            expires_epoch=time.time()+(34 if lifecycle else 90))
                events.append(event)
                conn.sendall(json.dumps(response).encode()+b'\n')
    print(' '.join(events))

if __name__=='__main__':
    serve()
