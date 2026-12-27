"""Parse published commands as shell tokens, without executing field commands."""
from pathlib import Path
import re
import shlex
import subprocess
import yaml

root=Path(__file__).resolve().parents[1]
play=yaml.safe_load((root/"site-field.yml").read_text())[0]
conditions=play["tasks"][0]["ansible.builtin.assert"]["that"]
line,=[c for c in conditions if c.startswith("field_action in ")]
actions=set(yaml.safe_load(line.partition(" in ")[2]))
seen=set()
order=[]
for path in ["README.md","lite/README.md","docs/LITE.md"]+["docs/"+name+".md" for name in
        ("OPERATIONS","RH-DEMO-70G","REBUILD-EVIDENCE","DEMO-REBUILD","PILOT-READINESS","MEDIA-TAKEOVER","MEDIA-OPERATIONS","MEDIA-RESILIENCE","MEDIA-ASSURANCE","MEDIA-CONTINUITY","MEDIA-RECOVERY","MEDIA-POOL","MEDIA-BATCH","MEDIA-SYNC","OPERATOR-MEDIA","MEDIA-CACHE","RELEASES","ACCESS","CLOSURE","SITE","DISPATCH","CONTINUITY","READINESS","PILOT","FIELD")]:
    doc=(root/path).read_text()
    for block in re.findall(r"^```(?:sh|bash)\n(.*?)^```",doc,re.M|re.S):
        for raw in block.replace("\\\n"," ").splitlines():
            if not raw.startswith("ansible-playbook "):
                continue
            command=shlex.split(raw)
            for token in command:
                if token.endswith(".yml") and "=" not in token and "$" not in token:
                    base = root
                    if path == "docs/OPERATIONS.md" and token in {"observe.yml", "observe-install.yml", "vault-install.yml"}:
                        assert block.startswith("cd ~/aevp-archive/dr-center || exit 1\n")
                        base = root / "ansible/dr"
                    assert (base/token.removeprefix("@")).is_file(),(path,token)
            if "site-field.yml" in command:
                action,=[x.split("=",1)[1] for x in command if x.startswith("field_action=")]
                assert action in actions and "@$FIELD_VARS" in command,(path,action)
                seen.add(action)
                if path=="docs/ACCESS.md":
                    order.append(action)
assert actions==seen,actions-seen
assert order[-7:]==["prove-jobs","cluster-health","sign-measurements","index-evidence","evidence","attest","countersign"]
import json
doc=(root/"docs/OPERATOR-MEDIA.md").read_text()
example=json.loads(re.findall(r"^```json\n(.*?)^```",doc,re.M|re.S)[0])
assert example["digest"] == json.loads((root/"backend/ocp-tools.json").read_bytes())["4.20.50"]["arm64"]["oc"][0]
assert "media_policy=" in doc and "media_tenant=north" in doc and "media_worker_id=" in doc
batch=(root/"docs/MEDIA-BATCH.md").read_text()
example=yaml.safe_load(re.findall(r"^```yaml\n(.*?)^```",batch,re.M|re.S)[0])
assert set(example)=={"media_"+key for key in ("tenant","output","capacity","reserve","targets","tools","archives")}
assert all(t["version"] in json.loads((root/"backend/ocp-tools.json").read_text()) for t in example["media_targets"])
assert 'media-batch.yml -e "@$BATCH_VARS"' in batch and "media_batch_north=$BATCH_FILE" in batch
assert "media_batch_north" in (root/"backend/service.yml").read_text()
pool=(root/"docs/MEDIA-POOL.md").read_text()
policy=json.loads((root/"backend/media-pool.example.json").read_text())
assert not policy["cleanup"] and set(policy["tenants"])=={"north","south"}
commands=[shlex.split(line) for line in pool.splitlines() if line.startswith("ansible-playbook ")]
assert any("media_inventory=rebuild" in c and "media_tenant=north" in c and "portal_runtime=Operator" in c for c in commands)
assert all("media_pool=$POOL" in c for c in commands if "media-batch.yml" in c or
           ("portal.yml" in c and not any(a.startswith("portal_action=") for a in c)))
for name in ("backend/service.yml","media-batch.yml","backend/media-inventory.yml"):
    assert "AEVP_MEDIA_POOL" in (root/name).read_text()
