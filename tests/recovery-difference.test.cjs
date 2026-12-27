const {test}=require('node:test')
const assert=require('node:assert/strict')
const source=require('fs').readFileSync('backend/app.js','utf8')
const classify=require('vm').runInNewContext(source.slice(source.indexOf('function rcDifference('),source.indexOf('function rcDraw('))+'\nrcDifference')
test('distinguish absent tables, changed counts and equal-size drift',()=>{
 for(const [source,restored,equal,label] of [[0,null,false,'仅源库有表'],[null,0,false,'仅验证库有表'],[2,1,false,'行数不同'],[2,2,false,'行数相同，内容不同'],[0,0,true,'一致']])
  assert.equal(classify({source,restored,equal}),label)
})
