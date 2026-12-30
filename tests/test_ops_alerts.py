import sys, unittest, tempfile
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
import ops_alerts as m


class Alerts(unittest.TestCase):
    def test_container_alarm_gap_and_recovery(self):
        s=m.fresh()
        def sample(t,count):
            data=dict(at=t,count=count,rows=[dict(faults=['engine']*count)])
            with patch.object(m,'read',return_value=data):
                m.runtime_tick(s,t)
        for t in [100,115,130]:
            sample(t,1)
        self.assertTrue(s['active']['7']['fired'])
        with patch.object(m,'read',return_value=None):
            m.runtime_tick(s,190)
        self.assertTrue(s['runtime']['stale'])
        self.assertIn('7',s['active'])
        for t in [205,220,235]:
            sample(t,0)
        self.assertFalse(s['active'])
        self.assertIn('已恢复',s['notices'][0]['msg'])

    def test_all(self):
        for i,q in enumerate(m.DEFAULT):
            s=m.fresh()
            for mode in [0,1,2,4,3]:
                m.action(s,dict(op='step',i=i,mode=mode),True)
            self.assertEqual(len(s['notices']),1)
            self.assertFalse(s['active'])
            self.assertEqual(s['serial'],1)
            self.assertEqual(len({n['id'] for n in s['notices']}),1)

    def test_read_and_remove(self):
        s=m.fresh()
        for t in [100,115,130]:
            m.feed(s,3,2,t)
        ref=dict(id=1,t=130)
        with self.assertRaises(ValueError):
            m.action(s,dict(op='dismiss',**ref),False)
        m.action(s,dict(op='read-one',**ref),False)
        m.action(s,dict(op='dismiss',**ref),False)
        self.assertFalse(s['notices'])
        self.assertFalse(s['active']['3'].get('ack'))
        self.assertTrue(s['logs'])

    def test_durations(self):
        s=m.fresh()
        for t,v in [(100,2),(115,2),(130,2),(145,0),(160,1),(175,0),(190,0),(205,0)]:
            m.feed(s,3,v,t)
        self.assertEqual([n['t'] for n in s['notices']],[205])
        self.assertFalse(s['active'])
        m.feed(s,3,1,300)
        m.feed(s,3,2,400)
        self.assertEqual(s['active']['3']['phase'],'待确认')

    def test_scopes(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(m,'PATH',Path(temp)/'test.json'):
            for i,mode in enumerate([0,1,2,3]):
                m.process(dict(scope='drill',op='step',mode=mode,revision=i))
            self.assertEqual(len(m.process()['drill']['notices']),1)
            self.assertFalse(m.process()['live']['notices'])
            with self.assertRaises(ValueError):
                m.process(dict(scope='live',op='step',mode=0,revision=0))

    def test_suppress(self):
        for p in [dict(op='quiet',enable=True),dict(op='window',params=[-1,0,30])]:
            s=m.fresh()
            m.action(s,p,True)
            for mode in [0,1,2,3]:
                m.action(s,dict(op='step',mode=mode),True)
            self.assertFalse(s['notices'])
            self.assertEqual(sum(x['type']=='通知抑制' for x in s['logs']),2)


if __name__=='__main__':
    unittest.main()
