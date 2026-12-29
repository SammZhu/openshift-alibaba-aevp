from task_lease import Lease
from linked import serve
from renewal import remaining
from pathlib import Path
import tempfile,time
now=[0]
history=[]
def exchange(op,n):
    if op=='request':
        history.append(n)
    if op=='check' and n:
        return 59
def run(stop):
    for i in range(10800):
        now[0]+=1
        assert not stop()
    return 'Passed'
assert Lease(exchange,lambda:False,lambda:now[0]).execute(run)=='Passed'
assert len(set(history))==373
for delay in (1,61):
    now[0]=0
    def interrupt(stop):
        now[0]=delay
        assert stop()
        return 'Passed'
    assert Lease(exchange,lambda:delay==1 and now[0]>0,lambda:now[0]).execute(interrupt)=='Failed'
seq=iter([['a'*32],[]])
serve(lambda:1,lambda _:1/0,lambda _:next(seq))
with tempfile.NamedTemporaryFile() as f:
    try:
        remaining(Path(f.name),time.time()+31*86400)
    except RuntimeError:
        pass
    else:
        raise AssertionError()
print('PASS 3h simulated, cancellation, expiry')
