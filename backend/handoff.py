"""Compile a bounded projection for review only. No credential values or arbitrary extra-vars."""
from ipaddress import IPv4Network
import json
from pathlib import Path
import re

from delivery import require
from readiness import fingerprint

INVENTORY = "667800fa09d9507a6f7929a930fcc4268ad9436c6949bb58d0b2da6565c18f2f"
FIELDS = ("cluster_name base_domain openshift_version region installation_method system_disk_size "
          "mirror_enabled mirror_data_disk_size agent_iso_build install_disk_size system_disk_category "
          "control_plane_count ccm_enabled csi_disk_enabled csi_nas_enabled worker_namespace "
          "worker_warn_before_seconds worker_renew_before_seconds").split()


def project(doc):
    plan = doc["result"]["deployment"]
    outputs = []
    for item,goal in zip(plan["items"],doc["request"]["targets"],strict=True):
        cloud = item["route"]["domain"]
        private = cloud=="apsara"
        v = {name:goal["config"][name] for name in FIELDS}
        network = IPv4Network(item["vpc"])
        subnets = list(network.subnets(new_prefix=20))
        v.update(cloud_platform=cloud,worker_zone_count=goal["zone"],replicas_per_zone=goal["rep"],
                 worker_instance_type=item["machine"]["spec"]["template"]["spec"]["instanceType"],
                 vpc_cidr=str(network),public_subnet_cidr=str(subnets[0]),private_subnet_cidr=str(subnets[1]),
                 private_subnet_cidr2=str(subnets[2]),private_subnet_cidr3=str(subnets[3]),
                 mirror_private_ip=str(subnets[1][4]),rendezvous_ip=str(subnets[1][5]),ingress_vip=str(subnets[1][6]),
                 compute_count=0,teardown_confirmed=False,keep_image=True,oadp_enabled=False)
        entry = "site-apsara" if private else "site-agent" if v["installation_method"]=="Agent-based" else "site"
        outputs.append(dict(account=doc["account"],name=item["name"],domain=cloud,executor=item["route"]["executor"],
                            source=plan["pins"]["source"],inventory=INVENTORY,network=item["network"],
                            hubMode=doc["request"]["hubMode"],footprint=item["peak"],
                            budgetFen=doc.get("budget",{}).get("monthlyFen",doc["result"]["monthlyFen"]),variables=v,stages=item["stages"],
                            diskTest=item["diskTest"],estimateFen=next(r["hourlyFen"]*720 for r in doc["result"]["targets"] if r["name"]==item["name"]),
                            playbooks=[entry+".yml"]+([] if private else ["site-post.yml"])))
    return outputs


def render(target, site):
    """Validate local placement without allowing replacement of frozen sizing or security controls."""
    private = target["domain"]=="apsara"
    site=dict(site)
    profile=site.pop("profile",None)
    network=target["network"]
    require(network in (("helper","peering") if private else ("jump",)))
    route={}
    if private:
        for key,prefix in ({"existing_vpc_id":"vpc","existing_vswitch_id":"vsw"} if network=="helper"
                           else {"apsara_peer_operator_vpc_id":"vpc"}).items():
            value=site.pop(key,"")
            require(re.fullmatch(prefix+"-[a-zA-Z0-9-]{1,60}",value))
            route[key]=value
    keys = {"base_domain","region","zones","oss_bucket","aliyun_profile","control_plane_type"}
    require(site.keys()==keys|({"apsara_oss_endpoint","apsara_image_id","mirror_instance_type"} if private else set()))
    data = target["variables"].copy()
    require(data.keys()==set(FIELDS)|set(("cloud_platform worker_zone_count replicas_per_zone worker_instance_type "
            "vpc_cidr public_subnet_cidr private_subnet_cidr private_subnet_cidr2 private_subnet_cidr3 "
            "mirror_private_ip rendezvous_ip ingress_vip compute_count teardown_confirmed keep_image oadp_enabled").split()))
    require(all(type(v) in (bool,int) or type(v) is str and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,120}",v)
                for v in data.values()))
    require(data["teardown_confirmed"] is False and data["keep_image"] is True and data["oadp_enabled"] is False)
    require(target["domain"] in ("public","apsara") and target["executor"] in ("Local","AAP"))
    require(data["cluster_name"]==target["name"] and data["cloud_platform"]==target["domain"])
    require(private or data["region"]==site["region"])
    require(re.fullmatch("[a-z][a-z0-9-]{1,47}",site["region"]))
    require(re.fullmatch("[a-z0-9][a-z0-9-]{1,61}[a-z0-9]",site["oss_bucket"]))
    require(re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_-]{0,62}",site["aliyun_profile"]))
    for k in ("base_domain","apsara_oss_endpoint"):
        if k in site:
            require(len(site[k])<=253 and "." in site[k] and all(
                re.fullmatch("[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?",part) for part in site[k].split(".")))
    for k in ("control_plane_type","mirror_instance_type","apsara_image_id"):
        if k in site:
            require(re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9.-]{1,79}",site[k]))
    zones = site["zones"]
    require(isinstance(zones,list) and data["worker_zone_count"]<=len(zones)<=3 and len(set(zones))==len(zones)
            and all(re.fullmatch("[a-z0-9][a-z0-9-]{1,62}",zone) for zone in zones))
    data.update({k:v for k,v in site.items() if k!="zones"})
    slots=zones*3 if private and len(zones)==1 else zones+[""]*(3-len(zones))
    require(slots[1])
    data.update(dict(zip(("zone","zone2","zone3"),slots,strict=True)))
    data["aevp_worker_peak"]={z:data["replicas_per_zone"]+int(i==0)
                              for i,z in enumerate(zones[:data["worker_zone_count"]])}
    if profile is not None:
        data=complete(data,profile,target)
        data.update(route)
        data.update(aevp_network=network,enable_jump_host=not private,worker_system_disk_size=40,
                    aevp_installer_sha=target["source"])
    return data


