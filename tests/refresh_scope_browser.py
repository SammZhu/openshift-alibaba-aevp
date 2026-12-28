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
 browser=pw.chromium.launch(channel='chrome',args=['--disable-background-networking'])
 for role in ('engineer','reviewer'):
  p=login(role)
  calls=[]
  p.on('request',lambda r:calls.append((r.method,r.url.split('/api/v1/')[-1])))
  bar=p.locator('article .liveBar[data-live=cloudPage]')
  bar.locator('select').select_option('5')
  p.click('[data-cloud=scope][data-value=fixture]')
  with p.expect_response(lambda r:'/live/cloudPage' in r.url):
   p.wait_for_timeout(6800)
  bar.locator('[data-toggle]').click()
  assert bar.get_attribute('data-mode')=='paused'
  calls.clear()
  p.wait_for_timeout(6300)
  assert ('GET','live/cloudPage') not in calls
  refresh(p);snap(p,role+'-paused')
  with p.expect_response(lambda r:'/live/cloudPage' in r.url):
   bar.locator('[data-toggle]').click()
  bar.locator('select').select_option('0')
  p.click('[data-cloud=scope][data-value=live]')
  assert bar.get_attribute('data-mode')=='off'
  refresh(p);snap(p,role+'-off')
  assert not [c for c in calls if c[1] in ('public-read','cloud-change','workspace')]
  nav=p.locator('nav [data-tab]').evaluate_all('els=>els.map(e=>e.dataset.tab)')
  for tab in set(nav):
   item=p.locator('nav [data-tab="'+tab+'"]').first
   if not item.is_visible():continue
   item.click()
   p.wait_for_timeout(160)
   assert not p.get_by_text('重新载入页面',exact=True).count()
   assert p.locator('article .liveBar [data-now]').count(),tab
   assert not p.locator('article .liveBar [data-stop]').count()
  print(role,len(set(nav)),errors,flush=True)
  p.close()
 assert not errors
