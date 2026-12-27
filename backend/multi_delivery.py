"""Tenant-local offline delivery. Only fixed local Git paths, no remote operations."""
import json
import re
import time
from repository import Repository, Conflict, TARGETS

ROLES = {"engineer": {"register","source","propose","advance","fault"},
         "reviewer": {"approve","reject"}, "maintainer": {"propose","advance","fault"}}


def require(value):
    if not value:
        raise ValueError("delivery input")


def allow(role, cell):
    return role == "engineer" or (role == "maintainer" and cell["app"] == "storefront"
                                  and cell["target"] == TARGETS[0])


def source(url, branch):
    require(re.fullmatch(r"https://[A-Za-z0-9.-]+/[A-Za-z0-9_./-]{1,140}",url)
            and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_./-]{0,60}",branch)
            and ".." not in url+branch)


def register(d, name, targets, deps, version="1.0.0", url=None, branch="main",
             namespace="retail-demo", fmt="Kustomize", provider="Argo CD", origin="Direct"):
    require(re.fullmatch("[a-z][a-z0-9-]{0,38}[a-z0-9]",name) and name not in d["apps"]
            and len(d["apps"]) < 50 and re.fullmatch("[a-z][a-z0-9-]{0,60}[a-z0-9]",namespace))
    require(type(targets) is list and targets and len(set(targets)) == len(targets)
            and set(targets) <= set(TARGETS) and type(deps) is list and len(deps)==len(set(deps))
            and all(n in d["apps"] and n+"/"+t in d["cells"] for n in deps for t in targets))
    require(fmt in ("Kustomize","Helm","YAML") and provider in ("Argo CD","Local")
            and origin in ("Direct","ACM"))
    url = url or "https://git.example.test/"+d["project"]+"/"+name
    source(url,branch)
    d["apps"][name] = dict(url=url,branch=branch,namespace=namespace,fmt=fmt,provider=provider,
                           origin=origin,deps=deps,wave=1+max([d["apps"][n]["wave"] for n in deps] or [0]))
    for t in targets:
        d["cells"][name+"/"+t] = dict(app=name,target=t,v=version,live=version,online=True,ready=True,
            auto=provider=="Argo CD",heal=False,history=[],build="样例基线")


def initial(account):
    d=dict(project=account,environment="test",revision=0,apps={},cells={},events=[],plans=[],verdict="NOT_TESTED")
    register(d,"inventory",list(TARGETS),[],"3.0.0")
    register(d,"payment",[TARGETS[1]],[],"1.5.0",fmt="Helm",origin="ACM")
    register(d,"order-service",[TARGETS[1]],["inventory","payment"],"2.1.0")
    register(d,"storefront",list(TARGETS),["inventory"],"1.2.0")
    return d


def healthy(c):
    return c["online"] and c["ready"] and c["v"] == c["live"]


def checks(d):
    result={}
    for k,c in sorted(d["cells"].items(),key=lambda pair:d["apps"][pair[1]["app"]]["wave"]):
        deps=[n+"/"+c["target"] for n in d["apps"][c["app"]]["deps"]]
        result[k]=dict(sync=("Synced" if c["v"]==c["live"] else "OutOfSync") if c["online"] else "Unknown",
                       health=("Healthy" if c["ready"] else "Degraded") if c["online"] else "Unknown",
                       dependencies=deps,accepted=healthy(c) and all(result[n]["accepted"] for n in deps))
    return result


