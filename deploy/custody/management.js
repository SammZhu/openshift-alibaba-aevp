const el=id=>document.getElementById(id)
let token='',step=0,id=''
document.addEventListener('click',async e=>{
 const op=e.target.dataset.op
 if(!op||document.body.inert)return
 document.body.inert=true
 el('note').textContent='正在验证，请等待…'
 try{
  const send=async data=>{
   const r=await fetch('/action',{method:'POST',headers:{'X-Desk':token,'Content-Type':'application/json'},body:JSON.stringify(data)})
   if(!r.ok)throw Error()
   return r.json()
  }
  if(op==='login')token=(await send({op,seat:el('seat').value,otp:el('otp').value})).token
  if(op==='logout'){await send({op});location.reload();return}
  const x=await send({op:op==='login'?'state':op,step,id})
  el('auth').hidden=true
  el('panel').hidden=false
  step=x.step;id=x.id
  el('title').textContent='保管席 '+(x.seat==='1'?'A':'B')+'　·　'+step+' / '+x.steps.length
  el('steps').replaceChildren(...x.steps.map((s,i)=>{
   const row=document.createElement('li'),state=document.createElement('b')
   state.textContent=i<step?'已通过':i>step?'待执行':x.failed?'已阻断':id?'待另一席复核':'可申请'
   row.append(s,state);return row
  }))
  for(const [name,on] of Object.entries({request:!id&&step<x.steps.length,confirm:x.canConfirm,cancel:!!id}))
    document.querySelector('[data-op='+name+']').disabled=x.failed||!on
  el('note').textContent=x.failed?'执行失败，后续步骤已阻断':step===x.steps.length?'隔离演练通过，未变更正式节点':'进度已更新'
 }catch{el('note').textContent='请求未完成，请刷新核对身份与执行状态。'}
 finally{el('otp').value='';document.body.inert=false}
})
