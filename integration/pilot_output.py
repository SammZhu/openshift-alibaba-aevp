"""First-install outputs and exact component binding from a pinned project."""
from datetime import datetime,timezone
import io
import json
import tarfile
import time
import yaml

from delivery import INDEX, LIMIT, fingerprint, regular, require
from receipts import digest
from probe import private
from src.evidence import unique


def timestamp(raw):
    return int(datetime.strptime(raw,"%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp())


def image_lock(archive):
    raw=regular(archive,LIMIT)
    require(fingerprint(raw)==json.loads(INDEX.read_bytes()))
    with tarfile.open(fileobj=io.BytesIO(raw),mode="r:") as tar:
        return yaml.safe_load(tar.extractfile("alibaba-openshift/ansible/vars/images.yml").read())


def installation(lock,platform,state,components,ccm):
    # Same projection as the installer's acceptance_fingerprint with no registry conversions.
    pins={k:v for k,v in lock.items() if k.endswith(("_sha","_tag","_digest","_repo"))
          or k in ("platform_ocp_baseline","csi_mirror_sidecars")}
    identity={k:state[k] for k in ("cluster_stack_id","mirror_stack_id","mirror_private_ip",
                                  "mirror_vpc_id","api_lb_endpoint")}
    identity.update(stack=state["ownership"]["stack"],cluster=state["ownership"]["cluster_id"])
    if platform=="apsara":
        for name in ("capa","csi","ccm"):
            if name=="ccm" and not ccm:
                continue
            prefix=name+"_image_built_"
            repo="csi_operator" if name=="csi" else name
            base=lock[repo+"_image_tag"]
            source=lock[repo+"_image_repo"]
            image=lock[name+"_release_digest"]
            mirror=state["mirror_private_ip"]+":8443/"+source.split("/",1)[1]
            require(state[prefix+"sha"]==lock[name+"_apsara_sha"] and state[prefix+"digest"]==components[name]
                    and state[prefix+"base_tag"]==base and state[prefix+"tag"]==base+"-apsara"
                    and state[prefix+"source"]==dict(source_repo=source,source_tag=base,source_digest=image,
                        target_repo=mirror,target_digest=image,platform="linux/amd64"))
            timestamp(state[prefix+"at"])
        identity.update({k:v for k,v in state.items() if "_image_built_" in k or k=="ccm_image_digest"})
    else:
        require(all(components[k]==lock[k+"_release_digest"] for k in ("capa","csi","ccm")))
    if "ccm_image_digest" in state:
        require(state["ccm_image_digest"]==components["ccm"])
    return digest([platform,pins,identity,{}])


def worker_status(root,action,v,issued,now):
    raw=private(root/"ansible/worker-client-status.json")
    record=json.loads(raw,object_pairs_hook=unique)
    require(set(record)=={"utc","action","updated","state","remaining_seconds","expires_utc"}
            and record["state"]=="healthy" and record["action"]==action
            and record["updated"] is (action=="create"))
    at=timestamp(record["utc"])
    exp=timestamp(record["expires_utc"])
    require(issued<=at<=now and now-at<900 and type(record["remaining_seconds"]) is int
            and abs(record["remaining_seconds"]-(exp-at))<=60
            and v["worker_warn_before_seconds"]<exp-now<=86460)
    return dict(action=action,expires=exp,report=digest(record))


def outputs(job,before,after,v,root,issued):
    name=job["playbook"].split("/")[-1]
    params=job["variables"]
    first=params.get("apsara_from")
    act=params.get("worker_client_action")
    register=name=="12-capa-machinedeployment.yml" or first=="12"
    files=after.get("artifacts",{})
    added=set(files)-set(before.get("artifacts",{}))
    permitted=set()
    if name=="01-prepare-iso.yml":
        permitted.add("iso")
        require("iso" in added)
    if name=="04-prepare-mirror.yml" or first=="mirror-build":
        permitted.add("mirror_ca")
    if name=="06-create-cluster-stack.yml" or first=="06":
        permitted.add("manifest")
    install=name.startswith("07-install-") or first=="06"
    if install:
        permitted.update(("kubeconfig","kubeadmin"))
        require("kubeconfig" in added and not after["ownership"]["capa"])
    if name=="10-prepare-worker-bootimage.yml" or first=="10":
        permitted.add("worker_image")
        require(after["worker_import"]["id"]==after["worker_boot_image_id"])
    if name=="03-create-mirror-stack.yml" or first=="mirror-build":
        require(after["mirror_private_ip"]==v["mirror_private_ip"] and after["mirror_zone_id"]==v["zone"])
        if v["aevp_network"]=="helper":
            require(after["mirror_vpc_id"]==v["existing_vpc_id"] and after["mirror_private_vsw_1"]==v["existing_vswitch_id"])
        if v["aevp_network"]=="peering":
            require(after["mirror_peer_receipt"])
    if act=="create":
        permitted.add("worker_token")
        require("worker_token" in added and not after["ownership"]["capa"])
    require(added<=permitted)
    if not install and not register:
        require(after.get("ownership")==before.get("ownership"))
    if register:
        capa=after["ownership"]["capa"]
        require(set(capa["pools"])=={"caworkers-"+z for z in "abc"[:v["worker_zone_count"]]}
                and len(capa["workers"])==v["worker_zone_count"]*v["replicas_per_zone"])
    if act:
        status=worker_status(root,act,v,issued,int(time.time()))
        if act=="create":
            status["serviceAccount"]=check_token(root/"handoff/worker_token",status)
        return status


def check_token(path,status):
    """Check only consistency. The upstream live API still validates authority."""
    from base64 import urlsafe_b64decode
    import re
    raw=regular(path,16383).strip()
    require(re.fullmatch(rb"[a-zA-Z0-9_-]+\.[a-zA-Z0-9_-]+\.[a-zA-Z0-9_-]+",raw))
    segment=raw.split(b".")[1]
    claims=json.loads(urlsafe_b64decode(segment+b"="*(-len(segment)%4)),object_pairs_hook=unique)
    ref=claims["kubernetes.io"]
    require(claims["sub"]=="system:serviceaccount:capa-system:caworkers-client"
            and ref["namespace"]=="capa-system" and ref["serviceaccount"]["name"]=="caworkers-client"
            and ref["serviceaccount"]["uid"] and claims["exp"]==status["expires"]
            and type(claims["iat"]) is int and claims["iat"]<=time.time()+60
            and 0<claims["exp"]-claims["iat"]<=86460)
    return digest(ref["serviceaccount"]["uid"])