def apply(d,role,actor,data):
    op=data["op"]
    if op not in ROLES.get(role, set()):
        raise PermissionError()
    if data["revision"] != d["revision"]:
        raise Conflict()
    cells=d["cells"]
    plans=d["plans"]
    plan=plans[-1] if plans else None
    pending=plan and plan["state"] in ("待复核","已批准")
    if pending and op in ("register","source","propose"):
        raise Conflict()
    detail=""
    if op=="register":
        detail=data["name"]
        register(d,detail,data["targets"],data["deps"],url=data["url"],branch=data["branch"],
                 namespace=data["namespace"],fmt=data["fmt"],provider=data["provider"],origin=data["origin"])
    elif op=="source":
        detail=data["name"]
        source(data["url"],data["branch"])
        d["apps"][detail].update(url=data["url"],branch=data["branch"])
    elif op=="fault":
        key=data["key"]
        c=cells[key]
        if not allow(role,c):
            raise PermissionError()
        action=data["action"]
        detail=key+" "+action
        if not c["online"] and action!="online":
            raise Conflict()
        if action in ("online","ready","auto","heal"):
            if action in ("auto","heal"):
                require(d["apps"][c["app"]]["provider"]=="Argo CD" and (action!="heal" or c["auto"]))
            c[action]=not c[action]
            if not c["auto"]:
                c["heal"]=False
        elif action=="drift":
            c["live"]="0.0.0-drift"
        else:
            require(action=="sync")
        if c["online"] and (action=="sync" or c["auto"] and (c["heal"] or action in ("online","auto"))):
            c["live"]=c["v"]
    elif op=="propose":
        changes=data["changes"]
        require(type(changes) is dict and changes)
        items={}
        for k,v in changes.items():
            c=cells[k]
            if not allow(role,c):
                raise PermissionError()
            if v=="restore":
                require(len(changes)==1 and c["history"])
                v=c["history"][-1]
            require(re.fullmatch(r"[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}",v) and v!=c["v"])
            items[k]=dict(old=c["v"],version=v,status="待发布",source=d["apps"][c["app"]].copy())
        plans.append(dict(id=d["revision"]+1,items=items,state="待复核",owner=actor,
                          rollback="restore" in changes.values(),created=int(time.time())))
        del plans[:-30]
    elif op in ("approve","reject"):
        require(pending and plan["state"]=="待复核" and plan["owner"]!=actor)
        plan.update(state="已批准" if op=="approve" else "已驳回",reviewer=actor)
    elif op=="advance":
        require(pending and plan["state"]=="已批准")
        items=plan["items"]
        if not all(allow(role,cells[k]) for k in items):
            raise PermissionError()
        before=checks(d)
        passed={k for k,x in items.items() if x["status"]=="通过" and before[k]["accepted"]}
        for k,x in items.items():
            c=cells[k]
            if any(not before[n]["accepted"] or n in items and n not in passed for n in before[k]["dependencies"]):
                x["status"]="等待依赖"
            elif not c["online"]:
                x["status"]="观测中断"
            else:
                if c["v"]!=x["version"]:
                    c["history"].append(c["v"])
                    c.update(v=x["version"],build=("恢复 " if plan["rollback"] else "模拟 PipelineRun ")+str(plan["id"]))
                    if c["auto"] or d["apps"][c["app"]]["provider"]=="Local":
                        c["live"]=c["v"]
                x["status"]="通过" if healthy(c) else "健康异常" if not c["ready"] else "等待手动同步"
        if all(x["status"]=="通过" for x in items.values()):
            plan["state"]="已完成"
    d["revision"]+=1
    d["events"].insert(0,[int(time.time()),role,op,detail])
    del d["events"][100:]


