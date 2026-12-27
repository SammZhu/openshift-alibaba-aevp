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
