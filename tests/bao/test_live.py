"""Isolated Portal handlers and browser. Synthetic seats and workspace only."""
import tempfile, shutil, sys, time, subprocess, os, threading, json
from pathlib import Path
from playwright.sync_api import sync_playwright
from http.server import HTTPServer
root=Path.cwd()
sys.path[:0]=[str(root/x) for x in ('backend','persistence','.')]
import server,portal_otp
out=Path(os.getenv('AEVP_SHOTS','/tmp')).resolve()
with tempfile.TemporaryDirectory(dir='/tmp') as t:
    home=Path(t)
    for f in ['live.py','status.py']:
        shutil.copy(root/'deploy/custody'/f,home/f)
    sys.path.insert(0,t)
    os.chdir(home)
    import live
    live.read=lambda:dict(initialized=True,sealed=False,standby=False,n=3,t=2,progress=0,observed=int(time.time()))
    Path('audit').mkdir()
    Path('audit/aevp.jsonl').write_text('{}')
    Path('audit/aevp.jsonl').chmod(0o600)
    subprocess.run(['openssl','genrsa','-out','wrap.pem','3072'],capture_output=True,check=True)
    os.environ['AEVP_DESK_SOCKET']=str(home/'desk.sock')
    with live.listen(home/'desk.sock') as channel, HTTPServer(('127.0.0.1',0),server.Handler) as srv, sync_playwright() as pw:
        srv.host='127.0.0.1:'+str(srv.server_port)
        srv.origin='http://'+srv.host
        srv.sso=srv.oidc=None
        srv.identities={}
        srv.leases=server.BrowserSessions()
        srv.otp=portal_otp.TeachingOTP(home)
        seeds={k:os.urandom(20) for k in ('engineer','reviewer','A','B')}
        srv.otp.save({k:dict(last=0,secret=seeds[k].hex(),bound=int(time.time())) for k in portal_otp.ROLES})
        for seat in 'AB':
            wrapped=subprocess.run(['openssl','pkeyutl','-encrypt','-inkey','wrap.pem','-pkeyopt','rsa_padding_mode:oaep','-pkeyopt','rsa_oaep_md:sha256'],input=seeds[seat],capture_output=True,check=True).stdout
            with live.db:
                live.db.execute('INSERT INTO seats(name,secret) VALUES(?,?)',(seat,wrapped))
        for service in (channel,srv):
            threading.Thread(target=service.serve_forever,daemon=True).start()
        browser=pw.chromium.launch(channel='chrome')
        a,b=[browser.new_page(viewport=dict(width=1430,height=1040)) for _ in 'AB']
        def otp(k):
            if time.time()%30>28:
                time.sleep(2)
            return live.code(seeds[k],int(time.time())//30)
        def call(p,op,token=None):
            return p.evaluate("""async ([data,t])=>(await fetch('/api/v1/desk',{method:'POST',headers:{Authorization:'Bearer '+key,'X-Portal-Expected-Role':model.role,'Content-Type':'application/json','X-Desk':t||seatKey},body:JSON.stringify(data)})).status""",[op,token])
        errors=[]
        for role,p,seat in zip(portal_otp.ROLES,[a,b],'AB'):
            p.set_default_timeout(4500)
            p.route('**/api/v1/monitor-alerts',lambda route:route.fulfill(json={k:dict(notices=[],active={}) for k in ('live','drill')}))
            p.route('**/api/v1/transfer',lambda route:route.fulfill(json={'tasks':[],'items':[]}))
            p.on('pageerror',lambda e:errors.append(str(e)[:90]))
            p.on("response",lambda r:errors.append(r.url.split("?")[0]) if r.status>=500 else None)
            p.goto(srv.origin)
            p.wait_for_function("typeof baoDesk==='function'")
            (srv.otp.file.parent/'bao-status.json').write_text(json.dumps(live.read()))
            workspace=dict(permissions=[],role=role,security=srv.otp.view(role,False),account='north',
                           platform=dict(runtime='Standalone',profile='Lite'),maintenance=dict(enabled=False),
                           multi=dict(plans=[]),planning=dict(reviews=[],wizard=dict(gate=dict(rehearsal=True))),repository={},backups=[])
            p.route('**/api/v1/workspace',lambda route:route.fulfill(json=workspace))
            p.evaluate("role=>{returnView={account:'north',role,tab:'security'}}",role)
            p.click('#useOtp')
            p.click('[data-login-role='+role+']')
            p.fill('#otpCode',otp(role))
            p.click('#otpEnter')
            p.click('nav [data-tab=baoDesk]')
            p.wait_for_selector('#baoHealth h2')
            assert call(p,dict(op='request'))==403
            if seat=='A':
                p.get_by_text('实时 0',exact=False).first.wait_for()
                p.screenshot(path=out/'desk-locked.png')
            p.select_option('#seatName',seat)
            p.fill('#seatCode',otp(seat))
            p.click('[data-seat=login]')
            p.wait_for_selector('[data-seat=request]')
        assert call(b,dict(op='state'),a.evaluate('seatKey'))==403
        assert call(a,dict(op='unseal'))==403
        assert a.evaluate('''async ()=> (await fetch('/api/v1/desk',{method:'POST',headers:{Authorization:'Bearer '+key,'X-Portal-Expected-Role':'reviewer','Content-Type':'application/json','X-Desk':seatKey},body:'{"op":"state"}'})).status''')==403
        a.click('[data-seat=request]')
        ident=a.locator('[data-seat=cancel]').get_attribute('data-id')
        assert call(a,dict(op='confirm',id=ident))==403
        assert call(b,dict(op='cancel',id=ident))==403
        b.click('[data-seat=state]')
        b.wait_for_selector('[data-seat=confirm]')
        b.screenshot(path=out/'desk-review.png')
        Path('audit/aevp.jsonl').chmod(0o644)
        assert call(b,dict(op='confirm',id=ident))==403
        Path('audit/aevp.jsonl').chmod(0o600)
        healthy=live.read
        live.read=lambda:dict(healthy(),sealed=True)
        assert call(b,dict(op='confirm',id=ident))==403
        live.read=healthy
        b.click('[data-seat=confirm]')
        b.get_by_text('完成复核',exact=False).wait_for()
        b.screenshot(path=out/'desk-done.png')
        assert call(b,dict(op='confirm',id=ident))==403
        a.click('[data-seat=state]')
        a.click('[data-seat=request]')
        a.click('[data-seat=cancel]')
        a.wait_for_selector('[data-seat=request]')
        a.click('[data-seat=request]')
        expired=a.locator('[data-seat=cancel]').get_attribute('data-id')
        with live.db:
            live.db.execute("UPDATE actions SET at=at-121 WHERE id=?",(expired,))
        assert call(b,dict(op='confirm',id=expired))==403
        assert call(a,dict(op='state'))==200
        old=a.evaluate('seatKey')
        a.click('[data-seat=logout]')
        a.wait_for_selector('#seatCode')
        assert call(a,dict(op='state'),old)==403
        assert a.evaluate('''async code=>(await fetch('/api/v1/desk',{method:'POST',headers:{Authorization:'Bearer '+key,'X-Portal-Expected-Role':model.role,'Content-Type':'application/json'},body:JSON.stringify({op:'login',seat:'B',otp:code})})).status''',otp('B'))==403
        token=b.evaluate('seatKey')
        seat,_,owner=live.sessions[token]
        live.sessions[token]=(seat,0,owner)
        assert call(b,dict(op='state'))==403
        assert not errors,errors
        browser.close()
        srv.shutdown()
        channel.shutdown()
        print('PASS business OTP, seats, isolated sessions, review, cancellation, replay, logout')
