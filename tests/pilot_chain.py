"""Exercise all Local and AAP jobs against the signed archive with synthetic stage outputs."""
import json
from base64 import urlsafe_b64encode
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


def exercise(root,start,target,grant,quote,capacity,call,portal):
    from pilot_artifacts import needed
    from pilot_output import image_lock
    local=target["executor"]=="Local"
    folder=Path(start["capacity_root"])
    if not local:
        import shutil
        folder=shutil.copytree(folder,root/"other-host")
        start=dict(start,capacity_root=str(folder))
    lock=image_lock(start["delivery_tar"])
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
            params=[seal,str(grant["body"]["expires"]),current,start["asset_trust"],snapshot,str(folder),str(root/f"approval-{stage}")]
            capacity=price(args,"price",*params,"","","")["capacity"]
            price(args,"approve-capacity",*params,reviewer,capacity,"")
            price(args,"reserve",*params,"","","")
        directory=root/f"task-{index}"
        auth=str(root/f"decision-{index}")
        def invoke(mode):
            key=reviewer if mode=="approve-job" else str(root/"runner")
            return job(args,mode,seal,str(grant["body"]["expires"]),current,str(folder),start["state_key"],
                       key,str(directory),node["identifier"],capacity,auth,previous or "initial",start["delivery_tar"],start["agent_output"])
        if index<(1 if local else 2):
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
        assert {f.name for f in (directory/"handoff").iterdir()}==needed(node)&state.get("artifacts",{}).keys()
        if local:
            invoke("local-record")
            trace=json.loads((directory/"record.json").read_bytes())["body"]
            assert trace["previous"]==previous and trace["node"]==node["identifier"] and trace["launch"] is False
        first=node["variables"].get("apsara_from")
        now=int(time.time())
        def stamp(t):
            return time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime(t))
        if first=="08b":
            parts=json.loads(Path(start["payload_report"]).read_bytes())["body"]["summary"]["apsara"]["components"]
            for key in ("capa","csi","ccm"):
                repo="csi_operator" if key=="csi" else key
                base=lock[repo+"_image_tag"]
                source=lock[repo+"_image_repo"]
                image=lock[key+"_release_digest"]
                mirror=v["mirror_private_ip"]+":8443/"+source.split("/",1)[1]
                values=dict(sha=lock[key+"_apsara_sha"],tag=base+"-apsara",base_tag=base,at=stamp(now),digest=parts[key],
                            source=dict(source_repo=source,source_tag=base,source_digest=image,target_digest=image,
                                        target_repo=mirror,platform="linux/amd64"))
                state.update({key+"_image_built_"+k:x for k,x in values.items()})
        if name=="01-prepare-iso.yml":
            state["iso_path"]=stage_file("iso")
        if name=="03-create-mirror-stack.yml" or first=="mirror-build":
            state.update(mirror_stack_id="mirror1",mirror_vpc_id=v["existing_vpc_id"] or "vpc-1",
                         mirror_private_vsw_1=v["existing_vswitch_id"] or "vsw-1",
                         mirror_private_ip=v["mirror_private_ip"],mirror_zone_id=v["zone"])
        if name.startswith("07-install") or first=="06":
            stack=dict(stack="stack1",mirror="mirror1",region=v["region"],name=v["cluster_name"],
                       platform=target["domain"],vpc=state["mirror_vpc_id"],endpoint="api.example.net")
            state.update(cluster_stack_id="stack1",api_lb_endpoint=stack["endpoint"],
                         ownership=dict(stack=stack,cluster_id="ocp-id",capa={}))
            state["kubeconfig_path"]=stage_file("kubeconfig")
        if name=="10-prepare-worker-bootimage.yml" or first=="10":
            state.update(worker_boot_image_id="m-image",worker_import=dict(id="m-image",name="worker",cluster=v["cluster_name"],
                         profile=v["aliyun_profile"],platform=target["domain"],region=v["region"]))
        act=node["variables"].get("worker_client_action")
        if act:
            if act=="create":
                claims={"sub":"system:serviceaccount:capa-system:caworkers-client","iat":now,"exp":now+7200,
                        "kubernetes.io":{"namespace":"capa-system","serviceaccount":{"name":"caworkers-client","uid":"sa-1"}}}
                token=Path(stage_file("worker_token"))
                token.write_bytes(b"fixture."+urlsafe_b64encode(encode(claims)).rstrip(b"=")+b".fixture")
            status=dict(action=act,updated=act=="create",utc=stamp(now),expires_utc=stamp(now+7200),
                        remaining_seconds=7200,state="healthy")
            (path.parent/"worker-client-status.json").write_bytes(encode(status))
        if name=="12-capa-machinedeployment.yml" or first=="12":
            state["ownership"]["capa"]=dict(uid="uid1",namespace=v["worker_namespace"],
                pools={"caworkers-"+x:"pool-"+x for x in "abc"[:v["worker_zone_count"]]},
                workers={"worker-"+str(i):"i-"+str(i) for i in range(v["worker_zone_count"]*v["replicas_per_zone"])})
        path.write_bytes(encode(state))
        previous=invoke("checkpoint")["checkpoint"]
        state.pop("iso_path",None)
        state.pop("kubeconfig_path",None)
    assert len(stages)==6 and invoke("recover")["nextNode"] is None
    for patch in (dict(mirror_init_password="secret"),dict(iso_path="/srv/file"),dict(artifacts=dict(iso="../path"))):
        rejected(lambda:checked_state(encode(dict(state,**patch)),v))
    rejected(lambda:extends(state,dict(state,worker_boot_image_id="m-other")))
    proof=root/"proof.json"
    field=dict(start,field_action="prove-jobs",event_chain=chain,latest_digest=digest(grant),job_proof=str(proof),
               capacity_snapshot=snapshot,capacity_approval=params[-1])
    call(field,True)
    packet=json.loads(proof.read_bytes())
    assert packet["body"]["boundaries"][-1]==previous and packet["body"]["serviceAccount"]==digest("sa-1")
    from field_checks import exercise_acceptance
    exercise_acceptance(root,field,call,portal,runner,asset,v,state)
    Path(current).write_text(start["latest_digest"])
