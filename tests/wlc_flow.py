"""Local synthetic test with disposable TLS OpenBao and PostgreSQL."""
import os, sys, json, base64, hashlib, ssl, http.client, time
from pathlib import Path
from types import SimpleNamespace
from functools import partial
from unittest.mock import patch
import psycopg
from cryptography.hazmat.primitives import serialization
from playwright.sync_api import sync_playwright
sys.path[:0]=["backend","persistence"]
import public_gateway as g
from public_read import sealed, grants, adapter

root=Path(sys.argv[1])
port=int(sys.argv[2])
def connect(*args):
    return psycopg.connect(host="127.0.0.1",port=int(sys.argv[3]),user="postgres",password=(root/"pg").read_text().strip(),dbname="postgres")
g.connect=connect
space=SimpleNamespace(account="north",database="lab",folder=root)
with connect() as db:
    for m in ("025","026"):
        db.execute(Path(f"persistence/migrations/{m}.sql").read_text())
    for table in [*g.maintenance.BUSY,"installation_attempts","site_usage"]:
        db.execute(f"CREATE TABLE {table} (phase text,state text,reservation text,released timestamp)")
def api(path,body=None):
    ctx=ssl.create_default_context(cafile=str(root/"ca.pem"))
    c=http.client.HTTPSConnection("127.0.0.1",port,context=ctx)
    c.request("GET" if body is None else "POST","/v1/"+path,json.dumps(body) if body is not None else None,{"X-Vault-Token":"synthetic-lab"})
    r=c.getresponse()
    assert r.status in (200,204),(path,r.status)
    return json.loads(r.read() or b'{}')
api("sys/mounts/wlc",{"type":"kv","options":{"version":"2"}})
api("sys/mounts/transit",{"type":"transit"})
api("transit/keys/wlc",{"type":"rsa-3072"})
pub=api("transit/keys/wlc")["data"]["keys"]["1"]["public_key"]
der=serialization.load_pem_public_key(pub.encode()).public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
(root/"public.der").write_bytes(der)
sealed.ROOT=root
os.environ.update(WLC_SPKI_SHA256=hashlib.sha256(der).hexdigest(),AEVP_WLC_BAO="yes",AEVP_WLC_READ="yes",
 WLC_BAO="yes",WLC_READ_ENABLED="yes",WLC_AK_ENABLED="yes",WLC_AK_OWNER="demo",WLC_AK_ARN="acs:ram::demo:user/test")
def issue(name,ttl=300):
    token=api("auth/token/create",{"policies":[name],"no_default_policy":True,"ttl":f"{ttl}s"})["auth"]["client_token"]
    folder=root/name
    folder.mkdir(exist_ok=True)
    (folder/"ca.pem").write_bytes((root/"ca.pem").read_bytes())
    (folder/"new").write_text(token)
    (folder/"new").replace(folder/"token")
    return token
def client(name):
    return partial(sealed.call,root=root/name,host="127.0.0.1",port=port)
for name in ("writer","reader","cleaner"):
    api("sys/policies/acl/"+name,{"policy":Path(f"backend/public_read/{name}.hcl").read_text()})
    issue(name)
writer,reader,cleaner=map(client,("writer","reader","cleaner"))
sealed.call=writer
def denied(fn):
    try: fn()
    except (PermissionError,ValueError,g.Conflict):return
    raise AssertionError("expected denial")
def state():
    with connect() as db:return g.load(db,"live")
def act(role,op,**kw):
    g.handle(space,role,role,dict(mode="live",rev=state()["rev"],op=op,**kw))
def fake(req,cred,kind,page=1):
    assert cred["secret"]=="synthetic-secret"
    if kind=="STS":return {"AccountId":"demo","Arn":"acs:ram::demo:user/test"}
    _,_,_,outer,inner,k=adapter.SERVICES[kind]
    return {"TotalCount":2,outer:{inner:[adapter.sample(kind,k,i) for i in range(2)]}}