assert "'rebuild'" in (root/"backend/media-inventory.yml").read_text()
recovery=(root/"docs/MEDIA-RECOVERY.md").read_text()
examples=[shlex.split(line) for line in recovery.replace(chr(92)+chr(10)," ").splitlines() if line.startswith("ansible-playbook ")]
transfers=[c for c in examples if "media-handoff.yml" in c]
assert len(transfers)==3
for cmd,action in zip(transfers,["export","verify","rebuild"]):
    assert {"handoff_action="+action,"media_tenant=north","public_replica=$PUBLIC_COPY","apsara_replica=$APSARA_COPY","handoff_trust=$HANDOFF_TRUST"}<=set(cmd)
    assert ("handoff_key=$HANDOFF_KEY" in cmd)==(action=="export")
    assert ("handoff_destination=$RESTORED" in cmd)==(action=="rebuild")
assert any("management-rebuild.yml" in c and "recovery_manifest_sha256=$MANIFEST_SHA256" in c for c in examples)
assert any("portal.yml" in c and "media_replicas=2" in c and "media_pool=$POOL" in c for c in examples)
for name in ["media-handoff.yml","management-rebuild.yml","persistence/management-rebuild.yml"]:
    assert yaml.safe_load((root/name).read_text())
guide=(root/"docs/MEDIA-CONTINUITY.md").read_text()
commands=[shlex.split(line) for line in guide.replace(chr(92)+chr(10)," ").splitlines() if line.startswith("ansible-playbook ")]
assert any({"media-dependencies.yml","@$CONTINUITY","media_tenant=north","cluster_source=$SOURCE",
            "cluster_signer=$SIGNER","cluster_revision=$REVISION"}<=set(c) for c in commands)
assert any({"portal.yml","media_pool=$POOL","@$CONTINUITY"}<=set(c) for c in commands)
example=yaml.safe_load((root/"backend/media-continuity.example.yml").read_text())["media_continuity"]["north"]
assert set(example["feed"]["clusters"])==set(yaml.safe_load(guide.split("```json")[1].split("```")[0]))
assert {"oncall","audit"}==set(example["subscriptions"])
assert "AEVP_CONTINUITY" in (root/"backend/service.yml").read_text()
assert "backend/media_continuity.py" in (root/"backend/continuity.yml").read_text()
assurance=(root/"docs/MEDIA-ASSURANCE.md").read_text()
commands=[set(shlex.split(line)) for line in assurance.replace(chr(92)+chr(10)," ").splitlines() if line.startswith("ansible-playbook ")]
for required in [
    {"media-dependencies.yml","@$ASSURANCE","@$READER","cluster_signer=$SIGNER","cluster_revision=$REVISION","media_tenant=north"},
    {"media-checkpoint.yml","@$ASSURANCE","checkpoint_signer=$WITNESS","approved_sha256=$APPROVED","cluster_revision=$REVISION","media_tenant=north"},
    {"portal.yml","media_pool=$POOL","@$ASSURANCE"},
    {"portal.yml","media_measurements=$MEASUREMENTS"},
    {"verify-operator-media.yml","media_file_count=10000"}]:
    assert any(required<=args for args in commands),required
sample=yaml.safe_load((root/"backend/media-assurance.example.yml").read_text())["media_continuity"]["north"]
assert set(sample["feed"]["clusters"])==set(sample["acm"]["bindings"])
assert set(yaml.safe_load((root/"backend/acm-reader.example.yml").read_text())["acm_reader"])=={"origin","ca","token"}
for file,keyword in [("backend/service.yml","AEVP_MEDIA_MEASUREMENTS"),("metadata.yml","media_file_count"),
                     ("media-dependencies.yml","backend/media_acm.py"),("media-checkpoint.yml","backend/media_checkpoint.py")]:
    assert keyword in (root/file).read_text()
guide=(root/"docs/MEDIA-RESILIENCE.md").read_text()
commands=[set(shlex.split(line)) for line in guide.replace(chr(92)+chr(10)," ").splitlines() if line.startswith("ansible-playbook ")]
for action in ("archive","inspect","recover"):
    required={"media-witness.yml","@$ASSURANCE","media_tenant=north","witness_action="+action,
              "witness_copy=$OFFSITE","cluster_revision=$REVISION"}
    if action=="recover":
        required.update({"witness_restore=$NEW_WITNESS","witness_digest=$WITNESS_DIGEST"})
    assert any(required<=cmd for cmd in commands)
for required in [{"verify-operator-media.yml","media_relay=relay1","$RELAY_INVENTORY"},
                 {"media-reconcile.yml","public_replica=$PUBLIC_COPY","apsara_replica=$APSARA_COPY",
                  "handoff_trust=$HANDOFF_TRUST","reconciliation_report=$COMPARISON"},
                 {"portal.yml","media_pool=$POOL","@$ASSURANCE","media_measurements=$MEASUREMENTS"}]:
    assert any(required<=cmd for cmd in commands)
