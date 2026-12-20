"""Streaming handoff. Only fixed names inside a private job directory can be imported."""
import hashlib
import os
from pathlib import Path
import stat
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from delivery import require
from receipts import encode, digest

PATHS={"iso_path":"iso","mirror_ca_cert_path":"mirror_ca","dynamic_manifest_file":"manifest",
       "kubeconfig_path":"kubeconfig","kubeadmin_password_path":"kubeadmin"}
NAMES=set(PATHS.values())|{"worker_image","worker_token"}


def private_dir(path):
    require(path.is_absolute() and path.resolve(strict=True)==path and path.is_dir()
            and path.stat().st_uid==os.getuid() and stat.S_IMODE(path.stat().st_mode)==0o700)


def transfer(source,target,key,context,restore=False,expected=None):
    private_dir(source.parent)
    private_dir(target.parent)
    with os.fdopen(os.open(source,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),"rb") as src:
        info=os.fstat(src.fileno())
        require(stat.S_ISREG(info.st_mode) and info.st_nlink==1 and info.st_uid==os.getuid()
                and not info.st_mode & 0o077 and 0<info.st_size<=64*1024**3+28)
        size=info.st_size
        if restore:
            require(size>28)
            nonce=src.read(12)
            src.seek(-16,2)
            crypt=Cipher(algorithms.AES(key),modes.GCM(nonce,src.read(16))).decryptor()
            src.seek(12)
            size-=28
        else:
            nonce=os.urandom(12)
            crypt=Cipher(algorithms.AES(key),modes.GCM(nonce)).encryptor()
        crypt.authenticate_additional_data(encode(context))
        temp=target.with_name(".partial-"+os.urandom(12).hex())
        h=hashlib.sha256()
        with os.fdopen(os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"wb") as out:
            try:
                if not restore:
                    out.write(nonce)
                while size:
                    data=src.read(min(1048576,size))
                    require(data)
                    size-=len(data)
                    result=crypt.update(data)
                    h.update(result if restore else data)
                    out.write(result)
                out.write(crypt.finalize())
                if not restore:
                    out.write(crypt.tag)
                require(not expected or expected==h.hexdigest())
                out.flush()
                os.fsync(out.fileno())
                os.link(temp,target)
            finally:
                temp.unlink()
    return h.hexdigest()


def move(root,folder,binding,key,state,restore):
    dest=Path(folder)/"artifacts"/digest(binding)
    source=root/"handoff"
    if restore:
        source.mkdir(mode=0o700)
    private_dir(source)
    if not restore:
        (dest.parent).mkdir(mode=0o700,exist_ok=True)
        private_dir(dest.parent)
        dest.mkdir(mode=0o700,exist_ok=True)
    saved=state.get("artifacts",{})
    refs=state.get("objects",{})
    require(refs.keys()==saved.keys())
    if restore:
        for name,ref in refs.items():
            transfer(dest/ref,source/name,key,[binding,name,ref],True,saved[name])
        return
    for file in source.iterdir():
        name=file.name
        require(name in NAMES)
        ref=os.urandom(24).hex()
        value=transfer(file,dest/ref,key,[binding,name,ref],expected=saved.get(name))
        if name in saved:
            (dest/ref).unlink()
        else:
            state.setdefault("objects",{})[name]=ref
            state.setdefault("artifacts",{})[name]=value
    require(set(state.get("artifacts",{}))=={p.name for p in source.iterdir()})


def project(state,values,root,previous=None,job=None):
    # Caller supplies a private copy of the actual upstream output. Never open a path from YAML.
    if state.get("ecs_image_id")=="" and state.get("boot_import")=={}:
        require(previous and previous["boot_import"]["id"]==previous["ecs_image_id"] and
                job["playbook"].endswith("/07-install-cluster.yml") and state["ownership"]["cluster_id"])
        state["retired_boot_import"]=previous["boot_import"]
        del state["ecs_image_id"],state["boot_import"]
    else:
        require(state.get("retired_boot_import")== (previous or {}).get("retired_boot_import"))
    for field,name in PATHS.items():
        if field in state:
            require(state.pop(field)==str(root/"handoff"/name) and (root/"handoff"/name).is_file())
    if "mirror_init_password" in state:
        require(type(state.pop("mirror_init_password")) is str)
        state["mirror_secret_ref"]=values["mirror_init_password"]
    for field in ("forward_zone_id","reverse_zone_id1","reverse_zone_id2","mirror_public_vsw","agent_iso_config_sha",
                  "mirror_zone_id3","mirror_private_vsw_3","worker_ip1","worker_ip2","jump_host_ip",
                  "jump_host_sg_id","worker_rhcos_version","mirror_snapshot_system_id","reverse_zone_id3"):
        if state.get(field)=="":
            del state[field]
    return state
