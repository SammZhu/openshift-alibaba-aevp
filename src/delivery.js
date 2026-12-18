let gitopsScene = 0, importedLedger = null, importWarning = ''
function gitopsView(){
  const picks = targets()
  const scenes = ['同步完成','版本漂移','健康检查失败']
  const cards = picks.map(c=>{
    const row = evidenceFor(c)
    if (row.reasons.length) return '<div class="panel topgap"><h2>'+esc(c.name)+'</h2>'+
      note('暂停交付 · '+esc(row.reasons.join('、')),true)+'</div>'
    const release = JSON.parse(JSON.stringify(storefront.release))
    release.spec.runRef = c.name
    const {application,applicationSet} = deliveryPlan(storefront.delivery,release,row,c.name)
    const actual = {...application,status:{
      sync:{status:'Synced',revision:gitopsScene===1?release.spec.previousRevision:release.spec.revision},
      health:{status:gitopsScene===2?'Degraded':'Healthy'}}}
    const view = observeApplication(application,actual)
    return '<div class="panel topgap"><div class="space"><h2>'+esc(application.metadata.name)+'</h2>'+
      '<div class="row">'+chip(view.sync,view.sync==='Synced'?'ok':'hold')+
      chip(view.health,view.health==='Healthy'?'ok':'err')+'</div></div>'+
      '<p class="small">'+row.hub+' / '+row.namespace+' · '+row.decision+'</p>'+
      '<div class="numbers topgap">'+[['目标提交',release.spec.revision.slice(0,8)],
        ['观测提交',view.observedRevision.slice(0,8)],['交付状态',view.phase],['工程验收','未实测']]
      .map(([label,value])=>'<div class="metric"><small>'+label+'</small><b>'+value+'</b></div>').join('')+'</div>'+
      '<details><summary>ApplicationSet · 已冻结目标</summary>'+codeBlock(applicationSet)+'</details>'+
      '<details><summary>Application · 模拟观测</summary>'+codeBlock(actual)+'</details></div>'
  })
  return title('GitOps 应用交付','storefront · retail-demo · 仅预览已选目标',
    action('nav:fleet','选择集群')+action('nav:ledger','查看作业记录 →','primary'))+
    '<div class="panel"><div class="space"><h2>模拟观测</h2>'+seg('gitopsScene',scenes,gitopsScene)+'</div>'+
    '<div class="topgap">'+note('复用 ACM 放置决策，按集群生成清单。版本漂移时，即使健康检查正常也暂停验收。此处不创建真实资源。')+
    '</div></div>'+(cards.join('')||empty('未选择目标','请从拓扑选择候选集群。','fleet','选择集群'))
}

function validateLedger(doc) {
  const token = /^[a-z][a-z0-9-]{0,30}$/
  const unique = new Set()
  if(doc?.format!=='aevp-ledger/v1'||doc.tenant!==demoScope.tenant||doc.namespace!==demoScope.namespace||
    doc.liveEvidence!==false||doc.verdict!=='NOT_TESTED'||!Array.isArray(doc.jobs)||doc.jobs.length>1000) return false
  return doc.jobs.every(row=>{
    const g = row?.gitops
    if(!row || unique.has(row.job)||typeof row.job!=='string'||!/^[a-f0-9]{64}$/.test(row.job)||
      typeof row.request!=='string'||!token.test(row.request)||
      !['public-lab','apsara-lab'].includes(row.sample)||
      row.hub!==(row.sample==='public-lab'?'hub-main':'hub-private')||
      !['Running','Succeeded','Failed','Cancelled'].includes(row.phase)||
      !['Pending','Sent','Cancelled'].includes(row.dispatch))return false
    unique.add(row.job)
    return g===null || (g && ['OutOfSync','Synced','Unknown'].includes(g.sync) &&
      ['Healthy','Degraded','Progressing','Unknown'].includes(g.health) &&
      ['Healthy','OutOfSync','Degraded','Progressing','Blocked'].includes(g.phase))
  })
}

async function importLedger(file) {
  if(!file)return
  try {
    if(file.size>2000000)throw Error()
    const data=JSON.parse(await file.text())
    if(!validateLedger(data))throw Error()
    importedLedger=data
    importWarning=''
  } catch {
    importedLedger=null
    importWarning='无法读取此快照，请选择当前演练域导出的 ledger.json 或 restored.json。'
  }
  if(screen==='ledger')render()
}

function ledgerView(){
  const jobs=importedLedger?.jobs||[]
  return title('作业与恢复','PostgreSQL · 双 Hub 独立演练记录 · 只读导入',
    action('nav:delivery','返回应用交付'))+
    '<div class="panel"><div class="space"><h2>元数据快照</h2>'+chip('NOT_TESTED','hold')+'</div>'+
    '<p>选择 Ansible 导出的 ledger.json 或 restored.json。仅在本页查看，不写回数据库。请勿上传数据库备份。</p>'+
    '<input type="file" aria-label="导入作业快照" accept=".json" data-field="ledgerFile">'+
    (importWarning?note(importWarning,true):'')+'</div>'+
    '<div class="panel topgap"><div class="space"><h2>作业记录 · '+jobs.length+'</h2>'+
    (importedLedger?action('clearLedger','清除预览','link'):'')+'</div>'+
    (jobs.map(j=>'<div class="item"><div class="listrow"><span><b>'+esc(j.sample)+'</b><small class="block">'+esc(j.hub)+' / '+esc(j.request)+'</small></span>'+
      '<span>'+esc(j.gitops?.sync??'等待观测')+' · '+esc(j.gitops?.health??'未知')+
      '<small class="block">交付状态 · '+esc(j.gitops?.phase??'等待派单')+'</small></span>'+
      chip(j.phase,j.phase==='Succeeded'?'ok':j.phase==='Running'?'info':'hold')+'</div>'+
      '<small class="mono">'+esc(j.job)+' · '+esc(j.dispatch)+'</small></div>').join('')||
    '<p class="small">还没有导入作业记录。重启前后可对照同一作业 ID 和派单状态。</p>')+'</div>'
}
