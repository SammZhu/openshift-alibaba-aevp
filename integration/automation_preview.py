"""Replay only synthetic lab projections through the actual UI without a server."""
import json
from pathlib import Path


def render(out,data):
    script=(Path(__file__).resolve().parents[1]/'backend/automation.js').read_text()
    a=script.index(' const api=')
    b=script.index(' const p=model.planning',a)
    script=script[:a]+""" const api=async body=>{
      if(body)throw Error('离线回放不提交任务，请在运行记录中切换已有结果。')
      return replay
    }
"""+script[b:]
    data={k:data[k] for k in ['schema','books','branches','records','versions','mappings','stages']}
    data['previews']={}
    data['progress']={}
    data['executionEvents']={}
    for r in data['records']:
        r.pop('owner',None)
    payload=json.dumps(data).replace('<','\\u003c')
    html="""<!doctype html><html lang="zh-CN"><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>AEVP · 安装状态回放</title>
<style>body{margin:3% auto;width:94%;max-width:1130px;background:#f3f6fb;color:#142f4d;font:15px system-ui}
header{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap}button{background:white;color:#17447d;border:1px solid #cfdded;padding:10px;border-radius:8px;cursor:pointer}p{line-height:1.8}</style>
<header><h2>AEVP　安装状态</h2><button id=switchRole>切换为复核员</button></header>
<p>离线回放 · 隔离测试实录。选择右上角记录，点击阶段和 Playbook 查看参数，或切换 state.yml 快照。运行与续检按钮不提交任务。</p>
<div id="wrap"><div id="au"></div></div>
<script>const replay="""+payload+"""
const $=id=>document.getElementById(id),tab='installState'
const esc=v=>String(v).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const model={role:'engineer',planning:{wizard:{gate:{}},deployments:[],history:replay.records.slice(0,2).map(r=>({digest:r.plan,wizard:{clusters:[r.inputs]},deployment:{items:[{name:r.target,workers:r.baselineWorkers,route:{domain:r.domain}}]}}))}}
"""+script+"""
$('switchRole').onclick=()=>{model.role=model.role==='engineer'?'reviewer':'engineer';$('switchRole').textContent=model.role==='engineer'?'切换为复核员':'切换为工程师';$('wrap').innerHTML='<div id="au"></div>';automationMount()}
automationMount()
</script></html>"""
    (out/'replay.html').write_text(html)
