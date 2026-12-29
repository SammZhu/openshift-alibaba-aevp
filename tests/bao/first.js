const $=id=>document.getElementById(id)
let session='',op=''
async function call(action,data={}){
 const r=await fetch('/action',{method:'POST',headers:{'Content-Type':'application/json','X-Desk':session},body:JSON.stringify({op:action,...data})})
 if(!r.ok)throw Error()
 return r.json()
}
async function refresh(){
 const x=await call('view'), saved=x.saved.includes(x.seat), submitted=x.parts.includes(x.seat)
 const step=x.done&&!x.sealed?3:!x.created?0:x.saved.length<3?1:2
 $('login').hidden=true
 $('home').hidden=$('exit').hidden=false
 $('who').textContent='保管员 '+'ABC'[x.seat-1]+'　 /　 独立席位'
 document.querySelectorAll('li').forEach((li,i)=>li.className=i<step?'ok':i===step?'current':'')
 $('status').textContent=['尚未初始化','已核验 '+x.saved.length+' / 3 份','已提交 '+x.progress+' / 2 份','已解封'][step]
 $('title').textContent=['生成三份解封分片',saved?'本席文件已核验':'下载并核验你的分片',submitted?'等待另一席位':'提交本席分片','首次解封成功'][step]
 if(x.done&&x.sealed)$('title').textContent=submitted?'等待另一席位':'重启后重新解封'
 $('hint').textContent=['由保管员 A 发起一次。生成后不可重置，请安排三位持有人分别登录。',saved?'等待其余席位完成文件核验。':'下载前设置独立口令。请重新选择已下载文件，验证口令和分片是否匹配。','请使用下载时设置的口令和原文件。','初始管理令牌已撤销。可继续在独立工作台核验授权及恢复流程。'][step]
 $('fields').hidden=step===0||step===3||step===1&&saved||step===2&&submitted
 $('download').hidden=step!==1
 $('check').parentElement.hidden=step!==1
 $('go').hidden=step===3||step===1&&saved||step===2&&submitted||step===0&&x.seat!=='1'
 $('go').textContent=['生成密钥与分片','确认保管并核验','提交解封',''][step]
 op=x.done&&x.sealed?'resume':['generate','confirm','unlock',''][step]
 $('rows').replaceChildren(...['1','2','3'].map(i=>{
 const row=document.createElement('div'),s=document.createElement('strong')
 row.className='bar'
 s.textContent=x.parts.includes(i)?'已提交':x.saved.includes(i)?'已保管':'待保管'
 row.append('保管员 '+'ABC'[i-1],s)
 return row
 }))
}
document.addEventListener('click',async e=>{
 if(e.target.tagName!=='BUTTON'||document.body.inert)return
 document.body.inert=true
 $('note').textContent='正在核验…'
 try{
 const id=e.target.id,password=$('pass').value
 if(id==='exit'){await call('logout');location.reload();return}
 if(id==='enter')session=(await call('login',{seat:$('seat').value,otp:$('otp').value})).token
 if(id==='download'){
 const {packet}=await call('download',{password})
 const a=document.createElement('a')
 a.href=URL.createObjectURL(new Blob([packet],{type:'application/octet-stream'}))
 a.download='AEVP-LAB-'+$('seat').value+'.share'
 a.click()
 setTimeout(()=>URL.revokeObjectURL(a.href),10000)
 }
 if(id==='go'){
 if(op==='generate')await call(op)
 else{
 const f=$('packet').files[0]
 if(!f||f.size>1024||op==='confirm'&&!$('check').checked)throw Error()
 await call(op,{packet:await f.text(),password})
 }
 }
 await refresh()
 $('note').textContent=id==='download'?'已请求下载，请重新选择文件并输入口令。':'进度已更新'
 }catch{$('note').textContent='请求被拒绝。请检查席位、动态码、文件及口令。'}
 finally{$('pass').value=$('otp').value=$('packet').value='';$('check').checked=false;document.body.inert=false}
})
