import json
import secrets
import threading
import time
from http.server import HTTPServer
from playwright.sync_api import sync_playwright
from desk import Handler, Desk, ORIGIN
from management import Review, STEPS
from portal_otp import code
from pathlib import Path


class View(Handler):
    def do_GET(self):
        if self.headers.get('Host')!='127.0.0.1:49189' or self.path not in ('/','/desk.js'):
            return self.respond(403,b'{}')
        js=self.path=='/desk.js'
        self.respond(200,Path('deploy/custody/management.'+('js' if js else 'html')).read_bytes(),
                     'text/javascript' if js else 'text/html')


def verify(base, flow):
    review=Review()
    seeds={seat:secrets.token_bytes(32) for seat in ('1','2')}
    class Trial(Desk):
        def request(self,token,req):
            if req['op'] in ('login','logout'):
                return super().request(token,req)
            seat,end=self.sessions[token]
            if end<=time.monotonic():
                raise PermissionError
            return review.handle(seat,req,lambda index:next(flow))
    with HTTPServer(('127.0.0.1',49189),View) as server:
        server.desk=Trial(base,seeds)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            with sync_playwright() as pw:
                browser=pw.chromium.launch(channel='chrome')
                def click(page,op):
                    page.locator('[data-op='+op+']').click(timeout=5000)
                    page.locator('body:not([inert])').wait_for(timeout=150000)
                    assert '请求未完成' not in page.locator('#note').inner_text()
                a,b=browser.new_page(),browser.new_page()
                for seat,p in zip(seeds,(a,b)):
                    p.goto(ORIGIN)
                    p.select_option('#seat',seat)
                    p.fill('#otp',code(seeds[seat],int(time.time())//30).decode())
                    click(p,'login')
                for index in range(len(STEPS)):
                    click(a,'state')
                    click(a,'request')
                    assert a.locator('[data-op=confirm]').is_disabled()
                    try:
                        review.handle('1',dict(op='confirm',step=index,id=review.pending[1]),None)
                    except PermissionError:
                        pass
                    else:
                        raise AssertionError
                    click(b,'state')
                    click(b,'confirm')
                    assert review.index==index+1
                assert '隔离演练通过' in b.locator('#note').inner_text()
                import tempfile
                with tempfile.NamedTemporaryFile(prefix='aevp-result-',suffix='.png',delete=False) as f:
                    b.screenshot(path=f.name,full_page=True)
                    print(f.name)
                browser.close()
                print('PASS separate OTP browser contexts, blocked self-review, 5 approvals')
        finally:
            server.shutdown()
