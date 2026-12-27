from ledger import connect
from time import perf_counter
from pathlib import Path
from playwright.sync_api import sync_playwright


def exercise(server,keys,request,out):
    out=Path(out)
    out.mkdir(parents=True,exist_ok=True)
    with connect(server.spaces['north'].database) as db:
        db.execute("""INSERT INTO executions(id,request_key,kind,target,payload,phase)
            SELECT lpad(to_hex(i),24,'0'),'perf-'||i,'Review',(ARRAY['public-lab','apsara-lab','ali-pay'])[1+i%3],
            '{}'::jsonb,case when i%9=0 then 'Failed' else 'Succeeded' end FROM generate_series(1,10000) i""")
    request("explorer","viewer",{},403)
    request("explorer","reviewer",dict(module="runs"),403)
    request("explorer","engineer",dict(module="inbox"),403)
    request("group-review","reviewer",dict(op="move"),403)
    request("explorer","reviewer",dict(ids=['forged']),403)
    assert request("explorer","engineer",dict(module="queue"),account="south")["total"]==0
    times=[]
    for i in range(10):
        start=perf_counter()
        result=request("explorer","engineer",dict(module="queue",page=i+1,q="lab"))
        times.append(round((perf_counter()-start)*1000))
        assert result["total"]>=6666 and len(result["rows"])==20
    (out/"timings.txt").write_text(str(times))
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
        p=engineer
        def wait(page):
            page.wait_for_selector(".xl .xlMsg:empty + .xlBody tbody tr")
        def shot(name):
            wait(p)
            p.screenshot(path=out/(name+'.png'))
        p.keyboard.press("Control+k")
        wait(p)
        p.click('[data-m=queue]')
        shot('overview')
        p.fill('.xl input[type=search]','public-lab Failed')
        wait(p)
        assert p.locator('.xl tbody td span').all_text_contents()==['Failed']*10
        p.select_option('.xlFoot select','50')
        wait(p)
        p.fill('.xlFoot input','3')
        p.press('.xlFoot input','Enter')
        p.locator('.xlFoot input').blur()
        wait(p)
        p.click('.xl [data-do=close]')
        p.keyboard.press('Control+k')
        wait(p)
        p.click('[data-m=queue]')
        wait(p)
        assert p.input_value('.xlFoot input')=='3' and p.locator('.xl tbody tr').count()==50
        p.click('.xl [data-do=reset]')
        wait(p)
        p.check('.xl tbody input[data-i="0"]')
        p.click('.xl [data-do=next]')
        wait(p)
        p.check('.xl tbody input[data-i="1"]')
        with p.expect_download() as dl:
            p.click('.xl [data-do=export]')
        import json
        assert len(json.loads(dl.value.path().read_text()))==2
        p.click('.xl [data-do=compare]')
        p.wait_for_selector('.xlSide h2')
        shot('compare')
        p.click('.xl [data-do=hide]')
        p.select_option('.xl select[data-k=cloud]','public')
        wait(p)
        p.select_option('.xl select[data-k=region]','cn-wulanchabu')
        wait(p)
        p.select_option('.xl select[data-k=cluster]','public-lab')
        wait(p)
        p.click('.xl [data-do=sort][data-k=state]')
        shot('cascade')
        p.click('.xl [data-do=detail] >> nth=0')
        p.click('.xl [data-do=related]')
        shot('related')
        p.click('.xl [data-do=back]')
        wait(p)
        p.click('[data-m=fleet]')
        wait(p)
        p.check('.xl tbody input[data-i="0"]')
        p.check('.xl tbody input[data-i="1"]')
        p.click('.xl [data-do=move]')
        p.fill('.xlSide input','跨云零售')
        p.click('.xl [data-do=preview]')
        shot('move')
        p.click('.xl [data-do=commit]')
        p.wait_for_selector('.xl td span:text("跨云零售")')
        p.click('.xl [data-do=close]')
        p=login('reviewer')
        p.click('.xlLaunch [data-do=find]')
        wait(p)
        p.click('[data-m=fleet]')
        shot('reviewer')
        assert not p.locator('[data-do=move],[data-m=runs]').count()
        p.set_viewport_size(dict(width=390,height=844))
        shot('phone')
        assert p.evaluate("Array.from(document.querySelectorAll('.xlNav button')).every(b=>b.scrollWidth<=b.clientWidth+1)")
        p.click('.xl [data-do=close]')
        p.set_viewport_size(dict(width=1440,height=980))
        p.click('#logout')
        p.wait_for_selector('#signin')
        assert not p.locator('.xl').count()
        assert not errors, errors
        browser.close()