assert sample["perSecond"]==2
relay=yaml.safe_load(guide.split("```yaml")[1].split("```")[0])
assert relay["all"]["children"]["aevp_relays"]["hosts"]["relay1"]["ansible_connection"]=="ssh"
guide=(root/"docs/MEDIA-TAKEOVER.md").read_text()
commands=[set(shlex.split(line)) for line in guide.splitlines() if line.startswith("ansible-playbook ")]
watch,copy,switch=[yaml.safe_load(block) for block in re.findall(r"^```yaml\n(.*?)^```",guide,re.M|re.S)]
for book,inputs in [("media-watch.yml",watch),("media-transfer.yml",copy),("media-cutover.yml",switch)]:
    assert inputs["media_tenant"]=="north" and yaml.safe_load((root/book).read_text())
    assert all(k in (root/book).read_text() for k in inputs)
assert any({"media-watch.yml","@$WATCH"}<=c for c in commands)
assert any({"media-transfer.yml","@$TRANSFER","transfer_host=manager-b","transfer_epoch=$EPOCH","share_receipt=$SIGNED_SHARE","share_trust=$PEER_TRUST"}<=c for c in commands)
for mode in ("plan","approve","switch","recover","rollback"):
    cmd,=[c for c in commands if {"media-cutover.yml","@$SWITCH","switch_action="+mode}<=c]
    assert ("switch_signer=$REVIEW_KEY" in cmd)==(mode=="approve")
    assert ("approved_plan=$DIGEST" in cmd)==(mode!="plan")
assert any({"media-handoff.yml","media_route=$ROUTE","handoff_action=verify","handoff_trust=$HANDOFF_TRUST"}<=c for c in commands)
pilot=(root/"docs/PILOT-READINESS.md").read_text()
calls=[set(shlex.split(line)) for line in pilot.splitlines() if line.startswith("ansible-playbook ")]
for args in ({"pilot-readiness.yml","@config/pilot.example.yml","pilot_output=$REPORTS/pilot.json"},
             {"media-share.yml","$PEERS","share_peer=manager-b","share_receipt=$SHARE","@$TRANSFER"},
             {"media-share.yml","share_peer=localhost","share_mode=Simulation","share_receipt=$SIMULATION"}):
    assert any(args<=cmd for cmd in calls)
for action,extra in {
    "sign":{"share_receipt=$SHARE","signed_receipt=$SIGNED_SHARE","custody_expected=$PAIR_DIGEST","custody_trust=$PEER_TRUST","custody_signer=$PEER_KEY"},
    "verify":{"share_receipt=$SIGNED_SHARE","custody_expected=$PAIR_DIGEST","custody_trust=$PEER_TRUST"},
    "preserve":{"media_route=$ROUTE","audit_head=$HEAD_DIGEST","switch_trust=$SWITCH_TRUST","custody_root=$VAULT","custody_expected=$PREVIOUS","custody_trust=$ARCHIVE_TRUST","custody_signer=$ARCHIVE_KEY"},
    "inspect":{"custody_root=$VAULT","custody_expected=$ANCHOR","custody_trust=$ARCHIVE_TRUST"}}.items():
    cmd, = [c for c in calls if {"media-custody.yml","media_tenant=north","custody_action="+action}<=c]
    assert extra<=cmd and any(k.startswith("custody_signer=") for k in cmd)==(action in ("sign","preserve"))
assert any({"media-schedule.yml","watch_mode=observer","schedule_action=render","watch_config=$SENTINEL"}<=cmd for cmd in calls)
assert any({"media-watch.yml","watch_mode=observer","@$SENTINEL"}<=cmd for cmd in calls)
demo = (root/"docs/DEMO-REBUILD.md").read_text()
for action,path,options in (("plan","plan",set()),("stage","staged",{"kit_directory=$KIT","kit_parent=$KIT_PARENT","kit_sha256=$KIT_SHA"}),
                            ("verify","verified",{"kit_directory=$RESTORED","kit_sha256=$KIT_SHA"})):
    assert any(options|{"demo-rebuild.yml","demo_action="+action,"media_tenant=north","demo_arch=$DEMO_ARCH",
               "demo_report=$REPORTS/"+path+".json"}<=set(shlex.split(line)) for line in demo.splitlines() if line.startswith("ansible-playbook "))
for step in ("preview","register","recover"):
    cmd, = [c for c in calls if {"media-ledger.yml","media_tenant=north","ledger_action="+step}<=c]
    assert {"ledger_root=$LEDGER","custody_root=$VAULT","custody_trust=$ARCHIVE_TRUST","ledger_previous=$LEDGER_PREVIOUS"}<=cmd
    assert ("approved_anchor=$ANCHOR" in cmd)==(step!="preview")
