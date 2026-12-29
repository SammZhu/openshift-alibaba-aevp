"""Isolated pipe transport for Mac Podman. Do not put real data here."""
import socket,threading,os,json,sys
import service
os.umask(0o077)
s=socket.socket(socket.AF_UNIX)
s.bind("/tmp/grant.sock")
s.listen()
def bridge():
    while True:
        c,_=s.accept()
        with c:
            print(c.makefile("rb").readline(512).decode().strip(),flush=True)
            c.sendall(sys.stdin.buffer.readline(2048))
request=json.loads(sys.stdin.buffer.readline())
threading.Thread(target=bridge,daemon=True).start()
print(json.dumps({"result":service.run(request)}),flush=True)
