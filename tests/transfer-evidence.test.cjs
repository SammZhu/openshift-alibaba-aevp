const test=require('node:test'),assert=require('node:assert/strict')
const src=require('node:fs').readFileSync('backend/app.js','utf8')
const state=require('node:vm').runInNewContext(src.slice(src.indexOf('function transferEvidence'),src.indexOf('function transferPaint'))+';transferEvidence')
function check(m={},rule={}){
 return state({now:1000,records:{C:{phase:'pull',at:990,done:64,...m}},rules:{C:rule},sizes:{C:128}},'C')
}
test('接收完成与验签通过分别显示',()=>{
 assert.equal(check().active,true)
 assert.equal(check({done:128}).status,'等待验签')
 const signed={phase:'verified',done:128,digest:'c'.repeat(64)}
 assert.equal(check(signed).verified,true)
 for(const bad of [{done:0},{digest:''},{digest:'g'.repeat(64)}])assert.equal(check({...signed,...bad}).verified,false)
})
test('过期或时间异常的拉取不显示为进行中',()=>{
 for(const at of [820,1001,undefined])assert.equal(check({at}).status,'等待更新')
 assert.equal(check({at:821}).active,true)
})
test('等待指令确认与暂停和取消分开',()=>{
 assert.equal(check({rev:'1'},{rev:'2'}).pending,true)
 assert.equal(check({phase:'paused',rev:'2'},{rev:'2'}).status,'已暂停')
 assert.equal(check({phase:'cancelled'}).status,'已取消 · 保留断点')
})
