"""Generate short-lived synthetic credentials for the loopback source Portal only."""
import json
from pathlib import Path
import secrets
import sys
import time

from cryptography.hazmat.primitives.asymmetric import rsa
import jwt


def generate(directory):
    key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    now = int(time.time())
    config = dict(issuer="https://id.example.invalid", audience="aevp-api", client_id="portal",
                  bindings={}, jwks={"keys":[dict(public,kid="rehearsal",alg="RS256",use="sig")]})
    for tenant in ("north","south"):
        for role in ("viewer","engineer","reviewer"):
            group = tenant+"-"+role
            config["bindings"][group] = [tenant,role]
            claims = dict(iss=config["issuer"],aud=config["audience"],sub="fixture-"+group,
                          client_id=config["client_id"],iat=now,exp=now+900,jti=secrets.token_hex(16),
                          groups=[group],scope="aevp")
            token = jwt.encode(claims,key,algorithm="RS256",headers={"typ":"at+jwt","kid":"rehearsal"})
            with (directory/(group+".token")).open("x") as output:
                output.write(token)
    with (directory/"policy.json").open("x") as output:
        json.dump(config,output)


if __name__ == "__main__":
    import os
    os.umask(0o077)
    generate(Path(sys.argv[1]))
