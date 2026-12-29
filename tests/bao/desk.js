const el=id=>document.getElementById(id),btn=op=>document.querySelector('[data-op='+op+']')
let session='', version=0
const names={part:'提交解封分片',lock:'重新封印',backup:'创建恢复点',prepare:'申请恢复',restore:'复核并恢复',approve:'独立授权',revoke:'紧急撤销'}
async function api(op,extras={}){
 const res=await fetch('/action',{method:'POST',headers:{'Content-Type':'application/json','X-Desk':session},body:JSON.stringify({op,...extras})})
 if(!res.ok)throw Error()
 return res.json()
}
async function refresh(){
 const x=await api('state')
 version=x.version
 el('who').textContent='保管员 '+(x.seat==='1'?'A':'B')+'　·　独立会话'
 el('login').hidden=true
 btn('logout').hidden=el('home').hidden=el('history').hidden=false
 el('seal').textContent=x.sealed?'已封印':'已解封'
 el('quorum').textContent='门限 '+x.t+' / '+x.n+'　·　'+(x.sealed?'已提交 '+x.progress+' 份，等待不同席位':'重新封印将停止后续核验。')
 el('scope').textContent=x.sealed?'暂停使用':!version?'未录入':'v'+version+' · '+(x.used?'已消费':x.approved?'已批准':'未授权')
 el('copy').textContent=x.site?'v'+x.site.version+' · 已归档':'无恢复点'
 el('details').textContent=x.site?(x.pending?(x.canRestore?'请核对版本并复核　·　':'等待另一席位确认　·　'):'')+'AES-256-GCM　 /　'+x.site.size+' B　 /　SHA-256 前缀 '+x.site.digest:'尚未创建密文快照'
 btn('part').disabled=!x.sealed
 btn('lock').disabled=x.sealed
 btn('approve').disabled=x.sealed||!version||x.used||x.pending||x.approved
 btn('backup').disabled=x.sealed||!version||x.pending
 btn('prepare').disabled=x.sealed||!x.site||x.pending
 btn('restore').disabled=x.sealed||!x.pending
 el('events').replaceChildren()
 for(const ev of x.events){
  const row=document.createElement('div')
  for(const v of [ev.at,'保管员 '+(ev.seat==='1'?'A':'B'),names[ev.op],'成功']){
   const item=document.createElement(v==='成功'?'em':'span')
   item.textContent=v;row.append(item)
  }
  el('events').append(row)
 }
}
document.addEventListener('click',async ev=>{
 const op=ev.target.dataset.op
 if(!op||document.body.inert)return
 document.body.inert=true
 el('note').textContent='正在核对安全服务…'
 try{
  if(op==='login')session=(await api(op,{seat:el('seat').value,otp:el('otp').value})).token
  else if(op==='logout'){await api(op);location.reload();return}
  else if(op!=='state')await api(op,{version,otp:el('grant').value})
  await refresh()
  el('note').textContent=names[op]?names[op]+'成功':'状态已更新'
 }catch{el('note').textContent='请求被拒绝，请检查席位、动态码或当前状态。'}
 finally{el('otp').value=el('grant').value='';document.body.inert=false}
})

window.addEventListener('focus',()=>{
 if(session&&!document.body.inert&&!el('grant').value)refresh().catch(()=>{el('note').textContent='状态刷新失败，请重新核对'})
})
