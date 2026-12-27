const {test}=require('node:test')
const assert=require('node:assert/strict')
const read=file=>require('fs').readFileSync('backend/'+file+'.js','utf8')
const scope=require('vm').runInNewContext(
 read('app').split('async function mountIdentity')[0].split('function identityTimeline').slice(1).map(x=>'function identityTimeline'+x).join('')+
 'function batchScope'+read('multi').split('function batchScope')[1].split('async function mountAcceptance')[0]+'\nbatchScope')
test('compare only batch targets to successful same-name receipts at second precision',()=>{
 const report={frames:[{items:{'a/x':{},'b/x':{},'a/y':{}},event:[100]}]}
 const receipt={mode:'Simulation',outcome:'Succeeded',deployment:[{name:'x',state:'Succeeded',completed:6}]}
 const rows=(...times)=>scope(report,times.map(t=>({receipt:{...receipt,finished:new Date(t).toISOString()}})))
 assert.match(rows(101000,99000)[0],/x · 2 项 · .*早于/)
 assert.match(rows(99000)[0],/晚于/)
 assert.match(rows(100500)[0],/待核实/)
 assert.match(rows(101000)[1],/无同名/)
 receipt.outcome='Failed'
 assert.match(rows(101000)[0],/无同名/)
})
