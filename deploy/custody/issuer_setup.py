"""Provision a separate expiring AppRole. No management token persisted."""
from probe_agent import api,require,HERE,ROLE
import os,sys,json
NAME='aevp-task-issuer'
PATH='auth/aevp-probe/role/issuer'
def provision(root,call=api):
    policy=(HERE/'issuer.hcl').read_text()
    call('sys/policies/acl/'+NAME,root,expected=(404,))
    call(PATH,root,expected=(404,))
    call('sys/policies/acl/'+NAME,root,{'policy':policy})
    call(PATH,root,dict(bind_secret_id=True,secret_id_num_uses=0,secret_id_ttl=2592000,
        token_num_uses=1,token_ttl=60,token_max_ttl=60,token_no_default_policy=True,token_policies=[NAME]))
    d=call(PATH,root)['data']
    require(d['token_policies']==[NAME] and d['token_no_default_policy'] and d['token_num_uses']==1 and d['secret_id_ttl']==2592000)
    return dict(role_id=call(PATH+'/role-id',root)['data']['role_id'],
                secret_id=call(PATH+'/secret-id',root,{})['data']['secret_id'],
                target=call(ROLE+'/role-id',root)['data']['role_id'])

if __name__=='__main__':
    os.umask(0o077)
    path=HERE/'issuer.private'
    require(not path.exists())
    root=sys.stdin.buffer.read().strip().decode()
    material=provision(root)
    del root
    with path.open('x') as f:
        json.dump(material,f)
        f.flush()
        os.fsync(f.fileno())
    print('issuer configured')
