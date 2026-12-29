"""Lite ciphertext intake only. No decrypt endpoint and no cloud transport."""
from pathlib import Path
from probe_agent import api, require
import base64, hashlib, json, os, re, subprocess
import sealed

def single(role):
    auth=api("auth/aevp-wlc/login",body=json.loads(Path(role,"delivery").read_text()))["auth"]
    require(auth["policies"]==["aevp-wlc-"+role] and auth["lease_duration"]<=60)
    return auth["client_token"]

def process(line):
    payload=json.loads(line)
    der=Path("public.der").read_bytes()
    digest=hashlib.sha256(der).hexdigest()
    require(digest==os.environ["WLC_PIN"])
    if payload=={}:
        return dict(spki=base64.b64encode(der).decode(),fingerprint=digest)
    if set(payload)=={"remove"}:
        import http.client,ssl
        item=payload["remove"]
        path=sealed.location(item["slot"],item["version"],item["ref"]).replace("/data/","/metadata/")
        ctx=ssl.create_default_context(cafile="probe/ca.pem")
        ctx.load_cert_chain("probe/client.pem","probe/client.key")
        c=http.client.HTTPSConnection("127.0.0.1",8200,context=ctx,timeout=5)
        try:
            c.request("DELETE","/v1/"+path,headers={"X-Vault-Token":single("cleaner")})
            require(c.getresponse().status in (204,404))
        finally:
            c.close()
        return {"bound":True}
    require(set(payload)=={"slot","version","ref","box"})
    def send(method,path,body):
        require(method=="POST")
        api(path,single("writer"),body)
    sealed.call=send
    sealed.store(**payload)
    return {"bound":True}

if __name__=="__main__":
    portal=os.environ["AEVP_DESK_PORTAL"]
    label=subprocess.check_output(["podman","inspect",portal,"--format","{{.ProcessLabel}}"],text=True).strip().split(":",3)[3]
    require(re.fullmatch("s0:c[0-9]+,c[0-9]+",label))
    ipc=Path.home()/".local/share/aevp-lite/desk-ipc"
    code=Path("relay.py").read_text().replace("/ipc/desk.sock","/ipc/wlc.sock")
    cmd=["podman","run","--rm","--pull=never","--network=none","--log-driver=none","--read-only","--user=0",
         "--security-opt=no-new-privileges","--cap-drop=all","--security-opt=label=level:"+label,
         "--entrypoint=/opt/venv/bin/python","-i","-v",str(ipc)+":/ipc:rw",os.environ["AEVP_DESK_IMAGE"],"-I","-B","-u","-c",code]
    with subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE) as child:
        require(child.stdout.readline()==b"ready\n")
        subprocess.run(["setfacl","-m","u:"+str(int(os.environ["AEVP_DESK_UID"]))+":rw",str(ipc/"wlc.sock")],check=True)
        for line in child.stdout:
            try:
                response=process(line)
            except Exception:
                response={"error":"denied"}
            child.stdin.write(json.dumps(response).encode()+b"\n")
            child.stdin.flush()
    raise RuntimeError("relay stopped")
