"""The same deterministic review directory verification for admission and field checks."""
import hashlib
import json
import yaml

import handoff
from delivery import regular,require
from readiness import fingerprint as digest
from src.evidence import unique


class StrictLoader(yaml.SafeLoader):
    def construct_mapping(self,node,deep=False):
        data=super().construct_mapping(node,deep)
        require(len(node.value)==len(data))
        return data


def verify_directory(folder,subject,target,config):
    request=json.loads(regular(folder/"request.json",16384),object_pairs_hook=unique)
    inventory=regular(folder/"inventory.yml",65536)
    values=yaml.load(regular(folder/"group_vars/all.yml",65536),Loader=StrictLoader)
    require(isinstance(values,dict) and isinstance(request,dict))
    require(hashlib.sha256(inventory).hexdigest()==handoff.INVENTORY==target["inventory"])
    require(digest(request)==digest(dict(scope=request["scope"],source=target["source"],playbooks=target["playbooks"],
                          config=config,live=False,verdict="NOT_TESTED")))
    require(subject==digest(request["scope"]) and config==digest([request["scope"],handoff.INVENTORY,values]))
    names=["base_domain","region","oss_bucket","aliyun_profile","control_plane_type"]
    if target["domain"]=="apsara":
        names.extend(["existing_vpc_id","existing_vswitch_id"] if target["network"]=="helper"
                     else ["apsara_peer_operator_vpc_id"])
        names.extend(["apsara_oss_endpoint","apsara_image_id","mirror_instance_type"])
    placement={k:values[k] for k in names}
    placement["profile"]=values["aevp_profile"]
    placement["zones"]=list(dict.fromkeys(values[k] for k in ("zone","zone2","zone3") if values[k]))
    require(digest(handoff.render(target,placement))==digest(values))
    return values
