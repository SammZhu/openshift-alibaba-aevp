"""Deterministic time and transport faults. No tenant credentials or cloud access."""
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"backend"))
import install_transport as transport
from repository import Conflict
from secret_store import StageBroker,SyntheticGateway


def rejected(fn):
    try:
        fn()
    except (ValueError,Conflict,TimeoutError):
        return
    raise AssertionError("operation unexpectedly admitted")


def lease_faults():
    account="north"
    binding=dict(slot="public-lab/lab",reference="fixture://north/public-lab/lab/v2",state="Active",version=2)
    gateway=SyntheticGateway(account,[binding])
    broker=StageBroker(gateway,account,binding,"b"*64)
    now=1000
    allowed=True

    def guard():
        if not allowed:
            raise Conflict()

    with tempfile.TemporaryDirectory() as tmp,patch("time.time",side_effect=lambda:now):
        lease=transport.Lease(broker,binding,"b"*64,1,guard)
        file=Path(tmp)/"lease"
        lease.publish(file)
        rotations=[]
        lease.on_rotate=lambda:rotations.append(now)
        for _ in range(12):
            old=lease.reply
            now+=95
            lease.check()
            assert file.read_text()==lease.reply["token"]!=old["token"]
            assert file.stat().st_mode & 0o777==0o600
            assert not broker.active(old["id"]) and len(gateway.tokens)==1
        assert len(rotations)==12
        allowed=False
        rejected(lease.check)
        lease.close()
        assert not gateway.tokens
        allowed=True
        lease=transport.Lease(broker,binding,"b"*64,1,guard)
        now+=100
        gateway.revoke(lease.reply["id"])
        rejected(lease.check)
        lease.close()
        assert not gateway.tokens
        lease=transport.Lease(broker,binding,"b"*64,1,guard)
        now+=100
        issue=broker.issue
        def wrong(request):
            return dict(issue(request),audience="0"*64)
        with patch.object(broker,"issue",wrong):
            rejected(lease.check)
        lease.close()
        assert not gateway.tokens
        lease=transport.Lease(broker,binding,"b"*64,1,guard)
        now+=121
        rejected(lease.check)
        lease.close()
        assert not gateway.tokens


def workflow_faults():
    class Grant:
        request=dict(stage=0)
        def check(self):
            pass

    for mode in ("lost","duplicate","truncated","wrong","poll","cancel","lost-cancel"):
        calls=[]
        events=[]
        class Receiver(transport.LabController):
            def call(self,path,body=None):
                calls.append(path)
                result=super().call(path,body)
                if path.endswith("launch/"):
                    if mode in ("cancel","lost-cancel"):
                        self.job["status"]="running"
                    elif mode!="poll":
                        raise ConnectionResetError()
                if path.endswith("cancel/") and mode=="lost-cancel":
                    raise ConnectionResetError()
                if path.startswith("workflow_jobs/") and mode=="poll" and calls.count(path)==1:
                    raise TimeoutError()
                if "page_size" in path:
                    if mode=="duplicate":
                        result.update(count=2,results=[self.job,self.job])
                    if mode=="truncated":
                        result.update(next="/ignored")
                    if mode=="wrong":
                        result["results"][0]["inventory"]=10
                return result
        client=Receiver(41,Grant())
        def run():
            client.run("d"*64,0,"e"*64,lambda *e:events.append(e[0]),
                       lambda:client.job is not None and "cancel" in mode)
        if mode in ("lost","poll"):
            run()
            assert events[-1]=="Succeeded" and "Recovered" in events
        else:
            rejected(run)
            assert ("Cancelled" in events)==("cancel" in mode)
        assert sum(p.endswith("launch/") for p in calls)==1
        assert sum(p.endswith("cancel/") for p in calls)==int("cancel" in mode)


if __name__=="__main__":
    {"leases":lease_faults,"workflows":workflow_faults}[sys.argv[1]]()
    print("PASS",sys.argv[1])
