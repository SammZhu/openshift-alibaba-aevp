"""Use temporary private storage and test keys only. No access to customer files."""
import os
import json
import tempfile
from pathlib import Path
import sys
from cryptography.exceptions import InvalidTag

root=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(root),str(root/"integration"),str(root/"backend"),str(root/"persistence")]
from job_contract import checked_state,inputs
from pilot_artifacts import move,project
from receipts import encode
from pilot_checks import rejected
from pilot_capacity import footprint

with tempfile.TemporaryDirectory() as tmp:
    folder=Path(tmp).resolve()
    key=os.urandom(32)
    state={}
    def job(name,context="job"):
        d=folder/name
        d.mkdir(mode=0o700)
        move(d,folder,context,key,state,True)
        return d
    first=job("first")
    iso=first/"handoff/iso"
    iso.write_bytes(os.urandom(1048577))
    iso.chmod(0o600)
    values=dict(cloud_platform="apsara",region="r",cluster_name="a",aliyun_profile="p",
                mirror_init_password="lease://scope/mirror-password",vpc_cidr="10.0.0.0/16")
    state.update(mirror_init_password="synthetic",iso_path=str(iso),mirror_vpc_cidr=values["vpc_cidr"],
                 worker_boot_image_id="m-1",worker_import=dict(id="m-1",name="worker",cluster="a",profile="p",region="r",platform="apsara"))
    project(state,values,first)
    assert b"synthetic" not in encode(state)
    retired=dict(ecs_image_id="m-1",boot_import=state["worker_import"])
    output=dict(ecs_image_id="",boot_import={},ownership={"cluster_id":"id"})
    project(output,values,first,retired,dict(playbook="playbooks/07-install-cluster.yml"))
    from job_contract import extends
    extends(retired,output)
    assert output["retired_boot_import"]==retired["boot_import"]
    rejected(lambda:project(dict(iso_path="/tmp/other"),values,first))
    rejected(lambda:checked_state(encode(state),dict(values,region="other")))
    rejected(lambda:checked_state(encode(dict(state,objects={"iso":"../x"})),values))
    move(first,folder,"job",key,state,False)
    from job_state import pending_objects
    orphan=folder/"discard"
    def abort():
        with pending_objects() as files:
            orphan.write_bytes(b"temporary")
            files.append(orphan)
            raise ValueError()
    rejected(abort)
    assert not orphan.exists()
    checked_state(encode(state),values)
    second=job("second")
    assert (second/"handoff/iso").read_bytes()==iso.read_bytes()
    (second/"handoff/iso").write_bytes(b"changed")
    rejected(lambda:move(second,folder,"job",key,state,False))
    (second/"handoff/worker_token").symlink_to(iso)
    rejected(lambda:move(second,folder,"job",key,state,False))
    stored=next((folder/"artifacts").glob("*/"+state["objects"]["iso"]))
    altered=bytearray(stored.read_bytes())
    altered[-1]^=1
    stored.write_bytes(altered)
    try:
        job("third")
        raise AssertionError("modified artifact restored")
    except InvalidTag:
        assert not list((folder/"third/handoff").iterdir())
    s=dict(ownership={"capa":{}},worker_boot_image_id="m-1",mirror_private_vsw_1="vsw-test",mirror_zone_id="a")
    register=dict(playbook="12-capa-machinedeployment.yml",variables={})
    rejected(lambda:inputs(register,s))
    s.update(artifacts=dict(worker_token="1"*64))
    inputs(register,s)
    s["ownership"]["capa"]={"uid":"existing"}
    rejected(lambda:inputs(register,s))
    assert footprint(2,2,120,120,400,True,True,True)["diskGiB"]==1400
print("PASS: private encrypted artifacts, import receipts, identity order and disk peak")
