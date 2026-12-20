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
from readiness import fingerprint

# Keep the split public playbook order, including ISO import before the mirror for Assisted.
MIRROR = ["03-create-mirror-stack","04-prepare-mirror","05-verify-mirror"]
CONTROL = ["06-create-cluster-stack"]
AGENT = ["06a-build-agent-iso","06b-reimage-masters","07-install-cluster-agent"]
POST = ["platform-versions","08a-capi-core","08-deploy-post-install"]
WORKERS = ["10-prepare-worker-bootimage","12-capa-machinedeployment"]
PRIVATE = [("00a","00"),("mirror-build","08d"),("06","07"),("08a","08"),("10","12"),("13","15")]


def commands(target, stage):
    require(type(stage) is int and 0<=stage<6)
    method=target["variables"]["installation_method"]
    require(method in ("Assisted","Agent-based"))
    if target["domain"]=="apsara":
        require(method=="Agent-based")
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

    def check(self):
        self.guard()
        r = self.reply
        require(r and fingerprint(self.request)==r["audience"] and type(r["expires"]) is int and
                time.time()<r["expires"]<=time.time()+300 and self.gateway.active(r["id"]) and
                re.fullmatch("[A-Za-z0-9._~-]{16,4096}",r["token"]))

    def close(self):
        old,self.reply=self.reply,None
        if old:
            self.gateway.revoke(old["id"])


def _local(runner, root, inventory, commands, lease, emit):
    """Run only compiled playbooks in the supplied trusted project; keep raw output private."""
    with tempfile.TemporaryDirectory() as home:
        credential = Path(home)/"lease"
        with os.fdopen(os.open(credential,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),"w") as f:
            f.write(lease.reply["token"])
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
                    require(time.monotonic()-start<300)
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
    def __init__(self, origin, ca, platform, template, inventory, lease):
        url = urlsplit(origin)
        require(url.scheme=="https" and re.fullmatch(r"[a-zA-Z0-9.-]+(:[0-9]+)?",url.netloc)
                and url.path in ("","/") and not url.query and not url.fragment)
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
            require(reply.status in ((200,) if body is None else (201,202)) and reply.headers.get_content_type()=="application/json")
            data=reply.read(1048577)
            require(len(data)<=1048576)
            return json.loads(data)
        finally:
            client.close()

    def run(self, intent, stage, config, emit):
        require(type(stage) is int and stage==self.lease.request["stage"] and
                all(re.fullmatch("[a-f0-9]{64}",field) for field in (intent,config)))
        path=f"workflow_job_templates/{self.template}/"
        template=self.call(path)
        require(template["id"]==self.template and template["inventory"]==self.inventory
                and template["allow_simultaneous"] is False and template["ask_variables_on_launch"] is True
                and template["ask_inventory_on_launch"] is False and template["survey_enabled"] is False)
        variables=dict(aevp_intent=intent,aevp_stage=stage,aevp_config=config)
        response=self.call(path+"launch/",dict(extra_vars=variables))
        job=response["id"]
        require(type(job) is int and job>0 and not response.get("ignored_fields"))
        emit("Accepted","workflow",job)
        for _ in range(120):
            row=self.call(f"workflow_jobs/{job}/")
            extra = row["extra_vars"]
            if isinstance(extra,str):
                extra=json.loads(extra)
            require(row["id"]==job and row["workflow_job_template"]==self.template and
                    row["inventory"]==self.inventory and fingerprint(extra)==fingerprint(variables))
            status=row["status"]
            if status=="successful":
                emit("Succeeded","workflow",job)
                return
            require(status in ("new","pending","waiting","running"))
            time.sleep(.5)
        raise TimeoutError()


class LabController(Controller):
    """Use the same launch/poll logic with an in-memory workflow receiver."""
    def __init__(self, template, lease):
        self.template,self.inventory,self.lease=template,template+100,lease
        self.job=None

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
        require(self.job and path=="workflow_jobs/%d/"%self.job["id"])
        return self.job


def rehearse(context,stage,lease,emit):
    import hashlib
    import native
    target=context["target"]
    calls=commands(target,stage)
    if target["executor"]=="AAP":
        template=42 if target["domain"]=="apsara" else 41
        intent=fingerprint([context["authorization"],stage,calls])
        emit("Started","workflow",None)
        LabController(template,lease).run(intent,stage,context["config"],emit)
        return
    require(target["executor"]=="Local")
    with tempfile.TemporaryDirectory() as directory:
        inventory=Path(directory)/"inventory.yml"
        inventory.write_text(json.dumps(dict(all=dict(hosts=dict(local=context["variables"])))))
        args=dict(aevp_offline=True,aevp_stage=stage,aevp_config=context["config"],aevp_calls=calls,
                  aevp_proof=hashlib.sha256(lease.reply["token"].encode()).hexdigest())
        _local(native.RUNNER,native.ROOT/"backend",inventory,[("dispatch-stage.yml",args)],lease,emit)
