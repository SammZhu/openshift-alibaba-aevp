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
with sync_playwright() as pw:
 browser=pw.chromium.launch(channel='chrome',headless=True,args=['--disable-background-networking'])
 try:
  e=login('engineer');r=login('reviewer')
  click(e,'new');snap(e,'01');step(e,1);snap(e,'02');click(e,'create')
  snap(e,'03');refresh(r);click(r,'open');click(r,'issue');snap(r,'04')
  refresh(e);step(e,3);e.select_option('#ceFault','VPC');click(e,'test');snap(e,'05')
  assert '失败' in e.inner_text('.ce') and e.locator('[data-step="4"]').first.is_disabled()
  click(e,'test');snap(e,'06');step(e,4);click(e,'sync');snap(e,'07')
  step(e,5);click(e,'submit');refresh(r);r.click('nav [data-tab=inbox]');r.locator('[data-case]').first.click();snap(r,'08')
  click(r,'reject');refresh(e);assert '请复核地域' in e.inner_text('.ce')
  click(e,'submit');refresh(r);step(r,5);snap(r,'08')
  click(r,'approve');refresh(e);snap(e,'09');click(e,'list');snap(e,'10')
  click(e,'open');click(e,'install');snap(e,'11')
  assert 'aliyun-wlc-lab' in e.inner_text('article') and 'public-lab' in e.inner_text('article')
  e.click('nav [data-tab=cloudPage]');click(e,'install');click(e,'restore')
  assert 'aliyun-wlc-lab' in e.inner_text('article')
  click(r,'pause');e.click('nav [data-tab=cloudPage]');refresh(e)
  assert not e.locator('[data-cloud=install]').count()
  click(r,'resume');refresh(e)
  assert e.locator('[data-cloud=install]').count()
  assert not errors,errors
  print('CHROME PASS')
 except:
  print(errors)

  raise