adapter.call=fake
import socket, threading
sock=socket.socket(socket.AF_UNIX)
sock.bind(str(root/"grant.sock"))
sock.listen()
threading.Thread(target=grants.serve,args=(sock,state,reader,os.getuid()),daemon=True).start()
seen=[]
def probe(mode,op,version,scenario,slot,auth,ref,task):
    req=dict(mode=mode,op=op,version=version,scenario=scenario,slot=slot,auth=auth,ref=ref,task=task)
    seen.append(req)
    denied(lambda: grants.obtain(dict(req,task="bad"),state,reader))
    denied(lambda: grants.obtain(dict(req,op="delete"),state,reader))
    import subprocess
    stage=root/"ee"
    stage.mkdir(exist_ok=True)
    for file in ("sealed.py","adapter.py","service.py","inspect.yml"):
        src=Path("backend/public_read",file).read_text()
        if file=="adapter.py":
            import inspect
            src=src[:src.index("def call(")]+inspect.getsource(fake).replace("def fake(","def call(").replace("adapter.","")+src[src.index("def inspect("):]
        (stage/file).write_text(src.replace('Path("/run/wlc")','Path("/tmp")'))
    (stage/"bridge.py").write_text(Path("tests/wlc_ee_bridge.py").read_text())
    cmd=["podman","run","--rm","--network","none","--read-only","--cap-drop","all","--pull","never","--tmpfs","/tmp:rw,mode=1777","-i","-v",f"{stage}:/work:ro","-w","/work"]
    for key in ("WLC_BAO","WLC_READ_ENABLED","WLC_AK_ENABLED","WLC_AK_OWNER","WLC_AK_ARN"):
        cmd+=["-e",key]
    cmd+=["-e","READ_MODE=live","--entrypoint","/opt/ee/bin/python",os.environ.get("WLC_TEST_IMAGE","localhost/wlc-read:preview"),"bridge.py"]
    with subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE) as child:
        child.stdin.write(json.dumps(req).encode()+b"\n")
        child.stdin.flush()
        for _ in range(3):
            line=json.loads(child.stdout.readline())
            if "result" in line:
                assert child.wait(timeout=10)==0
                return line["result"]
            assert line==req
            child.stdin.write(json.dumps(sealed.from_broker(line)).encode()+b"\n")
            child.stdin.flush()
        raise AssertionError
g.probe=probe
out=Path(".ansible/screens")
out.mkdir(exist_ok=True)
def snapshot():
    with connect() as db:return g.snapshot(db)
def refresh(p,r):
    p.evaluate("(arg)=>{window.model={role:arg[0],planning:{publicRead:arg[1]}};render()}",[r,snapshot()])
