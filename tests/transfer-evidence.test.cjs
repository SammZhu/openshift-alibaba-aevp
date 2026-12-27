const test=require('node:test'),assert=require('node:assert/strict')
const src=require('node:fs').readFileSync('backend/app.js','utf8')
const valid=require('node:vm').runInNewContext(src.slice(src.indexOf('function archiveVerified'),src.indexOf('let selectedStore'))+';archiveVerified')
test('只统计在线、未过期、无坏块且摘要与长度完整的节点回读',()=>{
 const j={state:'校验通过',total:22,done:22,digest:'a'.repeat(64)}
 const v={fresh:true,sizes:{A:22},stores:{lab:{online:true,items:{A:j}}}}
 assert.ok(valid(v,'lab','A'))
 for(const delta of [{bad:[2]},{total:0},{done:21},{digest:'x'},{state:'回读校验'}]){
  v.stores.lab.items.A={...j,...delta}
  assert.ok(!valid(v,'lab','A'))
 }
 v.stores.lab.items.A=j
 assert.ok(!valid({...v,fresh:false},'lab','A'))
 assert.ok(!valid(v,'linux','A'))
 v.stores.lab.online=false
 assert.ok(!valid(v,'lab','A'))
})
