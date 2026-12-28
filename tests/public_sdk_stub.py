"""Run only inside network-none preview EE. Intercept before any SDK transport."""
import os
import time
import adapter
from unittest.mock import patch
from alibabacloud_tea_openapi.client import Client

calls = []
def respond(client, params, request, runtime):
    calls.append(params.action)
    kind = next((k for k,v in adapter.SERVICES.items() if v[2]==params.action),'STS')
    if kind!='STS':
        assert request.query['RegionId']==adapter.REGION
    page=int(request.query.get('PageNumber',1))
    return {'statusCode':200,'body':adapter.call(dict(mode='fixture',scenario='normal'),cred,kind,page)}

cred=dict(owner='demo',arn='demo-read',expires=int(time.time())+600,id='dummy',secret='dummy',sts='dummy')
with patch.dict(os.environ, WLC_READ_ENABLED='yes'), patch.object(adapter,'credential',return_value=cred), patch.object(Client,'call_api',respond):
    result=adapter.inspect(dict(mode='live',version=1,op='sync'),'inventory')
    assert result['status']=='ok', (result['status'], calls)
    assert calls==['GetCallerIdentity','DescribeInstances','DescribeInstances','DescribeVpcs','DescribeVSwitches','DescribeLoadBalancers']
    print('SDK stub passed')
