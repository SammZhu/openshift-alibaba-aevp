const assert=require('node:assert/strict')
const {test}=require('node:test')
const app=require('node:fs').readFileSync('backend/app.js','utf8')
const link=require('node:vm').runInNewContext(app.slice(app.indexOf('function custodyLink('),app.indexOf('function cuDraw('))+'\ncustodyLink')
test('distinguish a missing legacy reference from a mismatched digest',()=>{
 const v={digest:'a'.repeat(64)}
 assert.match(link(v,{}),/未记录/)
 assert.match(link(v,{previousDigest:v.digest}),/一致/)
 assert.match(link(v,{previousDigest:'b'.repeat(64)}),/不符/)
})
