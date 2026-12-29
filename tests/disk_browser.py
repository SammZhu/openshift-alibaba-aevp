from pathlib import Path
from playwright.sync_api import sync_playwright
import json,os
root=Path(os.environ['PGHOST'])
assert root.parent==Path('/tmp') and root.name.startswith('aevp-cloud-')
keys=json.loads((root/'sessions.json').read_text())['north']
errors=[]
with sync_playwright() as pw:
 b=pw.chromium.launch(channel='chrome')
 for role in ('engineer','reviewer'):
  p=b.new_page(viewport={'width':1440,'height':1030},locale='zh-CN')
  p.set_default_timeout(5000)
  p.on('pageerror',lambda e:errors.append(str(e)[:80]))
  p.route('**/*',lambda route:route.continue_() if route.request.url.startswith('http://127.0.0.1:49359/') else route.abort())
  p.goto('http://127.0.0.1:49359/')
  p.click('[data-login-role='+role+']')
  p.fill('#key',keys[role]);p.click('#login')
  print(role,errors,flush=True)
  p.click('nav [data-tab=diskGuard]')
  p.wait_for_selector('.dgHead')
  if role=='engineer': eng=p
  else: rev=p
 def act(p,op):
  p.locator('[data-dg='+op+']').click(timeout=13000)
 def shot(p,name):
  p.screenshot(path='.ansible/disk-shots/'+name+'.png',full_page=True)
 rev.locator('#dgPolicy input').first.fill('10')
 rev.select_option('#dgPolicy select','10')
 act(rev,'policy')
 rev.wait_for_selector('.warn',timeout=10000)
 act(eng,'plan')
 rev.wait_for_selector('[data-dg=approve]',timeout=12000)
 shot(rev,'approval')
 act(rev,'approve')
 eng.wait_for_selector('[data-dg=run]',timeout=14000)
 shot(eng,'before')
 act(eng,'run')
 eng.locator("#dg").get_by_text("份缓存 SHA-256 一致",exact=False).wait_for(timeout=20000)
 eng.wait_for_timeout(2400)
 shot(eng,'after')
 print(eng.locator('#dg').inner_text(),errors)
 for page,op in [(eng,'approve'),(rev,'run')]:
  assert page.evaluate("""async op=>(await fetch('/api/v1/disk-guard',{method:'POST',headers:{Authorization:'Bearer '+key,'Content-Type':'application/json','X-Portal-Expected-Role':model.role},body:JSON.stringify({op,id:'abc'})})).status""",op)==403
 act(eng,'plan')
 eng.get_by_text('没有新增可合并范围',exact=False).first.wait_for(timeout=10000)
 rev.locator('#dgPolicy input').first.fill('75')
 act(rev,'policy')
 rev.wait_for_selector('.good',timeout=10000)
 eng.click('nav [data-tab=alertCenter]')
 eng.wait_for_selector('#dgAlert button')
 eng.click('#dgAlert button')
 eng.wait_for_selector('.dgHead')
 assert not errors
 print('PASS')
