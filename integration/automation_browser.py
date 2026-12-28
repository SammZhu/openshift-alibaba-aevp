def check(engineer, reviewer, out, request):
    e=engineer
    def open_tab(page,name):
        page.click('nav [data-tab='+name+']')
        page.locator('#au .hero').wait_for(timeout=15000)
    def click(k):
        e.locator('#au [data-au="'+k+'"]').first.click(timeout=10000)
    def choose(k,x):
        e.locator('#au [data-field="'+k+'"]').select_option(x)
    def snap(name):
        e.screenshot(path=str(out/('auto-'+name+'.png')),full_page=True)
    def wait(status):
        try:
            e.locator('#au .hero .tag').get_by_text(status,exact=True).or_(e.locator('#au .hero .tag').filter(has_text=status)).first.wait_for(timeout=65000)
        except Exception:
            raise AssertionError(e.locator('#au').evaluate('x=>x.shadowRoot.textContent.slice(-400)'))
    open_tab(e,'automation')
    snap('version')
    click('p4')
    snap('form')
    choose('版本','candidate')
    choose('条件','1')
    choose('edit-zone','1')
    choose('edit-rep','3')
    choose('edit-verify','1')
    choose('edit-disk','false')
    assert e.locator('#au [data-field=edit-verify]').input_value()=='0'
    choose('edit-disk','true')
    snap('debug')
    click('start')
    wait('检查失败')
    snap('fault')
    click('retry')
    wait('检查通过')
    click('s1')
    assert e.locator('#au .book').filter(has_text='目录通过').count()==6
    snap('events')
    click('p2')
    choose('快照','5')
    choose('基准','0')
    with e.expect_download() as dl:
        click('export')
    assert 'worker_target: 3' in dl.value.path().read_text()
    snap('state')
    click('p6')
    choose('快照','6')
    choose('副本数','4')
    choose('维护取值','renew')
    click('saveCopy')
    e.get_by_text('独立副本已保存',exact=False).first.wait_for()
    click('checkCopy')
    e.get_by_text('离线参数已核对',exact=False).first.wait_for()
    snap('maintenance')
    saved=request('automation','engineer')
    assert saved['branches'][0]['data']['worker_target']==4 and saved['records'][0]['snapshots'][6]['data']['worker_target']==3
    assert saved['branches'][0]['variables']=={'worker_client_action':'renew'}
    click('p4')
    choose('计划','1')
    choose('执行器','AAP')
    assert e.locator('#au [data-field=edit-method] option').count()==1
    choose('edit-ccm','false')
    snap('private')
    with e.expect_response('**/api/v1/automation') as response:
        click('start')
    assert response.value.ok
    e.locator('#au .hero h2').filter(has_text='apsara-lab').wait_for()
    wait('检查通过')
    click('s2')
    snap('aap')
    click('p1')
    snap('params')
    assert 'apsara_from' in e.locator('#au pre').first.inner_text()
    open_tab(reviewer,'installState')
    reviewer.locator('#au [data-au=p5]').click()
    reviewer.screenshot(path=str(out/'auto-review.png'),full_page=True)
    assert not reviewer.locator('#au [data-au=start]').count()
    assert reviewer.evaluate("""async()=> (await fetch('/api/v1/automation',{method:'POST',headers:{Authorization:'Bearer '+key,'Content-Type':'application/json'},body:'{}'})).status""")==403
    e.click('nav [data-tab=overview]')
    reviewer.click('nav [data-tab=overview]')
    # Execute the separately approved installation through the normal queue.
    from time import monotonic,sleep
    from unittest.mock import patch
    import workflow
    review=request(role="engineer")["planning"]["reviews"][0]
    ref=dict(digest=review["digest"])
    request("confirm-deployment","engineer",dict(ref,preview=review["preview"]["digest"]))
    launches=[]
    call=workflow.Controller.call
    def lost(client,path,body=None):
        response=call(client,path,body)
        if path.endswith('/launch/'):
            launches.append(response)
            raise ConnectionResetError()
        return response
    request('run-deployment','engineer',ref)
    deadline=monotonic()+95
    while monotonic()<deadline:
        state=request(role='engineer')['planning']
        batch=state['deployments'][0]
        if batch['phase']=='Succeeded':
            break
        sleep(.3)
    assert batch['phase']=='Succeeded' and len(batch['targets'])==1
    plan=next(h for h in state['history'] if h['targets'][0]['name']=='apsara-lab')
    review=request('freeze-install','engineer',dict(digest=plan['digest']))['planning']['reviews'][0]
    ref=dict(digest=review['digest'])
    request('approve-install','reviewer',ref)
    review=request(role='engineer')['planning']['reviews'][0]
    request('confirm-deployment','engineer',dict(ref,preview=review['preview']['digest']))
    with patch.object(workflow.Controller,'call',lost):
        request('run-deployment','engineer',ref)
        deadline=monotonic()+95
        while monotonic()<deadline:
            state=request(role="engineer")["planning"]
            batch=state['deployments'][0]
            if batch['phase'] not in ('Running','Queued'):
                break
            sleep(.3)
    assert batch['phase']=='Succeeded' and len(launches)==1,(batch['phase'],len(launches))
    assert state['reserved']['active']==0
    records=request("automation","engineer")
    assert len(batch['targets'])==1 and batch['targets'][0]['provider']=='AAP'
    batch=state['deployments'][1]
    local=next(t for t in batch['targets'] if t['provider']=='Local')
    assert {x.get('stage') for x in records['executionEvents'][local['intent']]} >= set(range(6))
    assert records['records'][0]['params']['ccm_enabled'] is False
    assert any(n['variables'].get('apsara_to')=='08c' for n in records['records'][0]['nodes'])
    assert len(records['records'])==3
    assert len(records['records'][0]['events'])==6
    assert len(records['records'][1]['snapshots'])==7
    assert not request("automation","engineer",account="south")["records"]
    request("automation","viewer",status=403)
    request("automation","engineer",dict(url='external'),400)
    request("automation","engineer",dict(plan=records['records'][0]['plan'],target='apsara-lab',version='base',
            provider='Shell',workers=2,retry='',fault=False),400)
    e.click('article .liveBar [data-now]')
    e.locator('article .liveBar [data-now]:enabled').wait_for()
    e.locator('#console[aria-busy=false]').wait_for()
    open_tab(e,'installState')
    choose('记录',batch['id']+'-'+local['name'])
    click('s3')
    assert e.locator('#au .line').filter(has_text='Verify CSI').count()==1
    snap('batch')
    click('maintain')
    assert e.evaluate('scanTargets()')==['public-lab']
    e.locator('nav [data-tab=deploy]').click()
    e.locator('[data-deploy=new]').first.click()
    e.locator('[data-deploy=toggle][data-id=apsara-lab]').click()
    assert e.evaluate('draft.clusters.map(c=>c.slot)')==['apsara-lab']
    snap('single')
    e.click('nav [data-tab=overview]')
    from automation_preview import render
    render(out,records)
