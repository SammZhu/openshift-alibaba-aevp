"""Compile a bounded projection for review only. No credential values or arbitrary extra-vars."""
from ipaddress import IPv4Network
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
                            source=plan["pins"]["source"],inventory=INVENTORY,variables=v,
                            playbooks=[entry+".yml"]+([] if private else ["site-post.yml"])))
    return outputs


def render(target, site):
    """Validate local placement without allowing replacement of frozen sizing or security controls."""
    private = target["domain"]=="apsara"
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
    data.update(dict(zip(("zone","zone2","zone3"),zones+[""]*(3-len(zones)),strict=True)))
    return data


def scope(receipt, target):
    return dict(account=target["account"],frozen=receipt["frozen"],execution=receipt["execution"],
                attempt=receipt["attempt"],name=target["name"],domain=target["domain"],executor=target["executor"],
                target=fingerprint(target),receipt=fingerprint(receipt))
