"""Exercise a single stage lease without running the stage or exporting its bearer."""
import json
import ssl
import sys
import time

from field import verify
from delivery import require,regular
from probe import private
from vault_broker import VaultBroker
from install_transport import Lease
from src.evidence import unique


def probe(args,config):
    scope,_,event=verify(*args)
    cfg=json.loads(private(config),object_pairs_hook=unique)
    grant=args[-1]
    binding=cfg["binding"]
    require(cfg["account"]==scope["account"] and cfg["domain"]==scope["domain"] and
            cfg["grant"]==grant and binding["state"]=="Active" and type(binding["version"]) is int
            and binding["version"]>0 and type(binding["slot"]) is str and binding["slot"])

    def guard():
        require(stage<6 and event["state"] in ("Authorized","Renewed","Running") and event["expires"]>time.time() and
                private(cfg["current"]).decode().strip()==grant)

    tls=ssl.create_default_context(cadata=regular(cfg["ca"],1048576).decode())
    private(cfg["client_key"])
    tls.load_cert_chain(cfg["client_cert"],cfg["client_key"])
    broker=VaultBroker(cfg["origin"],tls,scope["account"],binding,grant,
                       lambda:private(cfg["token"]).decode().strip())
    stage=event["completed"]
    lease=Lease(broker,binding,grant,stage,guard)
    try:
        lease.check()
    finally:
        lease.close()
    return dict(stage=stage,live=False,revoked=True,verdict="NOT_TESTED")


if __name__=="__main__":
    try:
        print(json.dumps(probe(sys.argv[1:13],sys.argv[13])))
    except Exception:
        sys.exit("Lease probe failed. Check grant and revocation at the issuer.")
