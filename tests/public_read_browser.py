"""Chrome smoke test for a fresh, isolated local lab only."""
import pathlib, json, os
lab=pathlib.Path(os.environ['PGHOST'])
if lab.parent!=pathlib.Path('/tmp') or not lab.name.startswith('aevp-cloud-'):
 raise RuntimeError('isolated lab required')
base='http://127.0.0.1:49187'
keys=json.loads((lab/'sessions.json').read_text())['north']
from playwright.sync_api import sync_playwright
import sys
out=lab/'screenshots'
out.mkdir(exist_ok=True)
errors=[]
def snap(p,n):
 p.evaluate("document.querySelector('#notice').textContent=''")
 p.screenshot(path=out/(n+'.png'),full_page=True)
 print(n,flush=True)
def login(r):
 p=browser.new_page(viewport={'width':1440,'height':980},locale='zh-CN')
 p.set_default_timeout(12000)
 p.on('pageerror',lambda e:errors.append(str(e)))
 p.on('dialog',lambda d:d.accept())
 p.goto(base)
 p.locator('[data-login-role='+r+']').click()
 p.fill('#key',keys[r]);p.click('#login')
 p.click('nav [data-tab=cloudPage]')
 return p
def click(p,op):
 p.locator('[data-cloud="'+op+'"]').first.click()
 p.locator('#console[aria-busy=true]').wait_for(state='hidden')
 p.wait_for_timeout(110)
def step(p,n):
 p.locator('[data-step="'+str(n)+'"]').first.click()
def refresh(p):
 with p.expect_response(lambda r:'/api/v1/live/cloudPage' in r.url and r.request.method=='GET') as response:
  p.locator('article .liveBar [data-now]').first.click()
 assert response.value.ok
 p.locator('article .liveBar [data-now]:enabled').wait_for()
 p.locator('#console[aria-busy=true]').wait_for(state='hidden')
def act(p,v,scope=False):
 p.locator('[data-cloud="'+('scope' if scope else 'read')+'"][data-value="'+v+'"]').click()
 p.locator('#console[aria-busy=true]').wait_for(state='hidden', timeout=35000)
 p.wait_for_timeout(180)
 if not scope and v in ('sync','check','retry'):
  for _ in range(35):
   refresh(p)
   if not any(t in p.locator('.wTask').inner_text() for t in ('排队中','采集中')):break
   p.wait_for_timeout(800)
def view(p,v):
 p.locator('[data-cloud=view][data-value="'+v+'"]').click()
def see(p,text):
 assert text in p.locator('.wlc').inner_text(),p.locator('.wlc').inner_text()
with sync_playwright() as pw:
 browser=pw.chromium.launch(channel='chrome',args=['--disable-background-networking'])
 e=login('engineer');r=login('reviewer')
 for p in (e,r):
  act(p,'live',True);see(p,'真实连接已锁定')
  assert not p.locator('[data-cloud=read]').count()
  snap(p,'locked')
  act(p,'fixture',True)
 r.select_option('#readSlot','standby');act(r,'bind');refresh(e)
 for case,msg in [('wrong','身份与预设不符'),('expired','临时凭据过期'),('denied','读取权限不足')]:
  e.select_option('#wlcCase',case);act(e,'check');see(e,msg)
 snap(e,'denied')
 act(e,'check');act(e,'submit');refresh(r);see(r,'批准只读同步');snap(r,'review')
 act(r,'approve');refresh(e);act(e,'sync');see(e,'最近同步')
 e.select_option('#wlcCase','delta');act(e,'sync');see(e,'新增 1');snap(e,'inventory')
 view(e,'map');e.locator('[data-cloud=net]').nth(1).click();e.locator('[data-cloud=sub]').nth(1).click()
 snap(e,'map');act(e,'plan');see(e,'只读网络规划');snap(e,'wizard')
 e.click('[data-cloud=leaveRead]');view(e,'jobs');e.select_option('#readPeriod','900');act(e,'schedule')
 see(e,'下次');snap(e,'jobs');e.select_option('#readPeriod','0');act(e,'schedule')
 refresh(r);view(r,'audit');snap(r,'audit');view(r,'map');assert not r.locator('[data-value=plan]').count()
 view(r,'access');view(e,'access')
 e.select_option('#wlcCase','broken');act(e,'sync');see(e,'保留的历史快照');see(e,'13');snap(e,'failure');view(e,'map');assert not e.locator('[data-value=plan]').count();view(e,'access')
 refresh(r);act(r,'bind');refresh(e);see(e,'待核验')
 act(r,'revoke');refresh(e);see(e,'未授权')
 assert not e.locator('[name=readAuth]').count()
 r.check('[name=readAuth][value=ak]');snap(r,'ak-select')
 act(r,'bind');refresh(e);see(e,'RAM AK/SK')
 e.select_option('#wlcCase','wrong');act(e,'check');see(e,'身份与预设不符')
 act(e,'check');act(e,'submit');refresh(r);snap(r,'ak-review')
 act(r,'approve');refresh(e);act(e,'sync');see(e,'最近同步');see(e,'RAM AK/SK');snap(e,'ak-inventory')
 view(e,'map');snap(e,'ak-map')
 refresh(r);view(r,'audit');see(r,'AK/SK');snap(r,'ak-audit')
 view(r,'access');r.check('[name=readAuth][value=sts]');act(r,'bind');refresh(e);see(e,'待核验');see(e,'STS 临时凭据')
 assert not e.locator('[data-value=sync]').count()
 act(r,'revoke')
 assert not errors, errors
 print('OK')