assert any({"media-custody.yml","custody_action=rotate","custody_signer=$ARCHIVE_KEY","next_trust=$NEW_TRUST",
            "next_signer=$NEW_KEY","custody_expected=$ANCHOR"}<=c for c in calls)
evidence=(root/"docs/REBUILD-EVIDENCE.md").read_text()
vars_file=yaml.safe_load(evidence.split("```yaml")[1].split("```")[0])
assert set(vars_file["evidence"])==set("arch revision kit proof builder witness before after".split())
entries=[set(shlex.split(line)) for line in evidence.splitlines() if line.startswith("ansible-playbook ")]
for step,required in {"attest":{"kit_directory=$KIT","evidence_signer=$BUILD_KEY"},
    "verify":{"kit_directory=$RESTORED"},"before":{"readiness_report=$BEFORE","approved_report=$BEFORE_SHA"},
    "after":{"readiness_report=$AFTER","approved_report=$AFTER_SHA"},"compare":set()}.items():
    cmd, = [c for c in entries if {"demo-evidence.yml","@$EVIDENCE","evidence_action="+step}<=c]
    assert required<=cmd
    assert ("evidence_signer=$ASSESSOR_KEY" in cmd)==(step in ("before","after"))
    assert ("evidence_signer=$BUILD_KEY" in cmd)==(step=="attest")
for action in ("render","enable","status","stop"):
    assert any({"media-schedule.yml","schedule_action="+action,"watch_config=$WATCH","media_tenant=north"}<=cmd for cmd in calls)
for action in ("preview","prune"):
    call,=[cmd for cmd in calls if {"media-notifications.yml","notification_action="+action,"@$WATCH"}<=cmd]
    assert ("approved_retention=$RETENTION" in call)==(action=="prune")
for action,extra in {"stage":set(),"challenge":{"switch_challenge=$CHALLENGE"},
                     "renew":{"challenge_digest=$CHALLENGE_DIGEST","extension_seconds=7200","switch_signer=$REVIEW_KEY","switch_extension=$EXTENSION"},
                     "activate":{"switch_extension=$EXTENSION"},"audit":{"audit_head=$HEAD_DIGEST"}}.items():
    assert any(extra|{"media-cutover.yml","switch_action="+action,"@$SWITCH","approved_plan=$DIGEST"}<=cmd for cmd in calls)
guide=(root/"docs/MEDIA-OPERATIONS.md").read_text()
commands=[set(shlex.split(line)) for line in guide.replace(chr(92)+chr(10)," ").splitlines() if line.startswith("ansible-playbook ")]
for mode in ("plan","approve","apply"):
    required={"media-remedy.yml","@$REMEDY","remedy_action="+mode}
    if mode=="approve":
        required.update({"approved_plan=$APPROVED_PLAN","remedy_signer=$REVIEW_KEY"})
    assert any(required<=args for args in commands)
options=yaml.safe_load(guide.split("```yaml")[1].split("```")[0])
assert set(options)=={"media_tenant","public_replica","apsara_replica","public_donor","apsara_donor",
                     "handoff_trust","remedy_trust","remedy_request","remedy_approval","remedy_destination"}
assert any({"media_rounds=2","media_cut=true","media_mib=16","verify-operator-media.yml"}<=args for args in commands)
assert sample["backlog"]["attempts"]==10 and "Checkpoint" in sample["subscriptions"]["oncall"]
compact=(root/"docs/RH-DEMO-70G.md").read_text()
for entry in ("README.md","docs/OPERATIONS.md","docs/LITE.md","lite/README.md","docs/PILOT-READINESS.md","docs/DEMO-REBUILD.md","docs/REBUILD-EVIDENCE.md"):
    assert "RH-DEMO-70G.md" in (root/entry).read_text(),entry
compact_calls=[shlex.split(line) for line in compact.splitlines() if line.startswith("ansible-playbook ")]
assert compact_calls==[["ansible-playbook","-i","localhost,","demo-lite-sizing.yml","-e",spec]
                       for spec in ("@docs/rh-demo-70g.example.yml","@$SIZING")]
manifest=yaml.safe_load((root/"lite/aevp-lite.yaml").read_text())["spec"]
for block in re.findall(r"\x60{3}sh\n(.*?)\x60{3}",compact,re.S):
    subprocess.run(["bash","-n"],input=block,text=True,check=True)
