"""Versioned projection of non-secret upstream outputs for an isolated job."""
import re
import yaml

from delivery import require
from site_package import StrictLoader

IDS=set(("cluster_id infra_env_id ecs_image_id ros_stack_id mirror_stack_id cluster_stack_id "
         "worker_sg mirror_node_ram_role jump_host_ip mirror_private_ip mirror_vpc_id api_lb_endpoint "
         "worker_boot_image_id mirror_zone_id mirror_zone_id2 mirror_zone_id3 mirror_private_vsw_1 "
         "mirror_private_vsw_2 mirror_private_vsw_3 mirror_public_vsw mirror_sg_id mirror_registry_id "
         "master_ip1 master_ip2 master_ip3 master_mac1 master_mac2 master_mac3 worker_rhcos_version "
         "forward_zone_id reverse_zone_id1 reverse_zone_id2 reverse_zone_id3 jump_host_sg_id").split())


def identifier(value):
    return type(value) is str and re.fullmatch("[A-Za-z0-9][A-Za-z0-9._:-]{0,159}",value)


def checked_state(raw,values=None):
    state=yaml.load(raw,Loader=StrictLoader)
    require(type(state) is dict and state.keys()<=IDS|{"ownership","artifacts"})
    require(all(identifier(state[k]) for k in IDS & state.keys()))
    if "artifacts" in state:
        files=state["artifacts"]
        require(type(files) is dict and files.keys()<={"iso","kubeconfig","mirror_ca","manifest","worker_image"})
        for name,h in files.items():
            require(type(h) is str and re.fullmatch("[a-f0-9]{64}",h))
    if "ownership" in state:
        own=state["ownership"]
        require(type(own) is dict and set(own)=={"stack","cluster_id","capa"} and identifier(own["cluster_id"]))
        stack=own["stack"]
        require(type(stack) is dict and all(identifier(v) for v in stack.values()))
        for dest,src in dict(stack="cluster_stack_id",mirror="mirror_stack_id",vpc="mirror_vpc_id",endpoint="api_lb_endpoint").items():
            require(stack[dest]==state[src])
        require(set(stack)=={"stack","mirror","vpc","endpoint","name","platform","region"})
        if values is not None:
            require((stack["name"],stack["platform"],stack["region"])==
                    (values["cluster_name"],values["cloud_platform"],values["region"]))
        capa=own["capa"]
        require(type(capa) is dict)
        if capa:
            require(set(capa)=={"uid","namespace","pools","workers"} and identifier(capa["uid"])
                    and identifier(capa["namespace"]) and (values is None or capa["namespace"]==values["worker_namespace"]))
            for k in ("pools","workers"):
                rows=capa[k]
                require(type(rows) is dict and all(identifier(n) and identifier(v) for n,v in rows.items())
                        and len(set(rows.values()))==len(rows))
            require(all(re.fullmatch("caworkers-[abc]",k) for k in capa["pools"])
                    and all(re.fullmatch("i-[a-zA-Z0-9-]+",v) for v in capa["workers"].values()))
    return state


def extends(previous,current):
    # A fresh installation can add registrations, never change or silently drop identities.
    if type(previous) is dict:
        require(type(current) is dict and previous.keys()<=current.keys())
        for k,value in previous.items():
            extends(value,current[k])
    else:
        require(previous==current)


def inputs(job,state):
    name=job["playbook"].split("/")[-1]
    if name in ("platform-security-audit.yml","platform-worker-client.yml","12-capa-machinedeployment.yml",
                "platform-acceptance.yml") or job["variables"].get("apsara_from")=="12":
        require("ownership" in state)
    if name in ("platform-worker-client.yml","12-capa-machinedeployment.yml") or job["variables"].get("apsara_from")=="12":
        require(state["ownership"]["capa"] and all(state.get(k) for k in
                ("worker_boot_image_id","mirror_private_vsw_1","mirror_zone_id")))
    if name=="02-import-image.yml":
        require("iso" in state.get("artifacts",{}))
