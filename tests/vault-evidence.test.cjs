const test=require('node:test'),assert=require('node:assert/strict')
const src=require('node:fs').readFileSync('backend/app.js','utf8')
const evidence=require('node:vm').runInNewContext(src.slice(src.indexOf('function vaultEvidence'),src.indexOf('function vaultOverview'))+';vaultEvidence')
const r={batch:'C',portable:{phase:'已签名',size:100}},digest='c'.repeat(64)
function status(mac={},item={},fresh=true){
 return evidence(r,{fresh,at:1000,stores:{lab:{online:true,items:{C:{state:'校验通过',done:100,total:100,digest,...item}}}},mac:{C:{done:100,phase:'verified',digest,...mac}}})
}
test('同批次整包摘要相同才能计入一致',()=>{
 assert.equal(status().match,true)
 assert.equal(status({digest:'d'.repeat(64)}).result,'摘要不一致')
 assert.equal(status({digest:''},{digest:''}).match,false)
 assert.equal(status({done:99}).verified,false)
})
test('无效归档状态不会覆盖独立验签结果',()=>{
 for(const x of [status({},{bad:[2]}),status({},{done:99}),status({},{},false)]){
  assert.equal(x.verified,true)
  assert.equal(x.match,false)
 }
})
test('拉取未完成、回报超时和等待验签分开显示',()=>{
 assert.equal(status({phase:'pull',at:999,done:25}).mac,'拉取中')
 assert.equal(status({phase:'pull',at:800,done:25}).mac,'等待更新')
 assert.equal(status({phase:'pull',at:999}).mac,'等待验签')
 assert.equal(evidence(r,{stores:{}}).mac,'等待回报')
})
