"""Exercise the systemd adapter without a Podman socket."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import sys
import unittest
from unittest.mock import patch, call

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lite"))
import manager


class Lifecycle(unittest.TestCase):
    def setUp(self):
        self.pod = "a" * 64
        self.name = "aevp-n-0123456789ab"
        self.ids = {role: str(n)*64 for n, role in enumerate(("portal","engine","ee","pg16"))}
        self.rows = [dict(Id=cid, Name=self.name+"-"+role) for role,cid in self.ids.items()]
        self.rows.append(dict(Id="b"*64, Name="infra"))
        self.data = dict(Id=self.pod, Name=self.name, Containers=self.rows, InfraContainerID="b"*64)

    def test_identity(self):
        self.assertEqual(manager.members(self.data,self.name,self.pod),self.ids)
        for change in (dict(Name="aevp-lite"), dict(Id="c"*64), dict(Containers=self.rows[:-1]),
                       dict(Containers=self.rows+[self.rows[0]]), dict(InfraContainerID="c"*64)):
            with self.assertRaises(ValueError):
                manager.members(dict(self.data,**change),self.name,self.pod)
        self.rows[1]["Id"] = self.rows[0]["Id"]
        with self.assertRaises(ValueError):
            manager.members(self.data,self.name,self.pod)

    def test_shutdown(self):
        for exit_code, oom in ((0,False),(137,False),(0,True)):
            def state(cid, expected):
                self.assertEqual(expected,self.pod)
                if cid not in seen:
                    seen.add(cid)
                    return dict(Running=True)
                return dict(Running=False, Status="exited", ExitCode=exit_code, OOMKilled=oom)
            seen = set()
            with patch.object(manager,"state",state), patch.object(manager,"podman") as podman, redirect_stdout(StringIO()):
                if exit_code or oom:
                    with self.assertRaises(RuntimeError):
                        manager.stop(self.ids,self.pod)
                else:
                    manager.stop(self.ids,self.pod)
                self.assertEqual(podman.call_args_list,
                    [call("stop","--time","110",cid,timeout=125) for cid in self.ids.values()]
                    + [call("pod","stop","--time","10",self.pod)])


if __name__ == "__main__":
    unittest.main()
