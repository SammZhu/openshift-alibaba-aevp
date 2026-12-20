"""Build a deterministic evidence index without raw field data. Never extract incoming tar members."""
import io
import json
import os
from pathlib import Path
import sys
import tarfile
from hashlib import sha256

from cryptography.hazmat.primitives.serialization import load_pem_public_key
from acceptance import checks,read
from field import verify
from delivery import regular,require
from field_review import validate
from receipts import digest,encode


def archive(entries):
    buf=io.BytesIO()
    with tarfile.open(fileobj=buf,mode="w",format=tarfile.USTAR_FORMAT) as tar:
        for name,data in sorted(entries.items()):
            header=tarfile.TarInfo(name)
            header.mode=0o600
            header.size=len(data)
            tar.addfile(header,io.BytesIO(data))
    return buf.getvalue()


def run(args,mode,folder,usage,acceptance,output):
    scope,_,event=verify(*args)
    require(event["state"]=="Completed")
    chain=[read(p) for p in json.loads(args[-2])]
    require(digest(chain[-1])==args[-1])
    start=next(e["body"]["issued"] for e in reversed(chain) if e["body"]["state"]=="Authorized")
    materials=checks(folder,scope,event["config"],start)
    require(digest(materials)==event["evidence"])
    trust=[load_pem_public_key(regular(p,4096)) for p in args[8:10]]
    release=read(usage)
    packet=read(acceptance)
    review=validate(packet,trust,scope,chain[-1],release)
    entries={"review.json":encode(packet),"release.json":encode(release),"events.json":encode(chain)}
    for name,fingerprint in materials.items():
        record=read(Path(folder)/(name+".json"))
        require(digest(record)==fingerprint)
        entries["checks/"+name+".json"]=encode(record)
    entries["README.md"]=(
        "# 首装验收索引\n\nNOT_TESTED · EvidenceOnly。归档仅含签名记录和脱敏索引。原件在现场单独保管。归档不含检查点、前序用量或 Portal 释放回执，不能用于释放现场预留。\n"
        "按 AEVP docs/CLOSURE.md 在独立主机核对验收索引，按 docs/CONTINUITY.md 分别核对预留和检查点。请准备可信原件与公钥，无需解包。\n\n"
        'ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=verify-pack\n'
    ).encode()
    entries["manifest.json"]=encode(dict(format="aevp-pack/v1",subject=digest(scope),review=review,
        verdict="NOT_TESTED",files={name:sha256(raw).hexdigest() for name,raw in entries.items()}))
    raw=archive(entries)
    require(len(raw)<=8388608)
    path=Path(output)
    require(path.is_absolute() and path.parent.resolve(strict=True)==path.parent)
    if mode=="pack":
        with os.fdopen(os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"wb") as stream:
            stream.write(raw)
    require(regular(path,8388608)==raw)
    return dict(sha256=sha256(raw).hexdigest(),checks=review["count"],verdict="NOT_TESTED")


if __name__=="__main__":
    try:
        print(json.dumps(run(sys.argv[1:13],*sys.argv[13:])))
    except Exception:
        sys.exit("Acceptance archive rejected")
