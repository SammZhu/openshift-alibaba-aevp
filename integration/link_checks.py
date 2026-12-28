"""Exercise both UIs, server-side binding, and a separate reviewer process."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys

from verify_linked import verify
from repository import Conflict


def exercise(page, request, server, keys, root, lab):
    page.locator("nav [data-tab=planning]").click()
    page.locator("article .liveBar [data-now]").click()
    page.locator("article .liveBar [data-now]:enabled").wait_for()
    latest = request(account="south")["planning"]["receipts"][0]["digest"]
    with page.expect_download() as result:
        page.locator(f'[data-download=receipt][data-id="{latest}"]').click()
    raw = result.value.path().read_bytes()
    entry = json.loads(raw)
    receipt = entry["receipt"]
    wizard = page.context.browser.new_page(offline=True)
    wizard.set_default_timeout(6000)
    wizard.goto((root/"index.html").as_uri())

    def click(name):
        wizard.locator(f'[data-action="{name}"]:visible').first.click()

    def field(name):
        return wizard.locator(f'[data-field="{name}"]')

    field("mode").select_option("1")
    click("nav:groups")
    click("matchInstall")
    field("opt-profile").select_option("2")
    click("nav:fleet")
    field("pick:2").uncheck()
    click("nav:install")
    click("step:4")
    field("run-override").select_option("3")
    click("review")
    field("receiptFile").set_input_files(dict(name="receipt.json", mimeType="application/json", buffer=raw))
    wizard.get_by_text("已匹配预检", exact=False).first.wait_for()
    field("approve").check()
    click("launch")
    for _ in range(100):
        if wizard.locator('article [data-action="nav:reports"].primary').count():
            break
        click("ack" if wizard.locator('[data-action="ack"]').count() else "fast")
    with wizard.expect_download() as result:
        click("nav:reports")
        click("export")
    data = result.value.path().read_bytes()
    report = json.loads(data)
    wizard.close()
    assert report["format"] == "aevp-evidence/v3" and report["receiptDigest"] == entry["digest"]
    assert report["verdict"] == "NOT_TESTED" and report["inputDigest"] == receipt["inputDigest"]
    payload = dict(frozen=receipt["frozen"], report=report)
    request("link-evidence", "engineer", payload, 403, "south")
    request("link-evidence", "reviewer", payload, 409, "north")
    for field_name in ("inputDigest", "receiptDigest"):
        other = dict(report, **{field_name:"0"*64})
        request("link-evidence", "reviewer", dict(payload, report=other), 409, "south")
    other = deepcopy(report)
    other["targets"][0]["demand"][1] += 1
    request("link-evidence", "reviewer", dict(payload, report=other), 409, "south")
    review = page.context.browser.new_page()
    review.set_default_timeout(8000)
    review.goto(server.origin)
    review.locator("#key").fill(keys["south"]["reviewer"])
    review.locator("#login").click()
    review.locator("nav [data-tab=planning]").click()
    review.locator("#upload-"+entry["digest"]).set_input_files(
        dict(name="report.json", mimeType="application/json", buffer=data))
    with review.expect_response("**/link-evidence") as response:
        review.locator(f'[data-action=link-evidence][data-value="{entry["digest"]}"]').click()
    assert response.value.ok, response.value.status
    with review.expect_download() as result:
        review.locator(f'[data-download=bundle][data-id="{latest}"]').click()
    bundle = lab/"linked.json"
    result.value.save_as(bundle)
    review.close()
    replay = request("link-evidence", "reviewer", payload, account="south")
    assert replay["planning"]["receipts"][0]["bundle"] == json.loads(bundle.read_bytes())
    request("link-evidence", "reviewer", dict(payload, report=dict(report, runId="LAB-999999")), 409, "south")
    trust = lab/"south/preflight.pem"
    args = [bundle, trust, receipt["frozen"], receipt["execution"], str(receipt["attempt"])]
    inputs = dict(zip(("bundle_file","trust_file","expected_frozen","expected_execution","expected_attempt"),
                      map(str, args)))
    result = subprocess.run([str(Path(sys.executable).parent/"ansible-playbook"), "-i", "localhost,",
                             "verify-linked.yml", "-e", json.dumps(inputs)], text=True, capture_output=True)
    assert result.returncode == 0 and "NOT_TESTED" in result.stdout, (result.stdout[-500:], result.stderr[-250:])
    bad = json.loads(bundle.read_bytes())
    bad["body"]["receipt"]["attempt"] += 1
    tampered = lab/"tampered.json"
    tampered.write_text(json.dumps(bad))
    for i, changed in enumerate((tampered, lab/"north/preflight.pem", "0"*64, "0"*24, "99")):
        try:
            verify(*args[:i], changed, *args[i+1:])
        except Conflict:
            continue
        raise AssertionError("untrusted bundle accepted")
    print("PASS: UI v3 binding, independent double signature verification and substitution rejection")
