"""Exercise all Local jobs against the signed archive with synthetic stage outputs."""
import json
from pathlib import Path
import time

from cryptography.hazmat.primitives.serialization import load_pem_private_key
import yaml

from field_capacity import run as price
from job_state import run as job
from job_contract import checked_state,extends
from receipts import digest,signed,encode
from pilot_checks import rejected
from task_graph import compile_nodes


def exercise(root,start,target,grant,quote,capacity):
    def save(name,data):
        path=root/name
        path.write_bytes(encode(data))
        return str(path)
    runner=load_pem_private_key((root/"runner").read_bytes(),None)
    asset=load_pem_private_key((root/"assetsigner").read_bytes(),None)
    reviewer=str(Path(start["approval_trust"]).with_suffix(""))
    chain=start["event_chain"].copy()
    args=[str(start[k]) for k in ("bundle_file","trust_file","expected_frozen","expected_execution","expected_attempt",
        "target_name","review_dir","expected_config","approval_trust","runner_trust")]+[json.dumps(chain),digest(grant)]
    current=start["current_grant"]
    seal=digest(json.loads(Path(start["freeze_file"]).read_bytes()))
    v=yaml.safe_load(Path(args[6],"group_vars/all.yml").read_bytes())
    state={}
    stages={0}
    previous=None
    for index,node in enumerate(n for n in compile_nodes(target) if n["kind"]=="job"):
        name=node["playbook"].split("/")[-1]
        stage=node["stage"]
        if stage not in stages:
            assert stage==len(stages)
            stages.add(stage)
            now=int(time.time())
            grant=signed(runner,dict(grant["body"],state="Running",completed=stage,issued=now,
                         previous=digest(grant),sequence=len(chain)+1,evidence=previous))
            chain.append(save(f"event-{stage}",grant))
            args[-2:]=[json.dumps(chain),digest(grant)]
            Path(current).write_text(digest(grant))
            snapshot=save(f"stock-{stage}",signed(asset,dict(quote,captured=now,expires=now+600,grant=digest(grant))))
            params=[seal,str(grant["body"]["expires"]),current,start["asset_trust"],snapshot,str(root),str(root/f"approval-{stage}")]
            capacity=price(args,"price",*params,"","","")["capacity"]
            price(args,"approve-capacity",*params,reviewer,capacity,"")
            price(args,"reserve",*params,"","","")
        directory=root/f"task-{index}"
        auth=str(root/f"decision-{index}")
        def invoke(mode):
            key=reviewer if mode=="approve-job" else str(root/"runner")
            return job(args,mode,seal,str(grant["body"]["expires"]),current,str(root),start["state_key"],
                       key,str(directory),node["identifier"],capacity,auth,previous or "initial",start["delivery_tar"],start["agent_output"])
        if not index:
            previous=invoke("recover")["checkpoint"]
            assert previous
            continue
        directory.mkdir(mode=0o700)
        invoke("approve-job")
        invoke("restore-job")
        path=directory/"ansible/state.yml"
        previous_state=checked_state(path.read_bytes(),v)
        extends(state,previous_state)
        state=previous_state
        def stage_file(key):
            f=directory/"handoff"/key
            f.write_bytes(b"fixture-"+key.encode())
            f.chmod(0o600)
            return str(f)
        for key in state.get("artifacts",{}):
            assert (directory/"handoff"/key).read_bytes()==b"fixture-"+key.encode()
        invoke("local-record")
        trace=json.loads((directory/"record.json").read_bytes())["body"]
        assert trace["previous"]==previous and trace["node"]==node["identifier"] and trace["launch"] is False
        if name=="01-prepare-iso.yml":
            state["iso_path"]=stage_file("iso")
        if name=="03-create-mirror-stack.yml":
            state.update(mirror_stack_id="mirror1",mirror_vpc_id="vpc-1",mirror_private_vsw_1="vsw-1",mirror_zone_id=v["zone"])
        if name.startswith("07-install"):
            stack=dict(stack="stack1",mirror="mirror1",region=v["region"],name=v["cluster_name"],
                       platform="public",vpc="vpc-1",endpoint="api.example.net")
            state.update(cluster_stack_id="stack1",api_lb_endpoint=stack["endpoint"],
                         ownership=dict(stack=stack,cluster_id="ocp-id",capa={}))
            state["kubeconfig_path"]=stage_file("kubeconfig")
            rejected(lambda:checked_state(encode(dict(state,mirror_vpc_id="vpc-other")),v))
            rejected(lambda:checked_state(encode(state),dict(v,cluster_name="other")))
        if name=="10-prepare-worker-bootimage.yml":
            state.update(worker_boot_image_id="m-image")
        if node["variables"].get("worker_client_action")=="create":
            stage_file("worker_token")
        if name=="12-capa-machinedeployment.yml":
            state["ownership"]["capa"]=dict(uid="uid1",namespace=v["worker_namespace"],pools={"caworkers-a":"uid-1"},workers={"worker-1":"i-1"})
        path.write_bytes(encode(state))
        previous=invoke("checkpoint")["checkpoint"]
        state.pop("iso_path",None)
        state.pop("kubeconfig_path",None)
    assert len(stages)==6 and invoke("recover")["nextNode"] is None
    for patch in (dict(mirror_init_password="secret"),dict(iso_path="/srv/file"),dict(artifacts=dict(iso="../path"))):
        rejected(lambda:checked_state(encode(dict(state,**patch)),v))
    rejected(lambda:extends(state,dict(state,worker_boot_image_id="m-other")))
    Path(current).write_text(start["latest_digest"])