class Store(Repository):
    def __init__(self, workspace):
        self.directory=workspace.folder/"delivery-v2"
        self.directory.mkdir(exist_ok=True,mode=0o700)
        if not (self.directory/".git").exists():
            self.git("init","-b","main")
        if not (self.directory/"state.json").exists():
            self.save(initial(workspace.account),"initialize")

    def save(self,d,title):
        for k,c in d["cells"].items():
            path=self.directory/"apps"/c["app"]/"overlays"/c["target"]
            path.mkdir(exist_ok=True,parents=True)
            (path/"desired.json").write_text(json.dumps(dict(version=c["v"],source=d["apps"][c["app"]]),indent=2))
        (self.directory/"state.json").write_text(json.dumps(d,ensure_ascii=False))
        self.git("add","apps","state.json")
        self.git("commit","-m",title)

    def read(self):
        return json.loads(self.git("show","main:state.json"))

    def view(self):
        d=self.read()
        d.update(head=self.head(),checks=checks(d))
        return d

    def handle(self,role,actor,data):
        d=self.read()
        apply(d,role,actor,data)
        self.save(d,role+" "+data["op"])

    def acceptance(self, batch):
        """Read a bounded immutable history, scoped to the authenticated workspace."""
        head = self.head()
        current = json.loads(self.git("show", head + ":state.json"))
        if not any(p["id"] == batch for p in current["plans"]):
            raise FileNotFoundError()
        hashes = self.git("rev-list", "--first-parent", "-n", "256", head).splitlines()
        frames = []
        for sha in hashes:
            d = json.loads(self.git("show", sha + ":state.json"))
            if d["revision"] < batch:
                break
            if not d["plans"] or d["plans"][-1]["id"] != batch:
                continue
            plan = d["plans"][-1]
            if plan["state"] in ("已完成", "已驳回") and d["events"][0][2] not in ("advance", "reject"):
                continue
            items = {k: [x["old"], x["version"], x["source"]["branch"],
                         x["source"]["wave"], x["status"]] for k,x in plan["items"].items()}
            frames.append(dict(head=sha, revision=d["revision"], event=d["events"][0][:3],
                               state=plan["state"], items=items, checks=checks(d),
                               live={k:c["live"] if c["online"] else None for k,c in d["cells"].items()}))
            if d["revision"] == batch:
                break
        frames.reverse()
        if not frames or frames[0]["revision"] != batch or any(
                f["revision"] != batch+i for i,f in enumerate(frames)):
            raise Conflict()
        for i,f in enumerate(frames):
            annotate(f, frames[i-1] if i else None, frames[0])
        return dict(project=current["project"], batch=batch, verdict="NOT_TESTED", frames=frames,
                    targets={k:x["source"] for k,x in plan["items"].items()})


def annotate(f, prev, first):
    stamp, role, op = f["event"]
    f["time"] = time.strftime("%m-%d %H:%M:%S", time.gmtime(stamp))
    f["title"] = {"propose":"提交发布计划","approve":"复核员批准","reject":"驳回计划",
                  "fault":"模拟状态调整","advance":"推进发布"}.get(op,"更新记录")
    f["expected"] = {k:f["items"][k][1] if k in f["items"] else v for k,v in first["live"].items()}
    f["diff"] = [k for k,v in f["live"].items() if v != f["expected"][k]]
    notes = []
    if op == "fault" and prev:
        for k,x in f["checks"].items():
            old = prev["checks"][k]
            if old["health"] != x["health"]:
                f["title"] = ("模拟失联" if x["health"]=="Unknown" else "重新连接"
                              if old["health"]=="Unknown" else "注入镜像故障"
                              if x["health"]=="Degraded" else "恢复镜像")
                notes.append(k+" · "+old["health"]+" → "+x["health"])
            elif old["sync"] != x["sync"]:
                notes.append(k+" · "+old["sync"]+" → "+x["sync"])
    if op == "advance" and prev:
        for k,item in f["items"].items():
            if prev["items"][k][4] != item[4]:
                notes.append(k+" "+item[4])
        if f["state"]=="已完成":
            f["title"]="批次发布完成"
        elif any(x[4]=="健康异常" for x in f["items"].values()):
            f["title"]="发布遇到健康异常"
    f["note"]="，".join(notes) or {"propose":"已冻结目标版本及 Git 来源","approve":"等待工程师推进",
        "reject":"本批次已停止"}.get(op,"本次操作未改变版本或健康检查结果")


def archive(report, signer):
    import io, zipfile, hashlib, html
    frames = report["frames"]
    first,last = frames[0],frames[-1]
    def encode(value):
        return json.dumps(value,ensure_ascii=False,indent=2).encode()
    versions = {k:dict(before=first["live"][k],expected=last["expected"][k],actual=v,
                       matches=k not in last["diff"]) for k,v in last["live"].items()}
    files={"summary.html":offline_page(report, signer),"plan.json":encode(dict(targets=report["targets"],items=first["items"])),
           "versions.json":encode(versions),"timeline.json":encode(frames),
           "incident.json":encode([f for f in frames if f["event"][2]=="fault" or
                                    any(not x["accepted"] for x in f["checks"].values())]),
           "acceptance.json":encode({k:v for k,v in report.items() if k!="frames"} | last)}
    return signed_archive(files, signer, "Chrome 离线打开 summary.html。内置验签只验证报告数据，外部清单保护整个 HTML 和五个 JSON 文件。")


