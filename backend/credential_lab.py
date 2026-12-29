"""Loopback synthetic exercise only. Never a production key provider."""
import base64
import json
import os
import socket
import socketserver
import subprocess
import sys
from pathlib import Path

def allowed(root):
    return (os.getenv('AEVP_KEY_LAB') == 'synthetic' and root.parent == Path('/tmp')
            and root.name.startswith('aevp-cloud-') and not os.getenv('AEVP_APPLIANCE')
            and not os.getenv('AEVP_WLC_READ'))


def rpc(root, role, body):
    if not allowed(root) or role not in ('engineer', 'reviewer'):
        raise PermissionError
    with socket.socket(socket.AF_UNIX) as conn:
        conn.settimeout(10)
        conn.connect(str(root/'key.sock'))
        conn.sendall(json.dumps([role, body]).encode()+b'\n')
        return json.loads(conn.makefile('rb').readline(4096))


def relay(role, body):
    edge=os.getenv('PROFILE')=='enhanced' and role!='init'
    target,script=('aevp-edge-test','channel') if edge else ('aevp-broker-test','broker')
    result=subprocess.run(['podman','exec','-i',target,'/opt/ee/bin/python',
                           '/opt/read/'+script+'.py','request'],
                          input=json.dumps([role,body]).encode()+b'\n',timeout=9,
                          stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,check=True)
    return json.loads(result.stdout)


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(5)
        try:
            role, body=json.loads(self.rfile.readline(4096))
            out=relay(role,body)
        except Exception:
            out={'error':'denied'}
        self.wfile.write(json.dumps(out).encode()+b'\n')


if __name__=='__main__':
    root=Path(os.environ['PGHOST'])
    if not allowed(root):
        sys.exit(1)
    os.umask(0o077)
    seed=sys.stdin.buffer.read(64)
    if len(seed)!=64 or relay("init",[base64.b64encode(part).decode() for part in (seed[:32],seed[32:])])!={}:
        sys.exit(1)
    del seed
    with socketserver.UnixStreamServer(str(root/'key.sock'),Handler) as server:
        server.serve_forever()
