"""Fixed non-root entry. Return only the contiguous stages verified by Ansible."""
import hashlib
import json
import os
from pathlib import Path
import re
import platform
import subprocess
import sys
import tempfile


def run():
    data = sys.stdin.buffer.read(65537)
    if not data or len(data)>65536 or os.getuid()!=1001:
        raise ValueError()
    fields = json.loads(data)
    if fields.get("op")=="pipeline-check-v1":
        sys.path.insert(0,"/opt/check")
        import check_protocol
        print(json.dumps(check_protocol.execute(fields,["/opt/ee/bin/ansible-playbook"])),flush=True)
        return 0
    single = fields.pop("lite_step",False)
    if type(single) is not bool:
        raise ValueError()
    if set(fields) != {"simulation","intent","cluster","checkpoint","runtime_digest","play"}:
        raise ValueError()
    content = [Path(name).read_text() for name in ("deploy-local.yml","deploy-stage.yml")]
    if fields.pop("play") != hashlib.sha256(json.dumps(content,separators=(",",":")).encode()).hexdigest():
        raise ValueError()
    if fields["simulation"] is not True or not re.fullmatch("[a-f0-9]{64}",fields["intent"]):
        raise ValueError()
    if any(marker in json.dumps(fields) for marker in ("{{","{%","{#")):
        raise ValueError()
    count = fields["checkpoint"]
    if type(count) is not int or not 0 <= count < 6:
        raise ValueError()
    with tempfile.TemporaryDirectory(dir="/tmp") as home:
        env = dict(AEVP_OFFLINE_STS="required",HOME=home,TMPDIR=home,LANG="C.UTF-8",PATH="/opt/ee/bin:/usr/bin:/bin",
                   ANSIBLE_PYTHON_INTERPRETER=sys.executable,ANSIBLE_LOCAL_TEMP=home+"/tmp",
                   ANSIBLE_REMOTE_TEMP=home+"/remote",PYTHONDONTWRITEBYTECODE="1")
        selected = fields["cluster"]["toolchain"]
        sys.path.insert(0, "/opt/check")
        import field_tools
        import releases
        item = fields["cluster"]
        version = item["version"]
        if item["compatibility"] != releases.decision(releases.center(), version, item["targetArch"],
                item["route"]["domain"], item["method"], item["route"]["executor"], {}):
            raise ValueError()
        arch = field_tools.ARCH[platform.machine()]
        if selected != field_tools.selection(version, arch, selected["mode"]):
            raise ValueError()
        if selected["mode"] == "Cache":
            field_tools.verify(version)
            env["PATH"] = str(field_tools.directory(version, arch)) + ":" + env["PATH"]
        expected = count+1 if single else 6
        fields["lite_step"] = single
        result = subprocess.run(["/opt/ee/bin/ansible-playbook","-i","localhost,","deploy-local.yml","-e",
                                 json.dumps(fields)],env=env,timeout=60,stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        while count < 6 and (marker:=Path(home)/("stage-"+str(count))).is_file():
            if marker.read_text() != fields["intent"]:
                raise ValueError()
            count += 1
        print(json.dumps(dict(intent=fields["intent"],completed=count,simulation=True)),flush=True)
        return int(result.returncode != 0 or count != expected)


if __name__ == "__main__":
    try:
        sys.exit(run())
    except Exception:
        sys.exit(2)
