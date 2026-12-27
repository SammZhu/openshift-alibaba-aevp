"""Isolated Chrome fault injection for the portal session controller. No credentials."""
from pathlib import Path
from playwright.sync_api import sync_playwright
s=(Path(__file__).resolve().parents[1]/'backend/app.js').read_text()
with sync_playwright() as w:
 b=w.chromium.launch(channel='chrome')
 for problem in ['jump','401','offline','expired','timeout']:
  p=b.new_page()
  p.route('http://localhost/**',lambda r:r.fulfill(content_type='text/html',body='<div id="console"></div>') if r.request.is_navigation_request() else r.fulfill(json={'remaining':1799,'limit':28000}))
  p.goto('http://localhost/')
  p.add_script_tag(content="""let key='fake',model={},tab='alertCenter',monitorScope='drill',monitorPage=5,monitorFilter=0,monitorIndex=3
  const saveDraft=()=>{},clearLogin=()=>{model=null;key='';sessionEnd=0},notify=()=>{}
  const $=id=>document.getElementById(id);let tick;window.setInterval=f=>tick=f;"""+s[s.index('let sessionEnd'):s.index('async function logout')])
  p.evaluate('sessionEnd=performance.now()+1800000')
  if problem=='jump':
   p.evaluate('Date.now=()=>9999999999999;tick()')
  else:
   count=[]
   def handle(r):
    count.append(1)
    if problem=='timeout' and len(count)==1:
     # Leave this response pending until the real browser AbortSignal fires.
     return
    if problem=='offline' and len(count)==1:return r.abort()
    if problem=='expired' or (problem=='401' and len(count)==1):return r.fulfill(status=401,json={})
    r.fulfill(json={'remaining':1799,'limit':28000})
   p.route('**/browser-session',handle)
   ok=p.evaluate("contactSession('activity').catch(()=>{})")
   if problem=='timeout':
    assert ok and len(count)==2
    assert p.evaluate("contactSession('activity')")
  print(problem)
  assert p.evaluate('!!model')==(problem!='expired')
  p.close()
