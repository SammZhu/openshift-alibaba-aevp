"""One-time administrator setup. Run only from the isolated custody directory."""
import json
import os
import sys
from pathlib import Path
from probe_agent import api, require

def setup(token):
    roles = ("writer", "reader", "cleaner")
    require("root" in api("auth/token/lookup-self",token)["data"]["policies"])
    mounts = api("sys/mounts",token)["data"]
    require(not {"wlc/","transit/"} & set(mounts))
    require("aevp-wlc/" not in api("sys/auth",token)["data"])
    for role in roles:
        api("sys/policies/acl/aevp-wlc-"+role,token,expected=(404,))
    api("sys/mounts/wlc",token,{"type":"kv","options":{"version":"2"}})
    api("sys/mounts/transit",token,{"type":"transit"})
    api("transit/keys/wlc",token,{"type":"rsa-3072","exportable":False})
    pub=api("transit/keys/wlc",token)["data"]
    require(not pub["exportable"] and pub["latest_version"]==1)
    Path("public.pem").write_text(pub["keys"]["1"]["public_key"])
    api("sys/auth/aevp-wlc",token,{"type":"approle"})
    for role in roles:
        name="aevp-wlc-"+role
        policy=Path(role+".hcl").read_text()
        api("sys/policies/acl/"+name,token,{"policy":policy})
        path="auth/aevp-wlc/role/"+role
        api(path,token,dict(bind_secret_id=True,secret_id_ttl=2592000,token_num_uses=1,
                            token_ttl=60,token_max_ttl=60,token_no_default_policy=True,token_policies=[name]))
        require(api(path,token)["data"]["token_policies"]==[name])
        folder=Path(role)
        folder.mkdir(mode=0o700)
        with (folder/"delivery").open("x") as f:
            json.dump(dict(role_id=api(path+"/role-id",token)["data"]["role_id"],
                           secret_id=api(path+"/secret-id",token,{})["data"]["secret_id"]),f)
            f.flush()
            os.fsync(f.fileno())

if __name__=="__main__":
    os.umask(0o077)
    setup(sys.stdin.buffer.read().strip().decode())
    print("wlc-ready")
