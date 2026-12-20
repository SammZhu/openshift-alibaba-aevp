"""Versioned projection of non-secret upstream outputs for an isolated job."""
from ipaddress import IPv4Network, IPv4Address
import re
import yaml

from delivery import require
from pilot_artifacts import NAMES
from site_package import StrictLoader

IDS=set(("cluster_id infra_env_id ecs_image_id ros_stack_id mirror_stack_id cluster_stack_id "
         "worker_sg mirror_node_ram_role jump_host_ip mirror_private_ip mirror_vpc_id api_lb_endpoint "
         "worker_boot_image_id mirror_zone_id mirror_zone_id2 mirror_zone_id3 mirror_private_vsw_1 "
         "mirror_private_vsw_2 mirror_private_vsw_3 mirror_public_vsw mirror_sg_id mirror_registry_id "
         "master_ip1 master_ip2 master_ip3 master_mac1 master_mac2 master_mac3 worker_rhcos_version "
         "forward_zone_id reverse_zone_id1 reverse_zone_id2 reverse_zone_id3 jump_host_sg_id "
         "mirror_init_user mirror_snapshot_data_id mirror_snapshot_system_id mirror_snapshot_openshift_version "
         "worker_ip1 worker_ip2 agent_iso_built_at agent_iso_config_sha mirror_peer_ri_init mirror_peer_ri_accept abi_placeholder_image_used nas_access_group_created").split())


def identifier(value):
    return type(value) is str and re.fullmatch("[A-Za-z0-9][A-Za-z0-9._:-]{0,159}",value)


