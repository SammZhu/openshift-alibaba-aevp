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

# Test a synthetic file without mounting any host credentials.
import json
import tempfile
from pathlib import Path

with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, WLC_READ_ENABLED='yes',
        WLC_AK_ENABLED='yes', WLC_AK_OWNER='demo', WLC_AK_ARN='acs:ram::demo:user/sample'):
    path=Path(folder)/'ref'
    path.write_text(json.dumps(dict(version=2, region=adapter.REGION, expires=int(time.time())+600,
                                    id='dummy',secret='dummy')))
    path.chmod(0o600)
    req=dict(mode='live',auth='ak',slot='primary',version=2,op='sync')
    def direct(client, params, request, runtime):
        if params.action=='GetCallerIdentity':
            return {'statusCode':200,'body':dict(AccountId='demo',Arn=os.environ['WLC_AK_ARN'])}
        return respond(client,params,request,runtime)
    with patch.object(adapter,'Path',return_value=path),patch.object(Client,'call_api',direct):
        assert 'sts' not in adapter.credential(req)
        result=adapter.inspect(req,'inventory')
        assert result['status']=='ok' and result['auth']=='ak' and 'dummy' not in json.dumps(result)
        for invalid in [dict(req,version=1),dict(req,auth='sts')]:
            assert adapter.inspect(invalid,'inventory')['status']=='failed'
        path.chmod(0o644)
        assert adapter.inspect(req,'inventory')['status']=='failed'
        path.chmod(0o600)
        os.environ['WLC_AK_ENABLED']='no'
        assert adapter.inspect(req,'inventory')['status']=='failed'
    print('Direct AK offline stub and rejection tests passed')
