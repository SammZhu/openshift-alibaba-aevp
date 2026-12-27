"""Review isolated tenant snapshots using two separate Chrome contexts."""
from pathlib import Path
from playwright.sync_api import sync_playwright


def exercise(server, keys, request, out):
    out=Path(out)
    out.mkdir(parents=True,exist_ok=True)
    budget=request()["planning"]["budget"]
    request("set-budget","engineer",dict(version=budget["version"],monthlyFen=8000000),403)
    request("set-budget","reviewer",dict(version=budget["version"],monthlyFen=8000000))
    p=request("collect-inventory","engineer",{})["planning"]
    for slot in ("public-lab/lab","apsara-lab/lab"):
        r=next(x for x in p["references"] if x["slot"]==slot)
        request("issue-reference","reviewer",dict(slot=slot,version=r["version"]))
    wizard=dict(hubMode="isolated",clusters=p["wizard"]["defaults"][:2])
    for target in wizard["clusters"]:
        target["version"]="4.20.50"
    wizard["clusters"][1]["executor"]="AAP"
    def assess(targets,status=200):
        return request("plan-deployment","engineer",dict(inventory=p["inventory"]["digest"],
                       wizard=dict(wizard,clusters=targets)),status)
    assess(wizard["clusters"],400)
    assess(wizard["clusters"][1:])
    h=assess(wizard["clusters"][:1])["planning"]["history"][0]
    r=request("freeze-install","engineer",dict(digest=h["digest"]))["planning"]["reviews"][0]
    ref=dict(digest=r["digest"])
    request("approve-install","engineer",ref,403)
    request("run-deployment","reviewer",ref,403)
    request("backup","reviewer",{},403)
    request("register","reviewer",dict(name="public-lab"),403)
    components={"fleet":"OCM","delivery":"ArgoCD","automation":"AWX"}
    plan=request("discover","engineer",dict(scenario="ready",selection={
        k:dict(provider=v,strategy="Existing") for k,v in components.items()}))["platform"]["plan"]
    assert plan["phase"]=="AwaitingApproval",plan["blockers"]
    request("accept-plan","engineer",dict(digest=plan["digest"]),403)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="chrome")
        errors=[]
        def login(role):
            page=browser.new_page(viewport={"width":1440,"height":980})
            page.set_default_timeout(5000)
            page.on("pageerror",lambda e:errors.append(str(e)[:120]))
            page.goto(server.origin)
            page.click("#useToken")
            page.click("[data-login-role="+role+"]")
            page.fill("#key",keys["north"][role])
            page.click("#login")
            page.wait_for_selector("nav",timeout=6000)
            assert page.evaluate("model.role")==role
            return page
        engineer=login("engineer")
        assert engineer.locator("nav [data-tab=deploy]").count()==1 and not engineer.locator(".reviewShell").count()
        engineer.screenshot(path=str(out/"engineer.png"))
        page=login("reviewer")
        assert not page.locator("nav [data-tab=deploy],nav [data-tab=quick]").count()
        def snap(name):
            page.screenshot(path=str(out/(name+".png")))
        snap("overview")
        page.locator('article .liveBar [data-toggle]').click()
        assert page.locator('article .liveBar').get_attribute('data-mode')=='paused'
        snap('review-paused')
        page.click("[data-case='0']")
        assert "public-lab" in page.inner_text("dialog")
        page.fill("textarea","双域授权及预算已核对，仅批准离线演练。")
        snap("detail")
        page.click("[data-close]")
        assert request()["planning"]["reviews"][0]["state"]=="Pending"
        def decide(i,action,note,which):
            page.click("[data-case='"+str(i)+"']")
            page.fill("textarea",note)
            with page.expect_response("**/"+action) as res:
                page.click("[data-"+which+"]")
            assert res.value.ok,(action,res.value.status)
            page.get_by_text(note,exact=True).first.wait_for()
        decide(0,"approve-install","双域授权及预算已核对，仅批准离线演练。","yes")
        assert request()["planning"]["reviews"][0]["state"]=="Approved"
        page.click("nav [data-tab=inbox]")
        decide(0,"reject-plan","请补充组件变更说明后重新送审。","no")
        assert request()["platform"]["plan"]["phase"]=="Rejected"
        snap("history")
        page.reload()
        page.wait_for_selector("#key",state="attached")
        history=request(role="reviewer")["reviewIndex"]["history"]
        assert [x["action"] for x in history[:2]]==["reject-plan","approve-install"]
        assert "reviewIndex" not in request(role="engineer")
        page.close()
        page=login("reviewer")
        page.click("nav [data-tab=decisions]")
        page.get_by_text("请补充组件变更说明后重新送审。",exact=True).wait_for()
        page.click("nav [data-tab=capacity]")
        snap("budget")
        for name in page.locator("nav button").evaluate_all("bs=>bs.map(b=>b.dataset.tab)"):
            page.click('nav [data-tab="'+name+'"]')
            assert page.evaluate("tab")==name and not errors,(name,errors)
        page.click("nav [data-tab=overview]")
        from automation_browser import check as check_automation
        check_automation(engineer,page,out,request)
        # Feed a private alert file under the ephemeral test database directory.
        import json
        import time
        import ops_alerts
        server.monitor_enabled=True
        engineer.evaluate("model.monitorEnabled=true")
        ops_alerts.PATH=server.spaces["north"].folder/"test-desk-alerts.json"
        live=ops_alerts.fresh()
        now=int(time.time())
        live.update(heartbeat=now,opsStale=False)
        def refresh(expected):
            ops_alerts.PATH.write_text(json.dumps(dict(live=live,drill=ops_alerts.fresh())))
            with page.expect_response("**/api/v1/live/overview") as res:
                page.click("article .liveBar [data-now]")
            assert res.value.ok
            page.locator("#console[aria-busy=false]").wait_for()
            page.locator("article .liveBar [data-now]:enabled").wait_for()
            assert expected in page.inner_text("article")
        for offset in (120,105,90):
            ops_alerts.feed(live,3,2,now-offset)
        refresh("重大告警 · 告警中")
        assert "PG 阻塞" in page.inner_text("article")
        ops_alerts.feed(live,3,0,now-60)
        refresh("重大告警 · 恢复观察")
        for offset in (30,0):
            ops_alerts.feed(live,3,0,now-offset)
        refresh("监控心跳正常")
        assert "PG 阻塞" not in page.inner_text("article")
        live["heartbeat"]=now-120
        refresh("监控心跳过期")
        page.set_viewport_size({"width":390,"height":844})
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        assert not errors,errors
        engineer.route("**/api/v1/performance/3600",lambda r:r.fulfill(json=dict(samples=[dict(t=now,db=[0,0])],events=[])))
        total=12582912
        import os
        from unittest.mock import patch
        spool=server.spaces['north'].folder/'test-spool'
        spool.mkdir(exist_ok=True)
        env=patch.dict(os.environ,AEVP_VAULT_DIR=str(spool))
        env.start()
        target=dict(online=True,configured=True,free=45,items={})
        (spool/'vault.json').write_text(json.dumps(dict(protocol=1,at=time.time(),stores=dict(lab=target),sizes=dict(A=total))))
        request("transfer","reviewer",dict(batch="A",op="copy",store="lab"),403)
        live=ops_alerts.fresh()
        for offset in (30,15,0):
            ops_alerts.feed(live,3,2,now-offset)
        live.update(heartbeat=now)
        ops_alerts.PATH.write_text(json.dumps(dict(live=live,drill=ops_alerts.fresh())))
        engineer.evaluate("render()")
        engineer.locator("nav .alertCount").wait_for()
        engineer.click("#globalDownloads")
        panel=engineer.locator('#transferPanel')
        panel.locator('[data-op=copy]').wait_for()
        panel.locator('[data-toggle]').click()
        with engineer.expect_response(lambda r:r.url.endswith('/transfer') and r.request.method=='POST') as response:
            panel.locator('[data-op=copy]').click()
        assert response.value.status==202
        assert json.loads((spool/'vault-request').read_text())['op']=='copy'
        panel.screenshot(path=str(out/"downloads.png"))
        env.stop()
        engineer.click("#globalDownloads")
        engineer.click("#alertsBell")
        engineer.screenshot(path=str(out/"notice.png"))
        engineer.get_by_text("标为已读",exact=True).click()
        engineer.locator("dialog:modal").get_by_text("删除",exact=True).wait_for()
        engineer.screenshot(path=str(out/"read.png"))
        engineer.get_by_text("去确认",exact=False).first.click()
        ack=engineer.locator('#monitorRoot [data-cmd="ack(3)"]')
        ack.wait_for()
        assert ops_alerts.process()['live']['notices'][0]['read']
        engineer.screenshot(path=str(out/"action.png"))
        ack.click()
        engineer.locator("nav .alertCount").wait_for(state="detached")
        assert not ops_alerts.process()['live']['notices']
        assert ops_alerts.process()['live']['active']['3']['ack']
        assert not errors,errors
        engineer.click("#alertsBell")
        engineer.screenshot(path=str(out/"cleared.png"))
        engineer.locator("dialog:modal").get_by_text("关闭",exact=True).click()
        live=ops_alerts.process()['live']
        for offset in (15,30,45):
            ops_alerts.feed(live,3,0,now+offset)
        ops_alerts.PATH.write_text(json.dumps(dict(live=live,drill=ops_alerts.fresh())))
        engineer.evaluate("render()")
        engineer.locator("#alertsBell").filter(has_text="实时 1").click()
        engineer.get_by_text("标为已读",exact=True).click()
        engineer.locator("dialog:modal").get_by_text("删除",exact=True).click()
        engineer.locator("dialog:modal section").first.get_by_text("暂无通知",exact=False).wait_for()
        assert not ops_alerts.process()['live']['notices']
        assert not errors,errors
        browser.close()
