"""Stage-specific Ansible and Automation Controller transports. Portal supplies only lab endpoints."""
import http.client
import json
import os
from pathlib import Path
import re
import signal
import ssl
import subprocess
import tempfile
import time
from urllib.parse import urlsplit

from delivery import require
from repository import Conflict
from readiness import fingerprint

# Keep the split public playbook order, including ISO import before the mirror for Assisted.
MIRROR = ["03-create-mirror-stack","04-prepare-mirror","05-verify-mirror"]
CONTROL = ["06-create-cluster-stack"]
AGENT = ["06a-build-agent-iso","06b-reimage-masters","07-install-cluster-agent"]
POST = ["platform-versions","08a-capi-core","08-deploy-post-install"]
WORKERS = ["10-prepare-worker-bootimage","platform-worker-client","12-capa-machinedeployment"]
PRIVATE = [("00a","00"),("mirror-build","08d"),("06","07"),("08a","08"),None,("13","15")]


def commands(target, stage):
    require(type(stage) is int and 0<=stage<6)
    method=target["variables"]["installation_method"]
    require(method in ("Assisted","Agent-based"))
    if target["domain"]=="apsara":
        require(method=="Agent-based")
        if stage==4:
            return [("site-apsara.yml",dict(apsara_from="10",apsara_to="10")),
                    ("platform-worker-client.yml",dict(worker_client_action="inspect")),
                    ("site-apsara.yml",dict(apsara_from="12",apsara_to="12"))]
        start,end = PRIVATE[stage]
        return [("site-apsara.yml",dict(apsara_from=start,apsara_to=end))]
    require(target["domain"]=="public")
    assisted = method=="Assisted"
    before = ["01-prepare-iso","02-import-image"] if assisted else []
    phases = [["00-preflight"],before+MIRROR,CONTROL+(["07-install-cluster"] if assisted else AGENT),
              POST,WORKERS,["platform-compatibility","platform-acceptance"]]
    return [(name+".yml",{}) for name in phases[stage]]


class Lease:
    """A gateway must validate the requested scope, version and current site grant."""
    def __init__(self, gateway, binding, grant, stage, guard):
        self.guard = guard
        self.request = dict(slot=binding["slot"],version=binding["version"],grant=grant,stage=stage)
        guard()
        self.gateway = gateway
        self.reply = gateway.issue(self.request)
        try:
            self.check()
        except Exception:
            self.close()
            raise

    on_rotate = None
    credential = None

    def validate(self, reply):
        self.guard()
        now=time.time()
        require(reply and fingerprint(self.request)==reply["audience"] and type(reply["expires"]) is int
                and now<reply["expires"]<=now+300 and self.gateway.active(reply["id"])
                and re.fullmatch("[A-Za-z0-9._~-]{16,4096}",reply["token"]))
        self.guard()
        require(time.time()<reply["expires"])

    def publish(self, path):
        self.credential=path
        with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as stream:
            stream.write(self.reply["token"].encode())
        os.replace(stream.name,path)

    def check(self):
        old=self.reply
        self.validate(old)
        if old["expires"]-time.time()>30:
            return
        if hasattr(self.gateway,"renew"):
            renewed=self.gateway.renew(old["id"])
            self.validate(renewed)
            require(renewed["id"]==old["id"] and renewed["token"]==old["token"]
                    and renewed["expires"]>time.time()+30)
            self.reply=renewed
            if self.on_rotate:
                self.on_rotate()
            return
        # Reissue within the same grant, never extend a revoked/expired lease.
        new=self.gateway.issue(self.request)
        try:
            self.validate(new)
            require(new["expires"]>time.time()+30 and new["id"]!=old["id"] and new["token"]!=old["token"])
            self.validate(old)
        except Exception:
            self.gateway.revoke(new["id"])
            raise
        self.reply=new
        try:
            self.gateway.revoke(old["id"])
            self.validate(new)
            if self.credential:
                self.publish(self.credential)
            if self.on_rotate:
                self.on_rotate()
        except Exception:
            self.close()
            raise

    def close(self):
        old,self.reply=self.reply,None
        if old:
            self.gateway.revoke(old["id"])


def _local(runner, root, inventory, commands, lease, emit):
    """Run only compiled playbooks in the supplied trusted project; keep raw output private."""
    try:
        _isolated_local(runner,root,inventory,commands,lease,emit)
    finally:
        lease.credential=None


