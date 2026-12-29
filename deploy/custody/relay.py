"""Isolated socket listener. The private backend speaks one line per request over pipes."""
import os,socket,sys,struct
path='/ipc/desk.sock'
os.umask(0o077)
if os.path.lexists(path):
    os.unlink(path)
with socket.socket(socket.AF_UNIX) as listener:
    listener.bind(path)
    listener.listen(8)
    print('ready',flush=True)
    while True:
        client,_=listener.accept()
        with client:
            client.settimeout(4)
            try:
                if struct.unpack('3i',client.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))[1]!=1001:
                    continue
                with client.makefile('rb') as stream:
                    line=stream.readline(1025)
                if len(line)>1024 or not line.endswith(b'\n'):
                    continue
                sys.stdout.buffer.write(line)
                sys.stdout.buffer.flush()
                reply=sys.stdin.buffer.readline(8192)
                if not reply.endswith(b'\n'):
                    sys.exit(1)
                client.sendall(reply)
            except OSError:
                continue
