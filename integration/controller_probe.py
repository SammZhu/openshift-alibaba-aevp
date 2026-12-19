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

    def obj(resource, ident):
        data = get(f"{resource}/{ident}/")
        require(type(data["id"]) is int and data["id"] == ident)
        return data

    def related(path):
        page = get(path+"/")
        rows = page["results"]
        require(page["next"] is None and page["previous"] is None and page["count"] == len(rows))
        return rows

    def check_template(template, path):
        require(template["inventory"] == policy["inventory"] and template["allow_simultaneous"] is False
                and template["survey_enabled"] is False and not template["ask_variables_on_launch"]
                and template["ask_inventory_on_launch"] is False
                and not any(v for k,v in template.items() if k.startswith("ask_") and k.endswith("_on_launch"))
                and not related(path+"/schedules"))

    for field in ("workflow","job","inventory","credential","group"):
        require(len({row[field] for row in domains.values()}) == len(domains))
    for policy in domains.values():
        require(set(policy) == {"workflow","job","inventory","credential","group","project","ee","image","playbook"})
        require(all(type(v) is int and v>0 for k,v in policy.items() if k not in ("image","playbook")))
        require(re.fullmatch(r"[\w./:-]+@sha256:[a-f0-9]{64}",policy["image"]))
        require(re.fullmatch(r"[\w/-]+\.ya?ml",policy["playbook"]) and not policy["playbook"].startswith("/"))
        wf = f"workflow_job_templates/{policy['workflow']}"
        jt = f"job_templates/{policy['job']}"
        check_template(obj("workflow_job_templates",policy["workflow"]),wf)
        nodes = related(wf+"/workflow_nodes")
        require(len(nodes)==2)
        approval, = [n for n in nodes if n["summary_fields"]["unified_job_template"]["type"]=="workflow_approval_template"]
        job, = [n for n in nodes if n["summary_fields"]["unified_job_template"]["type"]=="job_template"]
        require(job["unified_job_template"] == policy["job"] and approval["success_nodes"] == [job["id"]]
                and not job["success_nodes"] and all(not n["failure_nodes"] and not n["always_nodes"]
                and not n.get("inventory") and not n.get("extra_data") and not n.get("scm_branch")
                and not n.get("limit") for n in nodes))
        template = obj("job_templates",policy["job"])
        check_template(template,jt)
        require(template["execution_environment"] == policy["ee"] and template["project"] == policy["project"]
                and template["job_slice_count"] == 1 and template["prevent_instance_group_fallback"] is True
                and template["playbook"] == policy["playbook"] and not template.get("scm_branch"))
        for resource, key in (("credentials","credential"),("instance_groups","group")):
            require([row["id"] for row in related(jt+"/"+resource)] == [policy[key]])
        project = obj("projects",policy["project"])
        require(project["scm_revision"] == pins["source"] and project["scm_update_on_launch"] is False)
        require(obj("execution_environments",policy["ee"])["image"] == policy["image"])
