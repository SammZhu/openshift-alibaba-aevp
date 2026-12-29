"""Custodian-side one-shot issuer. Never passes its management token to the agent."""
from probe_agent import api, ROLE, HERE, require
import subprocess, sys, json
root=sys.stdin.buffer.read().strip().decode()
role=api(ROLE,root)['data']
require(role['token_no_default_policy'] and role['token_num_uses']==role['secret_id_num_uses']==1
        and role['token_policies']==['aevp-probe-reader'] and role['secret_id_ttl']==90 and role['token_ttl']==60)
require(api('sys/policies/acl/aevp-probe-reader',root)['data']['policy'].strip()==(HERE/'read.hcl').read_text().strip())
ticket=dict(role_id=api(ROLE+'/role-id',root)['data']['role_id'],
            secret_id=api(ROLE+'/secret-id',root,{})['data']['secret_id'])
del root
p=subprocess.run([sys.executable,'-B',str(HERE/'probe_agent.py')],input=json.dumps(ticket).encode(),
                 capture_output=True,timeout=80,check=True)
require(p.stdout.strip()==b'EE PASS')
print('agent independent PASS')
