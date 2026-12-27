"""Optional Podman transport for the fixed offline rehearsal. No host mounts."""
import json
import re
import secrets
import subprocess
import time


def check(condition):
    if not condition:
        raise ValueError("execution environment rejected")


def inspect(image, arch):
    check(re.fullmatch("sha256:[a-f0-9]{64}",image) and arch in ("amd64","arm64"))
    raw = subprocess.check_output(["podman","image","inspect",image[7:]],timeout=10,stderr=subprocess.DEVNULL)
    obj, = json.loads(raw)
    check(obj["Id"].removeprefix("sha256:") == image[7:] and obj["Architecture"] == arch
          and obj["Os"] == "linux" and obj["Config"]["User"] == "1001:1001"
          and obj["Config"]["Entrypoint"] == ["/opt/ee/bin/python","-I","-B","/opt/check/ee_entry.py"]
          and obj["Config"]["Labels"]["name"] == "aevp/installation-ee")


def command(image, name):
    return ["podman","run","--name",name,"--rm","--pull=never","--network=none","--read-only",
            "--image-volume=ignore","--cap-drop=all","--security-opt=no-new-privileges",
            "--user=1001:1001","--tmpfs=/tmp:rw,nosuid,nodev,mode=1777,size=128m",
            "--timeout=80","--pids-limit=96","--memory=512m","--interactive",image[7:]]


def run(image, arch, fields, stopped, update):
    inspect(image,arch)
    check(not stopped())
    name = "aevp-ee-"+secrets.token_hex(12)
    data = json.dumps(fields).encode()
    check(len(data)<=65536)
    with subprocess.Popen(command(image,name),stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as child:
        deadline = time.monotonic()+85
        try:
            while True:
                try:
                    output,_ = child.communicate(data,timeout=.3)
                    break
                except subprocess.TimeoutExpired:
                    data = None
                    if stopped() or time.monotonic() >= deadline:
                        return "Cancelled" if stopped() else "Timed out"
            result = json.loads(output)
            if fields.get("op")=="pipeline-check-v1":
                check(child.returncode==0 and not stopped() and result["op"]==fields["op"])
                return result
            n = result["completed"]
            check(type(n) is int and fields["checkpoint"] <= n <= 6 and result["simulation"] is True
                  and result["intent"] == fields["intent"])
            if not child.returncode and n == 6 and not stopped():
                update(None,n,"Running")
                return "Passed"
            return "Playbook failed"
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()
                subprocess.run(["podman","rm","--force","--ignore",name],timeout=10,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,check=True)
