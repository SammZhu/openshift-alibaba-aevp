"""Single operation per request. No generic host command or socket."""
import json
import sys
import time
from pathlib import Path

root=Path('/bridge')
tmp=root/'sending'
tmp.write_text(json.dumps(sys.argv[1:]))
tmp.replace(root/'request')
deadline=time.monotonic()+900
reply=root/'reply'
while not reply.exists():
    if time.monotonic()>deadline:
        raise SystemExit('probe timeout')
    time.sleep(.1)
result=json.loads(reply.read_text())
reply.unlink()
if 'error' in result:
    raise SystemExit(result['error'])
print(json.dumps(result['value']))
