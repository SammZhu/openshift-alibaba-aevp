const test=require('node:test'),assert=require('node:assert/strict')
const src=require('node:fs').readFileSync('backend/app.js','utf8')
const {mbPairs,mbFresh,mbProtection}=require('node:vm').runInNewContext(src.slice(src.indexOf('function mbPairs'),src.indexOf('function mbDraw'))+';({mbPairs,mbFresh,mbProtection})')
const row=name=>({group:'db',name,old:name})
const db=(a,b)=>mbPairs({baseline:a},{baseline:b})[3]
test('数据库按名称对齐，缺项和重复不报差异',()=>{
 const a=['平台','north','south'].map(row)
 assert.equal(db(a,a.slice().reverse()).diff,false)
 assert.equal(db(a,[...a.slice(0,2),{...a[2],old:'changed'}]).diff,true)
 for(const partial of [[],a.slice(0,2),[a[0],a[1],a[1]],[a[0],a[1],{...a[2],old:''}]]){
  assert.equal(db(partial,partial).ok,false)
  assert.equal(db(a,partial).diff,false)
 }
})
test('运行端采集仅允许有效在线十分钟窗口',()=>{
 const fresh=(at,online=true)=>mbFresh({online,serverTime:1000,observed:{at,checks:[]}})
 assert.equal(fresh(400),true)
 for(const t of [399,1001,null,NaN,undefined])assert.equal(fresh(t),false)
 assert.equal(fresh(999,false),false)
})
test('保留策略同时列出保护条件',()=>{
 const a={pinned:true,power:'Running',at:new Date(0).toISOString()}
 assert.equal(mbProtection(a,2,{keep:2,days:30},1000),'固定保护 · 最近批次保护 · 保留期内 · 副本运行中')
})
