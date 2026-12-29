from desk import Desk,Handler,HTTPServer,run
import json,time,threading

class Wizard(Desk):
    def request(self,token,req):
        if req['op'] in ('login','logout'):
            return super().request(token,req)
        seat,end=self.sessions[token]
        if time.monotonic()>=end:
            raise PermissionError
        req['seat']=seat
        return json.loads(run('aevp-broker-test',['/opt/read/first.py'],json.dumps(req).encode()))

def start(root,seeds):
    server=HTTPServer(('127.0.0.1',49189),Handler)
    server.desk=Wizard(root,seeds)
    server.wizard=True
    threading.Thread(target=server.serve_forever,daemon=True).start()
    return server
