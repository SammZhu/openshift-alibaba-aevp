"""Smoke test the same Podman transport used by the Portal without a Portal database."""
import json
from pathlib import Path
import platform
import sys

sys.path.insert(0,str(Path("backend").resolve()))
import ee
import field_tools
import releases

image = sys.argv[1]
arch = json.loads(Path("src/architecture.json").read_bytes())["aliases"][platform.machine().lower()]
import hashlib
play = hashlib.sha256(json.dumps([Path("backend",f).read_text() for f in ("deploy-local.yml","deploy-stage.yml")],
                                 separators=(",",":")).encode()).hexdigest()
for domain in ("public","apsara"):
    item = dict(route=dict(executor="Local",template=None,domain=domain,inventory=domain+"-lab"),
                targetArch=arch, compatibility=releases.decision(releases.center(),"4.20.50",arch,domain,"Agent-based","Local",{}),
                toolchain=field_tools.selection("4.20.50",arch,"CatalogOnly"), method="Agent-based", version="4.20.50", region="apsara-lab" if domain=="apsara" else "cn-hangzhou",
                ccm=True,workers=2,pools=[dict(replicas=2)],diskTest=False,
                stages=[["platform-versions"],["05-verify-mirror" if domain=="public" else "apsara/mirror-build/05"],
                        ["platform-security-audit"],["08a-capi-core"],["platform-worker-client","12"],["platform-acceptance"]])
    item["driver"]=dict(apiVersion="csi.alibabacloud.com/v1alpha1",kind="AlibabaCloudCSIDriver",
                        spec=dict(disk=dict(enabled=True),nas=dict(enabled=False)))
    item["machine"]=dict(kind="AlibabaCloudMachineTemplate",spec=dict(template=dict(spec=dict(regionID=item["region"]))))
    changes=[]
    fields = dict(simulation=True,play=play,cluster=item,runtime_digest=image[7:],checkpoint=0,intent="a"*64)
    assert ee.run(image,arch,fields,lambda:False,lambda *x:changes.append(x)) == "Passed"
    assert changes == [(None,6,"Running")]
for bad in (dict(simulation=False),dict(play="0"*64),
            dict(cluster=dict(item,compatibility={})),
            dict(cluster=dict(item,version="4.20.49")),
            dict(cluster=dict(item,toolchain=dict(item["toolchain"],digest="0"*64)))):
    try:
        result = ee.run(image,arch,dict(fields,**bad),lambda: False,lambda *a:None)
        assert result != "Passed"
    except ValueError:
        pass
print("NOT_TESTED",arch,image)

# Exercise the versioned probe through the immutable image, not the host launcher.
import check_protocol
before = dict(target="public-lab",domain="public",completed=5,provider="Local",simulation=True)
values = dict(simulation=True,target="public-lab",domain="public",stage=5,workers=2,fault=False,
              pipeline_inputs=dict(cluster_name="public-lab",workers=2),
              operations=[dict(identifier="s5-00",stage=5,
                               playbook="ansible/playbooks/platform-health.yml",variables={})],
              state_before=before,state_after=dict(before,completed=6))
reply = check_protocol.dispatch(values,dict(image=image,arch=arch),lambda:False)
assert reply["passed"] and reply["state"] == values["state_after"]
assert any(e.get("node") == "s5-00" for e in reply["events"])
