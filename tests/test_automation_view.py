import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock
from types import SimpleNamespace
import sys
sys.path[:0]=[str(Path(d).resolve()) for d in ("backend","persistence",".")]
from automation_lab import checkpoint,dispatch,state,history,save,Conflict,operations,params
import deploy_plan
import planning


class TestAutomation(unittest.TestCase):
    def test_reject_foreign_checkpoint(self):
        r=dict(id='1',target='public-lab',domain='public',provider='Local',revision='a',plan='b',snapshots=[])
        data=state(r,0)
        for k in ['target','domain','provider','plan','source','run','completed']:
            with self.assertRaises(Conflict):
                checkpoint(r,0,dict(data,**{k:'other'}))
        checkpoint(r,0,data)
        with self.assertRaises(Conflict):
            checkpoint(r,0,data)
        with TemporaryDirectory() as tmp:
            save(Path(tmp),r)
            self.assertEqual(history(Path(tmp))[0],r)

    def test_forbidden_provider(self):
        run=Mock()
        with self.assertRaises(Conflict):
            dispatch(None,dict(route=dict(executor='external')),None,None,None,None,None,run)
        run.assert_not_called()

    def test_pipeline_choices(self):
        import pipeline_fields as pf
        for private, target in enumerate(deploy_plan.capabilities()['defaults'][:2]):
            target['version']='4.20.50'
            plan=deploy_plan.compile_plan(dict(hubMode='isolated',clusters=[target]))
            store=SimpleNamespace(describe=lambda s:dict(slot=s,state='Active'))
            inventory=json.loads(Path('fixtures/inventory.json').read_text())
            item,=planning.calculate(plan,inventory,store)['deployment']['items']
            fields={f['key']:target[f['key']] for f in pf.schema(private)}
            for bad in [dict(zone=True),dict(extra_vars={}),dict(disk=False,verify=1),
                        dict(region='cn-hangzhou' if private else 'apsara-lab'),
                        dict(method='Assisted' if private else 'shell')]:
                with self.assertRaises(ValueError):
                    pf.project(item,dict(fields,**bad))
            result=pf.project(item,dict(fields,method='Agent-based',zone=2,rep=3,verify=1))
            self.assertEqual(result['worker_zone_count'],2)
            self.assertEqual(item['workers'],6)
            jobs=[n['playbook'].split('/')[-1] for n in operations(item)]
            self.assertIn('13-csi-smoke.yml',jobs)
            self.assertIn('site-apsara.yml' if private else '07-install-cluster-agent.yml',jobs)
            self.assertNotIn('01-prepare-iso.yml',jobs)

    def test_protocol_boundary(self):
        import check_protocol as protocol
        s=dict(target='public-lab',domain='public',completed=5,provider='Local',simulation=True)
        op=dict(identifier='s5-00',stage=5,playbook='ansible/playbooks/platform-health.yml',variables={})
        v=dict(simulation=True,target='public-lab',domain='public',stage=5,workers=2,fault=False,
               pipeline_inputs=dict(cluster_name='public-lab',workers=2),operations=[op],
               state_before=s,state_after=dict(s,completed=6))
        packet=protocol.envelope(v)
        protocol.verify(packet)
        with self.assertRaises(ValueError):
            protocol.verify(dict(packet,signature='0'*64))
        for change in [dict(simulation=False),dict(workers=True),dict(command='id'),
                       dict(state_after=dict(s,completed=6,target='other')),
                       dict(operations=[dict(op,playbook='ansible/playbooks/99-teardown.yml')]),
                       dict(pipeline_inputs=dict(region='{{ name }}'))]:
            with self.assertRaises(ValueError):
                protocol.verify(protocol.envelope(dict(v,**change)))

    def test_immutable_copy(self):
        from maintenance_lab import branch,digest
        data=dict(target='public-lab',worker_target=2,ccm=True)
        sha=digest(data)
        record=dict(target=data['target'],owner=digest('me'),id='abc',snapshots=[dict(data=data,sha=sha)])
        body=dict(action='save',source='abc',index=0,sha=sha,replicas=4,ccm=False,
                  book='platform-worker-client',option='renew')
        with TemporaryDirectory() as path:
            def submit(actor='me',**override):
                branch(dict(body,**override),[record],actor,{},Path(path),save)
            for change in [dict(actor='other'),dict(sha=''),dict(action='check')]:
                with self.assertRaises(Conflict):
                    submit(**change)
            for change in [dict(replicas=0),dict(option='destroy'),dict(target='other')]:
                with self.assertRaises(ValueError):
                    submit(**change)
            submit()
            copy=history(Path(path))[0]
            self.assertEqual(copy['variables'],dict(worker_client_action='renew'))
            self.assertEqual(copy['data']['worker_target'],4)
            self.assertEqual(digest(data),sha)

    def test_compiler_projection(self):
        wizard=deploy_plan.capabilities()['defaults'][:2]
        for t in wizard:
            t['version']='4.20.50'
        plan=deploy_plan.compile_plan(dict(hubMode='isolated',clusters=wizard))
        store=SimpleNamespace(describe=lambda s:dict(slot=s,state='Active'))
        inventory=json.loads(Path('fixtures/inventory.json').read_text())
        for item in planning.calculate(plan,inventory,store)['deployment']['items']:
            self.assertEqual({n['stage'] for n in operations(item)},set(range(6)))
            item['route']['credential']='not-for-display'
            self.assertNotIn('not-for-display',json.dumps(params(item)))
            item['stages'][0].append('99-teardown')
            with self.assertRaises(ValueError):
                operations(item)


if __name__=='__main__':
    unittest.main()
