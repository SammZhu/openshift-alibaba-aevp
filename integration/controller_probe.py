"""Read a restricted, one-job workflow with a native approval. Never follow server-provided URLs."""
import http.client
import json
import re
import ssl
from urllib.parse import urlsplit

from delivery import require, regular


def discover(origin, platform, token, ca, domains, pins):
    address = urlsplit(origin)
    require(address.scheme=="https" and not address.username and not address.password and
            address.path in ("","/") and not address.query and not address.fragment and
            re.fullmatch("[a-zA-Z0-9.-]+(:[0-9]+)?",address.netloc))
    context = ssl.create_default_context(cadata=regular(ca,1024*1024).decode())
    prefix = {"gateway":"/api/controller/v2/", "controller":"/api/v2/"}[platform]
    require(re.fullmatch("[A-Za-z0-9._~-]{8,4096}",token))

    def get(path):
        client = http.client.HTTPSConnection(address.hostname,address.port,context=context,timeout=6)
        try:
            client.request("GET",prefix+path,headers={"Authorization":"Bearer "+token,"Accept":"application/json"})
            response = client.getresponse()
            require(response.status == 200 and response.headers.get_content_type() == "application/json")
            raw = response.read(1048577)
            require(len(raw)<=1048576)
            return json.loads(raw)
        finally:
            client.close()

    from aap_contract import verify
    verify(get,domains,pins)
