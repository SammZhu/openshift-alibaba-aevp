from probe_agent import *
import re
os.umask(0o077)
def setup():
    image=subprocess.check_output(['podman','image','inspect',EE,'--format','{{.Id}}']).decode().strip()
    require(re.fullmatch(r'(sha256:)?[0-9a-f]{64}',image))
    log=Path('audit/aevp.jsonl')
    require(log.stat().st_mode&0o777==0o600)
    offset=log.stat().st_size
    root=sys.stdin.buffer.read().strip().decode()
    require('root' in api('auth/token/lookup-self',root)['data']['policies'])
    mounts=api('sys/mounts',root)['data']
    auth=api('sys/auth',root)['data']
    name='aevp-probe-reader'
    policy=(HERE/'read.hcl').read_text()
    require('aevp-probe/' not in mounts and 'aevp-probe/' not in auth)
    api('sys/policies/acl/'+name,root,expected=(404,))
    api('sys/mounts/aevp-probe',root,{'type':'kv','options':{'version':'2'}})
    api('sys/auth/aevp-probe',root,{'type':'approle'})
    api('sys/policies/acl/'+name,root,{'policy':policy})
    api(ROLE,root,dict(bind_secret_id=True,secret_id_num_uses=1,secret_id_ttl=90,
        token_num_uses=1,token_ttl=60,token_max_ttl=60,token_no_default_policy=True,token_policies=[name]))
    role=api(ROLE,root)['data']
    require(role['token_no_default_policy'] and role['token_num_uses']==role['secret_id_num_uses']==1
            and role['token_policies']==[name] and role['secret_id_ttl']==90 and role['token_ttl']==60)
    roleid=api(ROLE+'/role-id',root)['data']['role_id']
    sample=secrets.token_hex(32)
    api(ITEM,root,{'options':{'cas':0},'data':{'sample':sample}})
    print('configured',flush=True)
    def ticket():
        return dict(role_id=roleid,secret_id=api(ROLE+'/secret-id',root,{})['data']['secret_id'])
    for path,body in [('aevp-probe/data/south/probe',None),('sys/audit',None),(ITEM,{'options':{'cas':0},'data':{'sample':'denied'}})]:
        tok=api(LOGIN,body=ticket())['auth']['client_token']
        api(path,tok,body,(403,))
    print('denials',flush=True)
    grant=ticket()
    tok=api(LOGIN,body=grant)['auth']['client_token']
    api('auth/token/revoke',root,{'token':tok})
    api(ITEM,tok,expected=(403,))
    print('revocation',flush=True)
    grant=ticket()
    token,used=execute(grant,image)
    require(used==sample)
    with log.open('rb') as f:
        f.seek(offset)
        raw=f.read()
    require(all(x.encode() not in raw for x in (root,token,tok,sample,grant['secret_id'])))
    rows=[json.loads(line) for line in raw.splitlines()]
    require(any(row['type']=='response' and row['request']['path']==ITEM and not row.get('error') for row in rows))
    (HERE/'image').write_text(image)
    print('EE audit PASS',flush=True)
try:
    setup()
except Exception as exc:
    print(str(exc) if type(exc)==RuntimeError else type(exc).__name__,flush=True)
    sys.exit(1)
