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
    request("explorer","reviewer",dict(inline=True,module="runs"),403)
    assert request("explorer","reviewer",dict(inline=True,module="queue"),account="south")["total"]==0
    for module in ("queue","jobs","runs"):
        for sort in ("name","time"):
            page=request("explorer","engineer",dict(module=module,inline=True,sort=sort,desc=False))
            assert len(page["rows"])<=20
    times=[]
    for i in range(10):
        start=perf_counter()
        result=request("explorer","engineer",dict(inline=True,module="queue",page=i+1,q="lab"))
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
        def visit(page,name):
            if page.locator('.focusList:visible').count():
                page.keyboard.press('Escape')
            page.click('nav [data-tab='+name+']')
            if name in ('multi','fleet','backups','deploy'):
                page.screenshot(path=out/(page.evaluate('model.role')+'-'+name+'.png'))
            if page.locator('.pageToggle').count():
                page.click('.pageToggle')
            page.wait_for_selector('.pageList .xlMsg:empty + .xlBody table',timeout=7000)
        def snap(name):
            p.screenshot(path=out/(name+'.png'))
        def ready():
            p.wait_for_selector('.pageList .xlMsg:empty + .xlBody tbody tr')
        visit(p,'queue')
        snap('tasks')
        sel='.pageList .xlFoot select'
        def count():
            return p.locator('.pageList tbody tr').count()
        def verify():
            ready()
            assert p.evaluate("document.querySelector('.pageList .xlFoot').getBoundingClientRect().bottom<=innerHeight"),count()
        verify()
        n=count()
        counts=[n]
        p.set_viewport_size(dict(width=1280,height=760))
        p.wait_for_timeout(600)
        verify()
        assert count()<n
        snap('small')
        p.set_viewport_size(dict(width=1440,height=980))
        p.wait_for_timeout(600)
        verify()
        assert count()==n
        p.select_option('.density','紧凑')
        verify()
        assert count()>n
        snap('compact')
        counts.append(count())
        p.select_option('.density','舒适')
        verify()
        assert count()<n
        snap('comfort')
        counts.append(count())
        (out/'density.txt').write_text(str(counts))
        p.select_option('.density','标准')
        ready()
        for size in (10,20,50,100):
            p.select_option(sel,str(size))
            ready()
            assert count()==size
            assert p.evaluate("document.querySelector('.pageList .xlScroll').scrollHeight<=document.querySelector('.pageList .xlScroll').clientHeight+1")
        p.evaluate('window.scrollTo(0,1050)')
        p.wait_for_timeout(200)
        snap('sticky')
        assert abs(p.locator('.pageList th').first.bounding_box()['y'])<2
        p.evaluate('window.scrollTo(0,0)')
        p.click('.pageList [data-do=full]')
        ready()
        snap('full')
        p.evaluate('window.scrollTo(0,1000)')
        p.wait_for_timeout(150)
        assert abs(p.locator('.pageList th').first.bounding_box()['y']-p.locator('.pageList .xlHead').bounding_box()['height'])<=1
        snap('fullsticky')
        assert not p.locator('aside:visible').count()
        p.keyboard.press('Escape')
        assert p.locator('aside:visible').count()
        visit(p,'jobs')
        visit(p,'queue')
        assert p.input_value(sel)=='100'
        p.select_option(sel,'10')
        ready()
        p.click('.pageList [data-do=columns]')
        p.uncheck('.pageList [data-column=type]')
        assert not p.locator('.pageList th [data-k=type]').count()
        p.check('.pageList [data-column=type]')
        p.click('.pageList [data-do=hide]')
        p.click('.pageList [data-v=Failed]')
        ready()
        assert p.locator('.pageList tbody td span').all_text_contents()==['Failed']*10
        p.select_option('.pageList [data-k=cloud] >> nth=0','public')
        ready()
        p.select_option('.pageList select[data-k=region]','cn-wulanchabu')
        ready()
        p.click('.pageList [data-do=next]')
        ready()
        p.check('.pageList tbody input[data-i="0"]')
        assert p.locator('.pageList tbody td span').all_text_contents()==['Failed']*10
        snap('filter')
        p.click('.pageList [data-do=detail] >> nth=0')
        snap('drawer')
        p.click('.pageList [data-do=jump][data-m=fleet]')
        ready()
        assert p.evaluate("tab")== 'fleet'
        snap('linked')
        p.click('.pageList [data-do=restore]')
        ready()
        assert p.input_value('.pageList .xlFoot input')=='2'
        assert p.locator('.pageList tbody input:checked').count()==1
        snap('return')
        p.click('.pageList [data-do=next]')
        ready()
        p.check('.pageList tbody input[data-i="1"]')
        with p.expect_download() as dl:
            p.click('.pageList [data-do=export]')
        import json
        assert len(json.loads(dl.value.path().read_text()))==2
        p.click('.pageList [data-do=compare]')
        p.wait_for_selector('.pageList .xlSide h2')
        snap('compare')
        p.click('.pageList [data-do=hide]')
        p.click('.pageList [data-do=sort][data-k=name]')
        ready()
        assert p.input_value('.pageList .xlFoot input')=='1'
        visit(p,'multi')
        p.fill('.pageList input[type=search]','public-lab')
        ready()
        p.click('.modeTabs button >> nth=0')
        assert not p.locator('.pageList:visible').count()
        p.click('.modeTabs .pageToggle')
        assert p.input_value('.pageList input[type=search]')=='public-lab'
        p.click('.pageList [data-do=reset]')
        ready()
        visit(p,'groups')
        p.check('.pageList tbody input[data-i="0"]')
        p.check('.pageList tbody input[data-i="1"]')
        p.click('.pageList [data-do=move]')
        p.fill('.pageList .xlSide input','跨云零售')
        p.click('.pageList [data-do=preview]')
        snap('preview')
        p.click('.pageList [data-do=commit]')
        p.wait_for_selector('.pageList td span:text("跨云零售")')
        p.wait_for_selector('#console[aria-busy=false]')
        p.keyboard.press('Control+k')
        p.wait_for_selector('dialog.xl tbody tr')
        p.fill('dialog.xl input[type=search]','public-lab')
        p.wait_for_selector('dialog.xl .xlMsg:empty + .xlBody tbody tr')
        snap('global')
        p.click('dialog.xl [data-do=goto] >> nth=0')
        ready()
        snap('match')
        p.click('.pageList [data-do=restore]')
        p.wait_for_selector('dialog.xl .xlMsg:empty + .xlBody tbody tr')
        assert p.input_value('dialog.xl input[type=search]')=='public-lab'
        p.click('dialog.xl [data-do=close]')
        for role in ('engineer','reviewer'):
            if role=='reviewer':
                p=login(role)
            links=p.locator('aside nav button[data-tab]').evaluate_all('els=>els.map(e=>e.dataset.tab)')
            for name in links:
                (out/'progress').write_text(role+' '+name)
                visit(p,name)
                assert not errors,errors
                if role=='reviewer':
                    assert not p.locator('.pageList [data-do=move]').count()
                if name in ['multi','risks','platform','groups','decisions']:
                    snap(role+name)
            (out/(role+'.txt')).write_text(str(links))
        if p.locator('.focusList:visible').count():
            p.keyboard.press('Escape')
        p.set_viewport_size(dict(width=390,height=844))
        p.evaluate("tab='risks';render()")
        p.wait_for_selector('.pageList table')
        p.locator('.pageList').scroll_into_view_if_needed()
        snap('phone')
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
        p.set_viewport_size(dict(width=1440,height=980))
        p.click('#logout')
        p.wait_for_selector('#signin')
        assert not p.locator('.xl').count()
        assert not errors,errors
        browser.close()