def _isolated_local(runner,root,inventory,commands,lease,emit):
    with tempfile.TemporaryDirectory() as home:
        credential = Path(home)/"lease"
        lease.check()
        lease.publish(credential)
        env = dict(HOME=home,TMPDIR=home,PATH=str(Path(runner).parent)+":/usr/bin:/bin",
                   LANG="en_US.UTF-8" if os.uname().sysname=="Darwin" else "C.UTF-8",
                   AEVP_LEASE_FILE=str(credential),ANSIBLE_LOCAL_TEMP=home+"/tmp",ANSIBLE_REMOTE_TEMP=home+"/remote",
                   ANSIBLE_CONFIG=home+"/ansible.cfg",ANSIBLE_HOST_KEY_CHECKING="True",ANSIBLE_NOCOLOR="True")
        (Path(home)/"ansible.cfg").write_text("[defaults]\nretry_files_enabled=False\n")
        for play,params in commands:
            lease.check()
            start = time.monotonic()
            emit("Started",play,None)
            proc = subprocess.Popen([str(runner),"-i",str(inventory),str(root/play),"-e",json.dumps(params)],
                                    cwd=home,env=env,start_new_session=True,stdin=subprocess.DEVNULL,
                                    stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            try:
                while proc.poll() is None:
                    lease.check()
                    require(time.monotonic()-start<3600)
                    time.sleep(.4)
                lease.check()
                require(proc.returncode==0)
            finally:
                if proc.poll() is None:
                    os.killpg(proc.pid,signal.SIGKILL)
                    proc.wait()
            emit("Succeeded",play,None)


def local_stage(runner, project, inventory, target, stage, lease, emit, hashes):
    """Trusted site host only. A separately reviewed site supplies full configuration and credential plugin."""
    require(lease.request["stage"]==stage)
    require(target["executor"]=="Local" and project.is_absolute() and project.resolve()==project)
    require(inventory.is_absolute() and inventory.resolve()==inventory)
    import hashlib
    root=project/"ansible/playbooks"
    batch=commands(target,stage)
    for path in [inventory]+[root/name for name,_ in batch]:
        require(path.resolve()==path and path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest()==hashes[path.name])
    _local(runner,root,inventory,batch,lease,emit)


class Controller:
    """Workflow launch and observation. A lost POST response is never retried."""
    def __init__(self, origin, ca, platform, template, inventory, lease, policy):
        url = urlsplit(origin)
        require(url.scheme=="https" and re.fullmatch(r"[a-zA-Z0-9.-]+(:[0-9]+)?",url.netloc)
                and url.path in ("","/") and not url.query and not url.fragment)
        self.policy=policy
        self.host,self.port=url.hostname,url.port
        self.context=ssl.create_default_context(cadata=ca)
        self.prefix={"gateway":"/api/controller/v2/","controller":"/api/v2/"}[platform]
        require(type(template) is int and template>0 and type(inventory) is int and inventory>0)
        self.lease,self.template,self.inventory=lease,template,inventory

    def call(self,path,body=None):
        self.lease.check()
        client=http.client.HTTPSConnection(self.host,self.port,context=self.context,timeout=5)
        try:
            client.request("GET" if body is None else "POST",self.prefix+path,
                           body=None if body is None else json.dumps(body).encode(),
                           headers={"Authorization":"Bearer "+self.lease.reply["token"],"Content-Type":"application/json"})
            reply=client.getresponse()
            if body is not None and reply.status==204 and path.endswith(("/credentials/","/instance_groups/","/success_nodes/")):
                return {}
            if path.endswith("/cancel/") and body is not None and reply.status==202:
                return {}
            require(reply.status in ((200,) if body is None else (201,202)) and reply.headers.get_content_type()=="application/json")
            data=reply.read(1048577)
            require(len(data)<=1048576)
            return json.loads(data)
        finally:
            client.close()

    def validate_template(self):
        from aap_contract import verify
        domain=self.policy["domain"]
        contract=self.policy["template"]
        require(domain in ("public","apsara") and contract["workflow"]==self.template
                and contract["inventory"]==self.inventory and contract["playbook"]=="ansible/playbooks/aevp-"+domain+".yml"
                and re.fullmatch("[0-9a-f]{40}",self.policy["revision"]))
        verify(self.call,{domain:contract},dict(source=self.policy["revision"]),dispatch=True)
        inventory=self.call(f"inventories/{self.inventory}/")
        require(inventory["id"]==self.inventory and inventory["organization"]==self.policy["organization"])
        require(self.call(f"inventories/{self.inventory}/variable_data/").get("aevp_domain")==domain)

    def matches(self,row,variables):
        extra=row["extra_vars"]
        if isinstance(extra,str):
            extra=json.loads(extra)
        return (row["workflow_job_template"]==self.template and row["inventory"]==self.inventory
                and fingerprint(extra)==fingerprint(variables))

    def reconcile(self,variables):
        page=self.call(f"workflow_job_templates/{self.template}/workflow_jobs/?page_size=100&order_by=-id")
        if page["next"] is not None or page["previous"] is not None or page["count"]!=len(page["results"]):
            raise TimeoutError()
        found=[r["id"] for r in page["results"] if self.matches(r,variables)]
        if len(found)!=1:
            raise TimeoutError()
        return found[0]

    def observe(self,job,variables):
        require(type(job) is int and job>0)
        row=self.call(f"workflow_jobs/{job}/")
        require(row["id"]==job and self.matches(row,variables))
        return row["status"]

    def run(self, intent, stage, config, emit, stopping=lambda:False):
        require(type(stage) is int and stage==self.lease.request["stage"] and
                all(re.fullmatch("[a-f0-9]{64}",field) for field in (intent,config)))
        self.validate_template()
        path=f"workflow_job_templates/{self.template}/"
        variables=dict(aevp_intent=intent,aevp_stage=stage,aevp_config=config)
        require(not stopping())
        try:
            response=self.call(path+"launch/",dict(extra_vars=variables))
        except (OSError,http.client.HTTPException):
            job=self.reconcile(variables)
            require(type(job) is int and job>0)
            emit("Recovered","workflow",job)
        else:
            job=response["id"]
            require(type(job) is int and job>0 and not response.get("ignored_fields"))
        emit("Accepted","workflow",job)
        end=time.monotonic()+3600
        cancel_sent=False
        while time.monotonic()<end:
            try:
                status=self.observe(job,variables)
            except (OSError,http.client.HTTPException):
                if self.reconcile(variables)!=job:
                    raise TimeoutError()
                status=self.observe(job,variables)
                emit("Recovered","workflow",job)
            if status=="canceled":
                emit("Cancelled","workflow",job)
                raise Conflict()
            if status=="successful":
                require(not stopping() and not cancel_sent)
                emit("Succeeded","workflow",job)
                return
            require(status in ("new","pending","waiting","running"))
            if stopping() and not cancel_sent:
                cancel_sent=True
                end=min(end,time.monotonic()+60)
                try:
                    self.call(f"workflow_jobs/{job}/cancel/",{})
                except (OSError,http.client.HTTPException):
                    pass  # A lost cancellation response is also reconciled by GET only.
                emit("Cancelling","workflow",job)
            time.sleep(.5)
        raise TimeoutError()


class LabController(Controller):
    """Use the same launch/poll logic with an in-memory workflow receiver."""
    def __init__(self, template, lease):
        self.template,self.inventory,self.lease=template,template+100,lease
        self.job=None

    def validate_template(self):
        require(self.template in (41,42) and self.inventory==self.template+100)
        row=self.call(f"workflow_job_templates/{self.template}/")
        require(row["id"]==self.template and row["inventory"]==self.inventory
                and not row["allow_simultaneous"] and row["ask_variables_on_launch"]
                and not row["ask_inventory_on_launch"] and not row["survey_enabled"])

    def call(self,path,body=None):
        self.lease.check()
        base=f"workflow_job_templates/{self.template}/"
        if path==base:
            return dict(id=self.template,inventory=self.inventory,allow_simultaneous=False,
                        ask_variables_on_launch=True,ask_inventory_on_launch=False,survey_enabled=False)
        if path==base+"launch/":
            require(self.job is None)
            self.job=dict(id=int(body["extra_vars"]["aevp_intent"][:12],16)+1,
                          workflow_job_template=self.template,inventory=self.inventory,
                          extra_vars=body["extra_vars"],status="successful")
            return dict(id=self.job["id"])
        if path==base+"workflow_jobs/?page_size=100&order_by=-id":
            return dict(count=int(bool(self.job)),next=None,previous=None,results=[self.job] if self.job else [])
        if self.job and path=="workflow_jobs/%d/cancel/"%self.job["id"]:
            self.job["status"]="canceled"
            return {}
        require(self.job and path=="workflow_jobs/%d/"%self.job["id"])
        return self.job


def rehearse(context,stage,lease,emit,stopping):
    import hashlib
    import native
    target=context["target"]
    calls=commands(target,stage)
    if target["executor"]=="AAP":
        template=42 if target["domain"]=="apsara" else 41
        intent=fingerprint([context["authorization"],stage,calls])
        emit("Started","workflow",None)
        LabController(template,lease).run(intent,stage,context["config"],emit,stopping)
        return
    require(target["executor"]=="Local")
    with tempfile.TemporaryDirectory() as directory:
        inventory=Path(directory)/"inventory.yml"
        inventory.write_text(json.dumps(dict(all=dict(hosts=dict(local=context["variables"])))))
        args=dict(aevp_offline=True,aevp_stage=stage,aevp_config=context["config"],aevp_calls=calls,
                  aevp_proof=hashlib.sha256(lease.reply["token"].encode()).hexdigest())
        _local(native.RUNNER,native.ROOT/"backend",inventory,[("dispatch-stage.yml",args)],lease,emit)