lock=yaml.safe_load((root/"standalone/postgresql.yml").read_text())
pg_ref=lock["repository"]+"@"+lock["index"]
pg_images=[c["image"] for c in manifest["initContainers"]+manifest["containers"] if c["name"] in ("pg-socket","pg16")]
assert pg_images==[pg_ref,pg_ref]
extract,=[line for line in compact.splitlines() if line.startswith('PG_IMAGE="$(')]
assert shlex.split(extract[len('PG_IMAGE="$('):-2])==[
    "awk",r'$1=="image:" && $2 ~ /^registry[.]redhat[.]io\/rhel9\/postgresql-16@sha256:/ {print $2}',
    "aevp-lite.yaml","|","sort","-u"]
portal=next(c for c in manifest["containers"] if c["name"]=="portal")
assert portal["ports"]==[dict(hostIP="127.0.0.1",hostPort=8765,containerPort=8765)]
assert 'ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:8765:127.0.0.1:8765 "$DEMO"' in compact
ssh_calls=[shlex.split(line) for line in compact.replace(chr(92)+chr(10)," ").splitlines() if line.startswith("ssh ")]
first_contact,=[cmd for cmd in ssh_calls if "StrictHostKeyChecking=ask" in cmd]
assert first_contact[-1]=="node" and {"HostKeyAlgorithms=ssh-ed25519","ForwardAgent=no",
    "PreferredAuthentications=publickey","UpdateHostKeys=no"}<=set(first_contact)
assert "rpm -q podman" in compact
assert ["ssh","-o","BatchMode=yes","-o","StrictHostKeyChecking=yes","-o","ForwardAgent=no","node"] in ssh_calls
jump,=[cmd for cmd in ssh_calls if "-J" in cmd]
assert jump==["ssh","-J","rh-demo-bastion","-N","-o","ForwardAgent=no","-o","ExitOnForwardFailure=yes",
              "-L","127.0.0.1:8765:127.0.0.1:8765","rh-demo-node"]
assert "{{json .RepoDigests}}" in compact and 'podman run --rm --network=none --pull=never --entrypoint=/usr/bin/postgres "$PG_IMAGE" --version' in compact
assert 'mktemp -d /tmp/aevp-portal.XXXXXXXX' in compact
assert '-L "$SOCK_DIR/port:127.0.0.1:8765" node' in compact
assert '-L "127.0.0.1:8765:$SOCKET_PATH" rh-demo-bastion' in compact
assert "/api/v1/workspace" in compact and "401" in compact
kit_readme=(root/"lite/README.md").read_text()
assert kit_readme.index("podman pod stop -t 30 aevp-lite") < kit_readme.index("podman ps -a --pod --filter pod=aevp-lite") < kit_readme.index("podman pod start aevp-lite")
for block in re.findall(r"\x60{3}sh\n(.*?)\x60{3}",kit_readme,re.S):
    subprocess.run(["bash","-n"],input=block,text=True,check=True)
assert "podman kube down" not in compact and "podman system prune" not in compact
lifecycle=(root/"docs/LITE-LIFECYCLE.md").read_text()
for entry in ("README.md","docs/OPERATIONS.md","docs/LITE.md","docs/RH-DEMO-70G.md","lite/README.md"):
    assert "LITE-LIFECYCLE.md" in (root/entry).read_text()
for block in re.findall(r"`{3}sh\n(.*?)`{3}",lifecycle,re.S):
    subprocess.run(["bash","-n"],input=block,text=True,check=True)
commands=[shlex.split(line) for line in lifecycle.splitlines() if line.startswith("ansible-playbook ")]
assert all(cmd[:3]==["ansible-playbook","-i","localhost,"] for cmd in commands)
assert [cmd[3] for cmd in commands]==["lite-build.yml"]+["lite-trial.yml"]*2+["lite-service.yml"]*2+[
    "ocp-media.yml"]*2+["lite-trial.yml"]*3+["lite-service.yml","lite-trial.yml"]
assert {"lite_trial=true","projects_root=$PROJECTS_ROOT"}<=set(commands[0])
for i,action in zip((1,2,7,8,9,11),("create","probe","cache","run","interrupt","restart")):
    assert {"trial_id=$TRIAL_ID","expected_arch=amd64","trial_action="+action}<=set(commands[i])
    assert i<7 or "ocp=4.20.50" in commands[i]
for i,action in zip((3,4,10),("install","check","restart")):
    assert {"lite_name=$INSTANCE","lite_id=$POD_ID","lite_action="+action}<=set(commands[i])
assert "enable_linger=true" in commands[3]
for i in (5,6):
    assert {"tool_arch=amd64","ocp=4.20.50","fetch_tools=false"}<=set(commands[i])
    assert ("media_seed=$SEED" in commands[i])==(i==5)
print("PASS: documented playbooks and",len(actions),"field actions")