def checked_state(raw,values=None):
    state=yaml.load(raw,Loader=StrictLoader)
    built={c+"_image_built_"+k for c in ("capa","ccm","csi") for k in ("digest","tag","base_tag","source","at","sha")}
    flags={"split_ingress_workers"}
    lists={"abi_master_macs","abi_worker_macs"}
    receipts={"worker_import":"worker_boot_image_id","boot_import":"ecs_image_id","mirror_snapshot_receipt":"mirror_snapshot_data_id"}
    require(type(state) is dict and state.keys()<=IDS|built|flags|lists|receipts.keys()|{
            "retired_boot_import","worker_networks","mirror_peer_receipt","ownership","artifacts","objects","mirror_secret_ref","mirror_vpc_cidr","ccm_image_digest"})
    require(all(identifier(state[k]) for k in IDS & state.keys()))
    if "retired_boot_import" in state:
        retired=state["retired_boot_import"]
        require(type(retired) is dict and "boot_import" not in state and "ecs_image_id" not in state)
        checked_state(yaml.safe_dump(dict(boot_import=retired,ecs_image_id=retired["id"])),values)
    for k in flags & state.keys():
        require(type(state[k]) is bool)
    for k in lists & state.keys():
        require(type(state[k]) is list and all(identifier(v) for v in state[k]))
    if "worker_networks" in state:
        rows=state["worker_networks"]
        require(type(rows) is list and len(rows)<=3 and len({r["zone"] for r in rows})==len(rows))
        for row in rows:
            require(set(row)==set("id zone cidr vpc mirror region platform profile table entry ip".split())
                    and row["zone"] in values["aevp_worker_peak"] and row["vpc"]==state["mirror_vpc_id"]
                    and row["mirror"]==state["mirror_stack_id"] and row["platform"]==values["cloud_platform"]
                    and row["region"]==values["region"] and row["profile"]==values["aliyun_profile"]
                    and IPv4Network(row["cidr"]).subnet_of(IPv4Network(values["vpc_cidr"])) and identifier(row["id"])
                    and ((row["ip"]==row["table"]==row["entry"]=="") or
                         (IPv4Address(row["ip"]) and identifier(row["table"]) and identifier(row["entry"]))))
    if {"mirror_peer_receipt","mirror_peer_ri_init","mirror_peer_ri_accept"} & state.keys():
        r=state["mirror_peer_receipt"]
        require(values["aevp_network"]=="peering" and set(r)=={"created_by_install","network","interfaces","routes"}
                and r["created_by_install"] is True and r["interfaces"]==[state["mirror_peer_ri_init"],state["mirror_peer_ri_accept"]])
        for k in ("interfaces","routes"):
            require(type(r[k]) is list and len(r[k])==len(set(r[k]))==2 and all(identifier(x) for x in r[k]))
        net=r["network"]
        for k,vpc in (("operator",values["apsara_peer_operator_vpc_id"]),("mirror",state["mirror_vpc_id"])):
            obj=net[k]
            require(set(obj)=={"router","table","vpc","cidr"} and obj["vpc"]==vpc and identifier(obj["router"])
                    and identifier(obj["table"]) and IPv4Network(obj["cidr"]))
        require(net==dict(stack=state["mirror_stack_id"],platform="apsara",name=values["cluster_name"],
                          region=values["region"],profile=values["aliyun_profile"],mirror_cidr=values["vpc_cidr"],
                          source=net["operator"]["cidr"],operator=net["operator"],mirror=net["mirror"])
                and net["mirror"]["cidr"]==values["vpc_cidr"]
                and not IPv4Network(net["source"]).overlaps(IPv4Network(net["mirror_cidr"])))
    for k in receipts.keys() & state.keys():
        r=state[k]
        require(type(r) is dict and values)
        if not r:
            continue
        extra={"disk":r["disk"],"mirror":state["mirror_stack_id"],"vpc":state["mirror_vpc_id"]} if k=="mirror_snapshot_receipt" else {"name":r["name"]}
        require(r==dict(extra,id=state[receipts[k]],cluster=values["cluster_name"],region=values["region"],
                        platform=values["cloud_platform"],profile=values["aliyun_profile"]) and all(identifier(v) for v in r.values()))
    if "mirror_secret_ref" in state:
        require(state["mirror_secret_ref"]==values["mirror_init_password"] and state["mirror_secret_ref"].startswith("lease://"))
    if "mirror_vpc_cidr" in state:
        require(state["mirror_vpc_cidr"]==values["vpc_cidr"])
    for k in (built|{"ccm_image_digest"}) & state.keys():
        v=state[k]
        if k.endswith("_digest"):
            require(re.fullmatch("sha256:[a-f0-9]{64}",v))
        elif k.endswith("_sha"):
            require(re.fullmatch("[a-f0-9]{40}",v) and values.get(k.split("_")[0]+"_apsara_sha",v)==v)
        elif k.endswith("_source"):
            require(type(v) is dict and set(v)=={"source_repo","source_tag","source_digest","target_repo","platform","target_digest"}
                    and v["platform"]=="linux/amd64" and all(re.fullmatch("[A-Za-z0-9_./:-]{1,256}",x) for x in v.values())
                    and all(re.fullmatch("sha256:[a-f0-9]{64}",v[d]) for d in ("source_digest","target_digest")))
        else:
            require(identifier(v))
    files=state.get("artifacts",{})
    refs=state.get("objects",{})
    require(type(files) is dict and type(refs) is dict and refs.keys()==files.keys()<=NAMES)
    for name,h in files.items():
        require(re.fullmatch("[a-f0-9]{64}",h) and re.fullmatch("[a-f0-9]{48}",refs[name]))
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
    if type(previous) is dict and "boot_import" in previous and type(current) is dict and "retired_boot_import" in current:
        require(previous["boot_import"]==current["retired_boot_import"] and previous["boot_import"]["id"]==previous["ecs_image_id"])
        previous={k:v for k,v in previous.items() if k not in ("boot_import","ecs_image_id")}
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
        inspect=job["variables"].get("worker_client_action")=="inspect"
        require(bool(state["ownership"]["capa"])==inspect)
        if job["variables"].get("worker_client_action")!="create":
            require("worker_token" in state.get("artifacts",{}))
        require(all(state.get(k) for k in
                ("worker_boot_image_id","mirror_private_vsw_1","mirror_zone_id")))
    if name=="02-import-image.yml":
        require("iso" in state.get("artifacts",{}))
