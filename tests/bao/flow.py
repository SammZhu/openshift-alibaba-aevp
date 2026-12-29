import os,pathlib,subprocess,secrets,time
from portal_otp import code
import desk


def flow(browser,out,root,other,deny):
    seeds={i:secrets.token_bytes(32) for i in ('1','2')}
    server=desk.start(root,seeds)
    def click(page,op,expect='成功'):
        page.locator('[data-op='+op+']').click(timeout=5500)
        page.locator('body:not([inert])').wait_for(timeout=135000)
        msg=page.locator('#note').inner_text()
        assert expect in msg,(op,msg)
    def shot(page,name):
        page.screenshot(path=out/(name+'.png'),full_page=True)
    def login(seat):
        page=browser.new_page(viewport={'width':1340,'height':920},locale='zh-CN')
        page.goto(desk.ORIGIN)
        page.select_option('#seat',seat)
        if seat=='1':
            shot(page,'login')
            page.fill('#otp','00000')
            click(page,'login','拒绝')
        if time.time()%30>27: time.sleep(31-time.time()%30)
        otp=code(seeds[seat],int(time.time())//30).decode()
        page.fill('#otp',otp)
        click(page,'login','更新')
        try:
            server.desk.login(seat,otp)
            raise AssertionError
        except PermissionError:
            pass
        return page
    a,b=login('1'),login('2')
    def approve(page):
        if time.time()%30>25: time.sleep(31-time.time()%30)
        page.fill('#grant',code(other,int(time.time())//30).decode())
        click(page,'approve')
    approve(a)
    shot(a,'grant')
    click(b,'revoke')
    deny()
    shot(b,'revoked')
    click(a,'state','更新')
    click(a,'backup')
    meta=server.desk.file.read_text()
    assert 'blob' not in meta
    click(a,'lock')
    click(a,'part')
    click(a,'part','拒绝')
    click(a,'state','更新')
    shot(a,'quorum')
    click(b,'state','更新')
    click(b,'part')
    subprocess.run(['ansible-playbook','-i','localhost,','tests/bao/recreate.yml','-e','site_volume='+os.environ.get('LAB_VOLUME','aevp-custody-site-lab')],check=True,stdin=subprocess.DEVNULL,capture_output=True)
    result=subprocess.run(['podman','exec','-i','aevp-broker-test','/opt/ee/bin/python','-'],input=b"""from broker import *
api(ITEM,AUTH.read_text(),{'data':{'version':999,'used':True}})
""",capture_output=True)
    assert result.returncode==0
    click(a,'state','更新')
    click(a,'prepare')
    click(a,'restore','拒绝')
    click(b,'state','更新')
    shot(b,'pending-restore')
    click(b,'restore')
    if b.locator('#seal').inner_text()=='已封印':
        click(a,'state','更新')
        click(a,'part')
        click(b,'part')
    assert desk.archive('verify')==b'1'
    deny()
    shot(b,'restored')
    click(a,'state','更新')
    time.sleep(30-time.time()%30+.2)
    approve(a)
    server.shutdown()
    server.server_close()
    print('PASS A/B FreeOTP, replay, revoke, split unseal, persistent volume recreation, dual restore and reapproval')
