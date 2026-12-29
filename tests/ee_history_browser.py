from pathlib import Path
from playwright.sync_api import sync_playwright
import json,os
root=Path(os.environ['PGHOST'])
assert root.parent==Path('/tmp') and root.name.startswith('aevp-cloud-')
fixture=json.loads(Path("tests/ee_history_fixture.json").read_text())
assert json.loads((root/"north/ee-history-v1.json").read_text())==fixture
keys=json.loads((root/'sessions.json').read_text())['north']
errors=[]
with sync_playwright() as pw:
 b=pw.chromium.launch(channel='chrome')
 for role in ('engineer','reviewer'):
  p=b.new_page(viewport={'width':1440,'height':1030},locale='zh-CN')
  p.set_default_timeout(5000)
  p.on('pageerror',lambda e:errors.append(str(e)[:80]))
  p.route('**/*',lambda route:route.continue_() if route.request.url.startswith('http://127.0.0.1:49382/') else route.abort())
  p.goto('http://127.0.0.1:49382/')
  p.click('[data-login-role='+role+']')
  p.fill('#key',keys[role]);p.click('#login')
  def click(s):
   try:p.locator(s).first.click()
   except Exception:
    print(errors,p.locator('#notice').inner_text()[:100]);raise
  for t in ['overview','fleet','planning','clusters']+(['capacity'] if role=='reviewer' else ['deploy','management']):
   click('nav [data-tab='+t+']')
   if t in ('capacity','planning'):p.screenshot(path=str(root/(t+'.png')))
   click('[data-cloud=history]')
   assert p.locator('.evCounts strong').all_text_contents()==['0']*8
   assert p.locator('.evZone strong').all_text_contents()==[f"{ok} / {total}" for total,ok in fixture["zones"].values()]
   if t=='overview':p.screenshot(path=str(root/(role+'.png')))
   click('[data-cloud=evBack]')
   assert p.evaluate('tab')==t
   print(role,t,flush=True)
  if role=='engineer':
   click('nav [data-tab=snapshot]')
   click('#acmCenter + details > summary')
   assert p.locator('.polar svg text').count()==6
  click('nav [data-tab=cloudPage]')
  for scope in ['fixture','live','history']:
   click('[data-cloud=scope][data-value='+scope+']')
   assert p.locator('.evReport').count()==int(scope=='history')
  with p.expect_response(lambda r:'/api/v1/live/cloudPage' in r.url) as resp:
   click('article .liveBar [data-now]')
  assert resp.value.ok
  p.wait_for_selector('.evReport')
  assert p.evaluate("readMap({status:'denied'},false,false).includes('权限不足')")
  assert p.evaluate("readMap({},false,false).includes('尚未完成')")
  assert p.evaluate("readMap({details:{VPC:[]}},false,false).includes('库存为空')")
  assert p.evaluate("()=>{let a=model.account;model.account='south';let ok=!eeHistorySnapshot();model.account=a;return ok}")
  p.set_viewport_size({'width':390,'height':844})
  assert p.evaluate('document.querySelector(".evReport").scrollWidth<=document.querySelector(".evReport").clientWidth')
  p.locator('.evReport').screenshot(path=str(root/(role+'-mobile.png')))
  p.close()
 b.close()
 assert not errors,errors
