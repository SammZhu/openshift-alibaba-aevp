"""Offline capability adapters. No caller-controlled URLs or real credentials."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import secrets
from threading import Thread
from urllib.request import Request, ProxyHandler, HTTPRedirectHandler, build_opener


PROVIDERS = {"fleet": ("ACM", "OCM", "Direct"), "delivery": ("OpenShiftGitOps", "ArgoCD", "Manual"),
             "automation": ("AAP", "AWX", "Local")}
STRATEGIES = ("Existing", "External", "Install", "Disabled", "Mock", "Native")
SCENARIOS = ("ready", "empty", "foreign", "unsupported", "missing", "unhealthy", "interrupt")
# Synthetic examples and accepted major.minor lines for this lab only.
VERSIONS = {"ACM": "2.16.0", "OCM": "0.16.0", "OpenShiftGitOps": "1.18.0",
            "ArgoCD": "2.14.0", "AAP": "2.6.0", "AWX": "24.6.1"}
REQUIRED = {"fleet": ["managedclusters", "clustersets", "placements", "decisions"],
            "delivery": ["applications", "applicationsets", "appprojects"],
            "automation": ["job-templates", "jobs", "launch"]}
OPTIONAL = {"fleet": ["policy", "search"], "delivery": ["gitopscluster"],
            "automation": ["gateway"]}


class Adapter:
    def __init__(self, base, provider, component):
        self.base, self.provider, self.component = base, provider, component

    def get(self, path):
        return self.call(path)

    def call(self, path, payload=None):
        req = Request(self.base + path, data=None if payload is None else json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json"})
        with build_opener(ProxyHandler({}), NoRedirect).open(req, timeout=3) as response:
            return json.load(response)

    def install(self, owner, uid):
        return self.call("/mock/install", {"owner": owner, "uid": uid})

    def inspect(self):
        return self.get("/mock/inventory")


class Fleet(Adapter):
    def discover(self):
        return self.get("/apis/cluster.open-cluster-management.io")


class Delivery(Adapter):
    def discover(self):
        return self.get("/apis/argoproj.io/v1alpha1")


class Automation(Adapter):
    def discover(self):
        prefix = "/api/controller/v2/" if self.provider == "AAP" else "/api/v2/"
        return self.get(prefix)


ADAPTERS = {"fleet": Fleet, "delivery": Delivery, "automation": Automation}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class MockHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def respond(self, record, status=200):
        raw = json.dumps(record).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def handle_request(self):
        s = self.server
        parts = self.path.split("/", 3)
        if len(parts) != 4 or parts[1] != s.nonce or parts[2] not in s.selection:
            return self.respond({}, 404)
        component, path = parts[2], "/" + parts[3]
        provider = s.selection[component]["provider"]
        resource = s.inventory.get(component)
        if self.command == "POST":
            if path != "/mock/install" or s.selection[component]["strategy"] != "Install":
                return self.respond({}, 403)
            supplied = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if supplied != {"owner": s.owner, "uid": s.uid(component)}:
                return self.respond({}, 409)
            if resource is None:
                s.inventory[component] = {**supplied, "provider": provider}
            elif resource != {**supplied, "provider": provider}:
                return self.respond({}, 409)
            return self.respond(s.inventory[component])
        if path == "/mock/inventory":
            return self.respond(resource)
        routes = {"fleet": "/apis/cluster.open-cluster-management.io",
                  "delivery": "/apis/argoproj.io/v1alpha1",
                  "automation": "/api/controller/v2/" if provider == "AAP" else "/api/v2/"}
        if path != routes[component]:
            return self.respond({}, 404)
        features = list(REQUIRED[component])
        if provider == PROVIDERS[component][0]:
            features += OPTIONAL[component]
        if s.scenario == "missing":
            features.pop(0)
        return self.respond(dict(provider=provider, version="99.0.0" if s.scenario == "unsupported"
                                 else VERSIONS[provider], healthy=s.scenario != "unhealthy",
                                 capabilities=features, path=path))

    do_GET = do_POST = handle_request


@contextmanager
def mock_server(selection, scenario, owner, inventory, uid):
    remote = {c: opt for c, opt in selection.items() if opt["strategy"] not in ("Disabled", "Native")}
    if not remote:
        yield {}
        return
    # Short-lived loopback fixture, accessible only via an ephemeral random route.
    with HTTPServer(("127.0.0.1", 0), MockHandler) as server:
        server.selection, server.scenario = remote, scenario
        server.owner, server.inventory, server.uid = owner, inventory, uid
        server.nonce = secrets.token_hex(24)
        thread = Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{server.server_port}/{server.nonce}/"
            yield {c: ADAPTERS[c](base+c, choice["provider"], c)
                   for c, choice in remote.items()}
        finally:
            server.shutdown()
            thread.join()