def complete(data,profile,target):
    """Resolve all group_vars fields without executing templates or materializing secrets."""
    domain=target["domain"]
    private=domain=="apsara"
    require(isinstance(profile,dict) and set(profile)==({"owner","organization","group","endpoints"} if private else {"owner"}))
    require(all(re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_-]{1,63}",v)
                for k,v in profile.items() if k!="endpoints"))
    defaults=json.loads((Path(__file__).resolve().parents[1]/"fixtures"/(domain+"-defaults.json")).read_bytes())
    require(not set(defaults).intersection(data))
    data.update(defaults)
    name=data["cluster_name"]
    ref="lease://"+target["account"]+"/"+name+"/"
    data.update(compute_type=data["worker_instance_type"],repo_root="workspace/project",
                output_dir="workspace/output/"+name,oss_cli_argv=data["oss_cli"].split(),
                mirror_oss_object="mirror-tarballs/"+name+"-"+data["openshift_version"]+".tar",
                aevp_profile=profile,aevp_mode="ReviewOnly",aevp_cloud_identity=ref+"cloud",
                mirror_init_password=ref+"mirror-password")
    for field in ("pull_secret_file","ssh_pub_key_file","ssh_priv_key_file","offline_token_file"):
        data[field]=ref+field
    if private:
        required={"ROS","ECS","VPC","RAM","CLOUDDNS"}
        if data["ccm_enabled"]:
            required.add("SLB")
        if data["csi_nas_enabled"]:
            required.add("NAS")
        endpoints=profile["endpoints"]
        require(set(endpoints)==required)
        for host in endpoints.values():
            require(len(host)<=253 and "." in host and all(
                re.fullmatch("[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?",part) for part in host.split(".")))
        data["cloud_env"]=dict(CLOUD_PLATFORM=domain,AK=ref+"ak",SK=ref+"sk",REGION=data["region"],
                ORG_ID=profile["organization"],RG_ID=profile["group"],HTTP_PROXY="",HTTPS_PROXY="",
                **{"ENDPOINT_"+k:endpoints.get(k,"") for k in required|{"SLB","NAS"}})
        data["_oss_pub_endpoint"]=data["_oss_int_endpoint"]=data["apsara_oss_endpoint"]
    else:
        data.update(oadp_region=data["region"],oadp_oss_bucket="openshift-backup-"+name,
                    _oss_pub_endpoint="oss-"+data["region"]+".aliyuncs.com",
                    _oss_int_endpoint="oss-"+data["region"]+"-internal.aliyuncs.com")
    require(data["control_plane_count"]==3 and data["compute_count"]==0 and data["cluster_topology"]=="ha")
    require(data["installation_method"] in (("Agent-based",) if private else ("Assisted","Agent-based")))
    require(data["worker_warn_before_seconds"]>data["worker_renew_before_seconds"]>0)
    require(data["system_disk_size"]>=data["install_disk_size"]>0)
    return data


def scope(receipt, target):
    return dict(account=target["account"],frozen=receipt["frozen"],execution=receipt["execution"],
                attempt=receipt["attempt"],name=target["name"],domain=target["domain"],executor=target["executor"],
                target=fingerprint(target),receipt=fingerprint(receipt))


def validate_meter(meter,scope,captured,demand):
    from datetime import datetime,timezone
    require(isinstance(meter,dict) and set(meter)-{"source"}=={"domain","cycle","resources","pages"})
    if "source" in meter:
        require(meter["source"]=={"public":"AlibabaSDK","apsara":"ApsaraRPC"}[scope["domain"]]
                and 1<=meter["resources"]<=60
                and meter["pages"]==1+meter["resources"]*(2 if scope["domain"]=="public" else 1))
    require(meter["domain"]==scope["domain"] and type(captured) is int
            and meter["cycle"]==datetime.fromtimestamp(captured,timezone.utc).strftime("%Y-%m"))
    require(type(demand) is list and len(demand)==6 and all(type(n) is int and n>=0 for n in demand))
    require(type(meter["resources"]) is int and demand[0]+demand[4]+demand[5]<=meter["resources"]<=50000)
    require(type(meter["pages"]) is int and 2<=meter["pages"]<=128)
