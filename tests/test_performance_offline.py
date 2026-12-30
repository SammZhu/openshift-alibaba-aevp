import importlib.util
import sqlite3
from pathlib import Path
import unittest

spec=importlib.util.spec_from_file_location('sampler',Path(__file__).resolve().parents[1]/'ansible/operations/performance.py')
p=importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)

class Metrics(unittest.TestCase):
    def test_rollback_requires_identity_and_safe_exit(self):
        members=[dict(Id=x,Names='demo-'+x) for x in (*p.ROLES,'portal-rollback')]
        pods={'demo':dict(Id='pod1',Status='Degraded',Containers=members)}
        states={x:('running','false','0','no','none') for x in p.ROLES}
        policy={'rollback':{'demo':dict(pod='pod1',containers=['portal-rollback'])}}
        def count(**opts):
            states['portal-rollback']=(opts.get('state','exited'),opts.get('oom','false'),opts.get('code','0'),'no','none')
            return p.runtime_snapshot({'demo':'主实例'},opts.get('policy',policy),pods,states)['count']
        self.assertEqual(count(),0)
        for options in [dict(policy={}),dict(code='137'),dict(oom='true'),dict(state='running')]:
            self.assertGreater(count(**options),0)
        states['ee']=('running','false','0','no','unhealthy')
        self.assertEqual(count(),1)
        members.pop(0)
        self.assertEqual(count(),2)
        with self.assertRaises(ValueError):
            count(policy={'preview':{'demo':{}}})

    def test_trial_is_not_a_blanket_exemption(self):
        pods={'lab':dict(Id='1',Status='Exited',Containers=[dict(Id='c',Names='lab-ee')])}
        policy={'preview':{'lab':dict(pod='1',containers=['c'])}}
        for status,n in [('exited',0),('running',1)]:
            result=p.runtime_snapshot({},policy,pods,{'c':(status,'false','0','no','none')})
            self.assertEqual(bool(result['count']),bool(n))
        self.assertTrue(p.runtime_snapshot({},policy,{}, {})['count'])

    def test_rollup_retention(self):
        db=sqlite3.connect(':memory:')
        p.setup(db)
        t=200*p.DAY
        for step,keep in p.KEEP.items():
            db.execute("insert into series values(?,?,?)",(step,t-keep-1,'{}'))
        for i in range(4):
            p.put(db,dict(t=t+15*i,cpu=i,load=i,wait=0,mem=12,free=44,disk=35,
                          containers=[['main',i,'1GB']],db=[i,0,100,i]),[])
        self.assertEqual(db.execute("select count(*) from series where t<?",(t,)).fetchone()[0],0)
        for step in (60,300,3600):
            a=p.rows(db,step,t,t+60)[0]
            self.assertEqual((a['cpu'],a['peak'],a['count'],a['containers'][0][2]),(1.5,3,4,'1000.0MB'))
        db.close()

    def test_targets(self):
        from tempfile import TemporaryDirectory
        import json
        with TemporaryDirectory() as name:
            root=Path(name)
            pod='aevp-n-'+'1'*12
            (root/'source').write_text(pod)
            ids=['dr-'+k*24 for k in 'abc']
            def write(values):
                (root/'catalog.json').write_text(json.dumps(dict(rows=[dict(batch=x) for x in values])))
            write(ids)
            self.assertEqual(p.read_targets(root), (pod,*ids))
            for bad in [ids[:2],ids[:2]+[ids[0]],ids[:2]+['invalid']]:
                write(bad)
                with self.assertRaises(ValueError):
                    p.read_targets(root)

    def test_cache_batches(self):
        from unittest.mock import patch
        with patch.dict(vars(p),P='aevp-n-'+'1'*12,A='dr-'+'a'*24,B='dr-'+'b'*24,C='dr-'+'c'*24), patch.object(p,'run',return_value='tmpfs 10 3 7 30% /tmp\n10\n0\n30\n') as run:
            sample=p.cache_info()
            self.assertEqual(sample['cacheLabels'],['A','B','C'])
            self.assertEqual(sample['tmp'],[7,10,0,30])
            self.assertIn(p.C+'.zip',run.call_args_list[0].args[-1])
            run.return_value='tmpfs 10 3 7 30% /tmp\n10\n20\n'
            with self.assertRaises(ValueError):
                p.cache_info()

    def test_forecast(self):
        data=[dict(t=d*p.DAY+h*3600-28800,free=44-d*.5) for d in range(7) for h in range(24)]
        self.assertIsNone(p.forecast(data[:120])['rate'])
        self.assertEqual(p.forecast(data)['rate'],.5)
        self.assertEqual(p.forecast([dict(**{'t':s['t'],'free':44}) for s in data])['rate'],0)

if __name__=='__main__':unittest.main()
