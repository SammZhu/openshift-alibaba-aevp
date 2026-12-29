"""Isolated component test with intercepted status reads, no user data."""
from pathlib import Path
from playwright.sync_api import sync_playwright
app=Path('backend/app.js').read_text()
fleet=Path('backend/fleet.js').read_text()
def section(a,b):
    return app[app.index(a):app.index(b,app.index(a))]
js=fleet[:fleet.index('let axis,')]+section('let key=', 'function notify(')+section('function badge(', '\n}')+'\n}'+section('function baoDesk()', 'function security()')+section('function reviewMenu()', 'const reviewDate')+section('const liveControls=', 'function patchLive(')+section('function mountLive()', '\n}')+'\n}'
with sync_playwright() as pw:
    browser=pw.chromium.launch(channel='chrome')
    for role in ('engineer','reviewer','viewer'):
        p=browser.new_page()
        p.set_default_timeout(4000)
        p.route('**/*',lambda r:r.fulfill(content_type='text/html',body='<div id="console"><aside></aside><article><div class="title"></div><div id="liveContent"></div></article></div>'))
        p.goto('http://127.0.0.1:49187/')
        d=dict(initialized=True,sealed=False,standby=False,n=3,t=2,progress=0,observed=1700000000)
        p.route('**/api/v1/custody-status',lambda r:r.fulfill(json=d,status=200 if r.request.headers.get('x-portal-expected-role')==role else 403))
        p.add_script_tag(content=js+"""
        function reviewCases(){return []}
        model={role:'ROLE',account:'north',security:'ROLE'==='viewer'?null:{manage:false}}
        document.querySelector('aside').innerHTML=model.role==='reviewer'?reviewNav():navigation()
        document.querySelector('aside').onclick=()=>{tab='baoDesk'; $('liveContent').innerHTML=baoDesk();mountLive()}
        """.replace('ROLE',role))
        b=p.locator('nav [data-tab=baoDesk]')
        if role=='viewer':
            assert not b.count()
            continue
        b.click()
        p.get_by_text('已解封 · Active').wait_for()
        p.locator('[data-toggle]').click()
        d['sealed']=True
        p.locator('[data-now]').click()
        p.get_by_text('已封存',exact=True).wait_for()
        p.route('**/api/v1/custody-status',lambda r:r.fulfill(status=503))
        p.locator('[data-now]').click()
        p.get_by_text('状态未知',exact=False).wait_for()
        p.close()
    browser.close()
print('PASS isolated role navigation and refresh')