with sync_playwright() as pw:
    browser=pw.chromium.launch(channel="chrome")
    def page(r):
        p=browser.new_page(viewport={"width":1200,"height":1220})
        p.set_default_timeout(35000)
        p.on("dialog",lambda d:d.accept())
        p.on("pageerror",lambda e:print("JS",e.message[:80]))
        def respond(route):
            if route.request.url=="http://localhost/":
                return route.fulfill(content_type="text/html",body='<meta charset="utf-8"><body style="padding:24px"><h3>AEVP　 /　 隔离验证 · 合成数据</h3><main id="view"></main>')
            assert route.request.url=="http://localhost/api/v1/wlc-envelope" and r=="reviewer"
            data=route.request.post_data_json
            if not data:return route.fulfill(json=sealed.public())
            assert "synthetic-secret" not in route.request.post_data
            g.handle(space,r,r,dict(mode="live",op="bind",auth="ak",slot=data["slot"],rev=data["rev"]),envelope=(data["ref"],data["box"]))
            route.fulfill(json={"bound":True})
        p.route("**/*",respond)
        p.goto("http://localhost/")
        p.add_style_tag(path="src/theme.css")
        p.add_style_tag(path="backend/console.css")
        p.add_script_tag(path="backend/cloud.js")
        def command(a=None):
            if a:
                g.handle(space,r,r,a)
                g.cycle(space,"live")
            return snapshot()
        p.expose_function("command",command)
        p.evaluate("""() => {
          readMode='live';window.esc=String;window.key='synthetic';window.$=id=>document.getElementById(id)
          window.render=()=>{$('view').innerHTML=readPanel()}
          window.notify=()=>{throw Error('failed')}
          window.request=async (action,args)=>{model.planning.publicRead=await command(args||null);render()}
          document.onclick=e=>{if(e.target.dataset.cloud)cloudClick(e.target)}
        }""")
        refresh(p,r)
        return p
    e=page("engineer")
    r=page("reviewer")
    def click(p,op):
        p.locator('[data-value="'+op+'"]').first.click()
    def bind():
        refresh(r,"reviewer")
        r.locator('[value=ak]').check()
        click(r,"bind")
        r.locator("dialog").wait_for()
        r.screenshot(path=out/"entry.png")
        r.locator("dialog input").nth(0).fill("synthetic-id")
        r.locator("dialog input").nth(1).fill("synthetic-secret")
        r.locator("dialog input").last.check()
        r.locator("dialog button").last.click()
        r.locator("dialog").wait_for(state="detached")
        assert state()["stage"]=="bound"
    bind()
    denied(lambda:act("engineer","approve"))
    denied(lambda:act("reviewer","sync"))
    denied(lambda:act("engineer","sync"))
    refresh(e,"engineer")
    click(e,"check")
    e.locator('[data-value=submit]').wait_for()
    click(e,"submit")
    e.get_by_text("已提交申请",exact=False).first.wait_for()
    refresh(r,"reviewer")
    r.screenshot(path=out/"approval.png")
    click(r,"approve")
    r.get_by_text("同步已获批").first.wait_for()
    refresh(e,"engineer")
    click(e,"sync")
    e.get_by_text("最近同步",exact=False).first.wait_for()
    e.screenshot(path=out/"inventory.png")
    assert state()["counts"]==dict.fromkeys(adapter.SERVICES,2)
    denied(lambda: grants.obtain(seen[-1],state,reader))
    path=sealed.location("primary",1,state()["ref"])
    denied(lambda:writer("GET",path))
    denied(lambda:reader("DELETE",path.replace("/data/","/metadata/")))
    denied(lambda:writer("POST","transit/decrypt/wlc",{"ciphertext":reader("GET",path)["data"]["box"]}))
    denied(lambda:cleaner("GET",path))
    try:
        http.client.HTTPSConnection("127.0.0.1",port,context=ssl.create_default_context(),timeout=3).connect()
    except ssl.SSLCertVerificationError:pass
    else:raise AssertionError("untrusted TLS accepted")
    old=issue("reader")
    (root/"old").mkdir()
    (root/"old/token").write_text(old)
    (root/"old/ca.pem").write_bytes((root/"ca.pem").read_bytes())
    reader("GET",path)
    issue("reader")
    api("auth/token/revoke",{"token":old})
    reader("GET",path)
    denied(lambda:client("old")("GET",path))
    issue("reader",2)
    time.sleep(3)
    denied(lambda:reader("GET",path))
    issue("reader")
    refresh(r,"reviewer")
    click(r,"revoke")
    r.get_by_text("未授权",exact=True).first.wait_for()
    with connect() as db:grants.cleanup(db,cleaner)
    denied(lambda:reader("GET",path))
    bind()
    with connect() as db:
        db.execute("update public_reads set state=jsonb_set(state,'{deadline}','1')")
    g.cycle(space,"live")
    assert state()["stage"]=="off"
    for table in ("public_reads","public_read_events"):
        with connect() as db:
            assert "synthetic-secret" not in str(db.execute("select * from "+table).fetchall())
    with connect() as db:grants.cleanup(db,cleaner)
    assert not state()["garbage"]
    browser.close()
print("passed TLS, approval, job broker, rotation, expiry, revoke and cleanup")
