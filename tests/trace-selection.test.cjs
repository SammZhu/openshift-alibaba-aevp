const {test}=require('node:test')
const assert=require('node:assert/strict')
const fs=require('node:fs'), vm=require('node:vm')
const source=fs.readFileSync(process.env.TRACE_SOURCE||'backend/app.js','utf8')
const queue=['apsara-lab','public-lab','public-lab'].map((target,i)=>({
  id:'task'+i,target,kind:'Release',phase:'Succeeded',release:{job:'job'+i,revision:i===2?'other':'shared'}
}))
const page={model:{queue,repository:{head:'other'}},render(){},esc:String,opsQueueRows:()=>'',scanUI:{},tvQuery:'',tvTarget:'',tvId:''}
vm.runInNewContext(source.slice(source.indexOf('function tvRows('),source.indexOf('function tvDrill('))+
 source.slice(source.indexOf('function tvAction('),source.indexOf('function opsQueueRows(')),page)
test('keep selected job when broadening to the same commit',()=>{
 page.tvAction({tv:'job',id:'job1'})
 page.tvAction({tv:'commit'})
 assert.equal(page.tvRows().length,2)
 assert.match(page.tvList(),/作业 job1/)
 assert.match(page.tvList(),/与当前主分支不同/)
 page.tvAction({tv:'clear'})
 assert.equal(page.tvRows().length,3)
 page.tvAction({tv:'select',id:'task2'})
 assert.match(page.tvList(),/与当前主分支一致/)
})
