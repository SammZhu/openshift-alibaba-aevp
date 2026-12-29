import sys,os,json,time,secrets
from pathlib import Path
sys.path.insert(0,'backend')
import server,portal_otp
from playwright.sync_api import sync_playwright
import threading
lab=Path(os.environ['PGHOST'])
assert lab.parent==Path('/tmp') and lab.name.startswith('aevp-cloud-')
with server.runtime('Standalone') as mirror, server.create(lab,49187,mirror,None,sso=False,tls=None) as web:
    web.leases=server.BrowserSessions()
    web.otp=portal_otp.TeachingOTP(lab)
    seeds={r:secrets.token_bytes(32) for r in ('engineer','reviewer')}
    web.otp.save({r:dict(secret=s.hex(),last=0,bound=int(time.time())) for r,s in seeds.items()})
    threading.Thread(target=web.serve_forever,daemon=True).start()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='chrome')
        pages=[]
        def click(p,action,label):
            p.locator('[data-custody="'+action+'"]').click()
            p.locator('#custodyState').get_by_text(label,exact=False).first.wait_for(timeout=5000) if False else p.wait_for_function('s=>document.querySelector("#custodyState").textContent.includes(s)',arg=label,timeout=5000)
        for role,seed in seeds.items():
            p=browser.new_page()
            p.set_default_timeout(7000)
            p.goto('http://127.0.0.1:49187')
            p.click('[data-login-role='+role+']')
            p.fill('#otpCode',portal_otp.code(seed,int(time.time())//30).decode())
            p.click('#otpEnter')
            p.click('nav [data-tab=security]')
            click(p,'','等待四份')
            pages.append(p)
        keys={k:secrets.token_hex(20).upper() for k in ['A','B','C','admin']}
        (web.otp.file.parent/'recipients.json').write_text(json.dumps(keys))
        e,r=pages
        click(e,'','等待工程师')
        click(e,'submit','等待复核员')
        assert not e.locator('[data-custody=approve]').count()
        click(r,'','等待复核员')
        click(r,'approve','已批准')
        click(r,'cancel','等待工程师')
        browser.close()
        print('PASS FreeOTP roles, submission, review and revocation')
    web.shutdown()
