import ssl,socket,socketserver,json,sys,time
from pathlib import Path

def context(server):
    ctx=ssl.create_default_context(ssl.Purpose.CLIENT_AUTH if server else ssl.Purpose.SERVER_AUTH,cafile='/tmp/ca')
    ctx.minimum_version=ssl.TLSVersion.TLSv1_3
    ctx.verify_mode=ssl.CERT_REQUIRED
    ctx.load_cert_chain('/tmp/cert','/tmp/key')
    return ctx

class Gateway(socketserver.TCPServer):
    allow_reuse_address=True
    def get_request(self):
        conn,addr=super().get_request()
        conn.settimeout(4)
        return self.ctx.wrap_socket(conn,server_side=True),addr

class ClientRequest(socketserver.StreamRequestHandler):
    def handle(self):
        try:
            role,req=json.loads(self.rfile.readline(4096))
            if role not in ('engineer','reviewer') or req['op'] not in ('status','probe','seal'):
                raise PermissionError
            with socket.socket(socket.AF_UNIX) as c:
                c.settimeout(8)
                c.connect('/tmp/test.sock')
                c.sendall(json.dumps([role,req]).encode()+b'\n')
                self.wfile.write(c.makefile('rb').readline(4096))
        except Exception:
            self.wfile.write(b'{"error":"denied"}\n')

if __name__=='__main__':
    if sys.argv[1]=='server':
        while not Path('/tmp/key').exists():
            time.sleep(.25)
        with Gateway(('0.0.0.0',9443),ClientRequest) as gateway:
            gateway.ctx=context(True)
            gateway.serve_forever()
    else:
        with socket.create_connection(('aevp-bao-synthetic',9443),timeout=7) as conn:
            with context(False).wrap_socket(conn,server_hostname='security') as tls:
                tls.sendall(sys.stdin.buffer.readline(4096))
                sys.stdout.buffer.write(tls.makefile('rb').readline(4096))