def signed_archive(files, signer, description):
    import io, zipfile, hashlib
    files = files.copy()
    files["SHA256SUMS"]="".join(hashlib.sha256(v).hexdigest()+"  "+k+"\n" for k,v in files.items()).encode()
    from cryptography.hazmat.primitives import serialization as ser
    files["manifest.sig"]=signer.sign(files["SHA256SUMS"])
    files["public.pem"]=signer.public_key().public_bytes(ser.Encoding.PEM,ser.PublicFormat.SubjectPublicKeyInfo)
    files["README.txt"]=(f"""离线模拟验收。先独立获取项目公钥指纹并与第一行输出核对，再在解压目录用 OpenSSL 3 验证清单并检查文件。任一步失败请停止。
openssl pkey -pubin -in public.pem -outform DER | openssl dgst -sha256
openssl pkeyutl -verify -pubin -inkey public.pem -rawin -in SHA256SUMS -sigfile manifest.sig
shasum -a 256 -c SHA256SUMS
Linux 可用 sha256sum -c SHA256SUMS。{description}NOT_TESTED 表示现场未实测。
""").encode()
    out=io.BytesIO()
    with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as z:
        for name,data in files.items():
            z.writestr(name,data)
    return out.getvalue()


def offline_page(report, signer):
    from pathlib import Path
    from cryptography.hazmat.primitives import serialization as ser
    import base64
    source = Path(__file__).with_name("multi.js").read_text()
    renderer = source.split("// REVIEW-BEGIN",1)[1].split("// REVIEW-END",1)[0]
    raw = json.dumps(report,sort_keys=True,separators=(",",":")).encode()
    key = signer.public_key().public_bytes(ser.Encoding.DER,ser.PublicFormat.SubjectPublicKeyInfo)
    data = [base64.b64encode(v).decode() for v in (raw,key,signer.sign(raw))]
    page = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>应用交付 · 离线验收</title>
<style>body{margin:auto;max-width:1400px;background:#f2f5fa;padding:2%;color:#162e48;font:15px system-ui}button{cursor:pointer}code{overflow-wrap:anywhere}</style>
<h2>应用交付 · 离线交付验收</h2>
<button id="verify">重新验签</button> <strong id="status">正在核验…</strong>
<details><summary>公钥指纹和验证范围</summary>Ed25519 · SHA-256 <code id="fp"></code><p>请按 README 独立核对指纹和签名清单。页面内只验证内嵌数据。</p></details>
<div id="view"></div><script>
""" + renderer + "\nconst encoded=" + json.dumps(data) + """
const el=id=>document.getElementById(id)
let stop=()=>{}
async function verify(){
 stop()
 el('view').replaceChildren()
 try{
  const [raw,pk,sig]=encoded.map(s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0)))
  const key=await crypto.subtle.importKey('spki',pk,'Ed25519',false,['verify'])
  if(!await crypto.subtle.verify('Ed25519',key,sig,raw))throw Error()
  el('fp').textContent=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',pk)),x=>x.toString(16).padStart(2,'0')).join('')
  const report=JSON.parse(new TextDecoder().decode(raw))
  const root=document.createElement('div')
  el('view').append(root)
  const shadow=root.attachShadow({mode:'open'})
  shadow.innerHTML='<style>'+reviewStyle+'</style><div></div>'
  stop=showReview(shadow.querySelector('div'),report)
  el('status').textContent='数据验签通过 · '+report.project+' / B'+report.batch+' · 现场未实测'
 }catch{
  el('view').replaceChildren()
  el('status').textContent='验签失败或浏览器不支持，请核对文件与公钥'
 }
}
el('verify').onclick=verify
verify()
</script></html>"""
    return page.encode()
