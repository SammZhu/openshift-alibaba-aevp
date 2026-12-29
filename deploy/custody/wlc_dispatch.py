"""Lite offline validation dispatcher. Only dedicated test queue and standby receipts."""
import hashlib,json,os,re,subprocess,sys,time
from pathlib import Path
from public_read import grants
from wlc_ingress import single,api,require

PORTAL=os.environ['AEVP_DESK_PORTAL']
IPC=Path.home()/'.local/share/aevp-lite/desk-ipc'


def current():
    query="select state from wlc_offline.public_reads where mode='live'"
    state=json.loads(subprocess.check_output(['podman','exec',PORTAL[:-7]+'-pg16','psql','-XAt',
        '-v','ON_ERROR_STOP=1','-h','/tmp/aevp-db/pg16','-U','aevp','aevp_a1','-c',query],timeout=6))
    require(state['slot']=='standby' and state['version']==1 and state['ref']==Path('offline.ref').read_text().strip())
    return state


def reader(method,path,body):
    return api(path,single('reader'),body)['data']


def dispatch(req):
    require(set(req)=={'mode','scenario','slot','op','version','task','auth','ref'} and req['scenario']=='normal')
    grants.authorize(current(),req)
    key=hashlib.sha256(json.dumps(req,sort_keys=True).encode()).hexdigest()
    with (Path('claims')/key).open('x') as flag:
        flag.write(str(int(time.time())))
    image=os.environ['WLC_OFFLINE_IMAGE']
    require(re.fullmatch('(?:sha256:)?[0-9a-f]{64}',image))
    cmd=['podman','run','--rm','-i','--network=none','--read-only','--cap-drop=all','--pull=never',
         '--log-driver=none','--security-opt=no-new-privileges','--ulimit','core=0:0',
         '--tmpfs=/tmp:rw,mode=1777','--tmpfs=/run/wlc:rw,mode=1777']
    for env in ['HOME=/tmp','READ_MODE=live','WLC_BAO=yes','WLC_READ_ENABLED=yes','WLC_AK_ENABLED=yes',
                'WLC_AK_OWNER=lab','WLC_AK_ARN=acs:ram::lab:user/test']:
        cmd.extend(['-e',env])
    cmd+=['--entrypoint=/opt/ee/bin/python',image,'-B','test.py']
    with subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL) as child:
        def send(value):
            child.stdin.write(json.dumps(value).encode()+b'\n')
            child.stdin.flush()
        try:
            send(req)
            for _ in range(2):
                require(json.loads(child.stdout.readline(512))==req)
                value=grants.obtain(req,current,reader)
                require(value['id']=='synthetic-only' and value['secret'].startswith('synthetic-'))
                send(value)
                del value
            result=json.loads(child.stdout.readline(8192))
            require(child.wait(timeout=8)==0 and result['status']=='ok')
            grants.authorize(current(),req)
            print('offline',req['op'],'two grants complete',flush=True)
            return result
        finally:
            if child.poll() is None:
                child.kill()


def main():
    os.umask(0o077)
    label=subprocess.check_output(['podman','inspect',PORTAL,'--format','{{.ProcessLabel}}'],text=True).strip().split(':',3)[3]
    require(re.fullmatch('s0:c[0-9]+,c[0-9]+',label))
    code=Path('relay.py').read_text().replace('/ipc/desk.sock','/ipc/offline-ee.sock').replace('settimeout(4)','settimeout(100)')
    cmd=['podman','run','--rm','--pull=never','--network=none','--log-driver=none','--read-only','--user=0',
         '--security-opt=no-new-privileges','--cap-drop=all','--security-opt=label=level:'+label,
         '--entrypoint=/opt/venv/bin/python','-i','-v',str(IPC)+':/ipc:rw',os.environ['AEVP_DESK_IMAGE'],'-I','-B','-u','-c',code]
    with subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE) as child:
        require(child.stdout.readline()==b'ready\n')
        subprocess.run(['setfacl','-m','u:'+str(int(os.environ['AEVP_DESK_UID']))+':rw',str(IPC/'offline-ee.sock')],check=True)
        for line in child.stdout:
            try:
                reply=dispatch(json.loads(line))
            except Exception as exc:
                print("offline denied",type(exc).__name__,flush=True)
                reply={'error':'denied'}
            child.stdin.write(json.dumps(reply).encode()+b'\n')
            child.stdin.flush()
    raise RuntimeError('relay stopped')


if __name__=='__main__':
    main()
