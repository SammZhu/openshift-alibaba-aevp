import os,secrets,time,sys,subprocess
from pathlib import Path
from playwright.sync_api import sync_playwright
from portal_otp import code
import wizard,desk

root=Path(os.environ['PGHOST'])
assert root.parent==Path('/tmp') and root.name.startswith('aevp-cloud-')
out=root/'screenshots'
out.mkdir(exist_ok=True)
seeds={i:secrets.token_bytes(32) for i in '123'}
server=wizard.start(root,seeds)
def click(p,id,ok=True):
    p.locator('#'+id).click()
    p.locator('body:not([inert])').wait_for(timeout=90000)
    assert ('拒绝' not in p.locator('#note').inner_text())==ok,id

def proof(p,i):
    p.fill('#pass',passwords[i])
    p.set_input_files('#packet',str(root/(i+'.share')))

def shot(p,name):
    p.screenshot(path=out/(name+'.png'),full_page=True)

passwords={i:secrets.token_urlsafe(24) for i in seeds}
pages={}
with sync_playwright() as pw:
    browser=pw.chromium.launch(channel='chrome')
    for i,seed in seeds.items():
        p=pages[i]=browser.new_page(viewport={'width':1280,'height':870})
        p.goto(desk.ORIGIN)
        p.select_option('#seat',i)
        if time.time()%30>27: time.sleep(31-time.time()%30)
        p.fill('#otp',code(seed,int(time.time())//30).decode())
        click(p,'enter')
        if i=='1':
            shot(p,'initial')
            click(p,'go')
        if i=='2': shot(p,'download')
        p.fill('#pass',passwords[i])
        with p.expect_download() as dl: click(p,'download')
        dl.value.save_as(root/(i+'.share'))
        proof(p,i)
        p.check('#check')
        p.fill('#pass',secrets.token_urlsafe(24))
        click(p,'go',False)
        proof(p,i)
        p.check('#check')
        click(p,'go')
    for i in '12':
        p=pages[i]
        click(p,'refresh')
        if i=='2':
            shot(p,'unlock')
            proof(p,'1')
            click(p,'go',False)
        proof(p,i)
        click(p,'go')
    assert '首次解封成功' in p.inner_text('#title')
    shot(p,'done')
    subprocess.run(['podman','restart','aevp-bao-test'],check=True,capture_output=True)
    time.sleep(4)
    import json
    assert json.loads(desk.archive('state'))['sealed']
    for i in '13':
        p=pages[i]
        click(p,'refresh')
        proof(p,i)
        click(p,'go')
        if i=='1':
            assert not p.locator('#go').is_visible()
        else:
            shot(p,'resumed')
    assert not json.loads(desk.archive('state'))['sealed']
    browser.close()
server.shutdown()
server.server_close()
print('PASS encrypted downloads, wrong passwords, cross-seat denial, quorum, initial provisioning')
