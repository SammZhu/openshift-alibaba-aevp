"""Tenant DB, per-principal synthetic copies. No writes to inventory or plans."""
import base64
import hashlib
import html
import json
import time

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from multi_delivery import signed_archive
from repository import Conflict
import media_store

DOMAINS = ('public','apsara')
NAMES = ('release','cli','installer','capa','ccm','csi','catalog')
SCENES = ['签名清单缺失','清单内容被修改','签名清单过期','版本或架构不匹配',
          '公有云镜像文件缺失','专有云镜像摘要异常','暂存空间不足','误清理受保护镜像']
STEPS = ['注入故障','查看诊断','核对影响','模拟恢复','重新核验','验证结果']
FAULTS = ['缺少索引','签名无效','清单过期','架构不匹配','public 缺少 installer',
          'apsara 的 csi 摘要异常','暂存不足','已阻止删除受保护对象']


def encode(x):
    return json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()


def sha(b):
    return hashlib.sha256(b).hexdigest()


def source():
    return {d:{k:'sample/4.20.50/amd64/'+('apsara/' if d=='apsara' and k in ('capa','ccm','csi') else '')+k
               for k in NAMES} for d in DOMAINS}


def manifest(space):
    body=dict(format='media-training-v2',project=space.account,version='4.20.50',arch='amd64',
              expires=int(time.time())+3600,domains={d:{k:[sha(v.encode()),len(v.encode())]
              for k,v in rows.items()} for d,rows in source().items()})
    return dict(body=body,signature=space.signer.sign(encode(body)).hex())


def validate(space,m,now=None,arch='amd64'):
    if not m:
        return FAULTS[0]
    b=m['body']
    try:
        space.signer.public_key().verify(bytes.fromhex(m['signature']),encode(b))
    except (InvalidSignature,ValueError):
        return FAULTS[1]
    if b['expires'] <= (time.time() if now is None else now):
        return FAULTS[2]
    if (b['project'],b['arch'],b['version'])!=(space.account,arch,'4.20.50'):
        return FAULTS[3]
    return '已验签'


def compare(m,stock,free=1024):
    result={}
    for d,entries in m['body']['domains'].items():
        rows={}
        for k,(h,n) in entries.items():
            v=stock[d].get(k)
            rows[k]='缺失' if v is None else '匹配' if sha(v.encode())==h else '摘要异常'
        sizes=[entries[k][1] for k in rows if rows[k]!='匹配']
        result[d]=dict(rows=rows,missing=len(sizes),bytes=sum(sizes),scratch=max(sizes,default=0),
                       shortfall=max(0,sum(sizes)+max(sizes,default=0)-free))
    return result


def simulate(space,i,broken):
    m=manifest(space)
    stock=source()
    clock=time.time()
    arch='amd64'
    free=1024
    protected={'release','installer'}
    if broken:
        if i==0: m=None
        if i==1: m['body']['version']='4.20.49'
        if i==2: clock+=3601
        if i==3: arch='arm64'
        if i==4: del stock['public']['installer']
        if i==5: stock['apsara']['csi']+='!'
        if i==6:
            del stock['apsara']['installer']
            free=8
        if i==7 and 'release' in protected:
            return FAULTS[7]
    verdict=validate(space,m,clock,arch)
    if verdict!='已验签': return verdict
    rows=compare(m,stock,free)
    if rows['apsara']['shortfall']: return FAULTS[6]
    if rows['public']['rows']['installer']=='缺失': return FAULTS[4]
    if rows['apsara']['rows']['csi']=='摘要异常': return FAULTS[5]
    if any(r['missing'] for r in rows.values()): raise Conflict()
    return '正常'


def advance(space,state,mode,i):
    n=state[mode][i]
    if n>=6: raise Conflict()
    value=simulate(space,i,n<3)
    if value!=(FAULTS[i] if n<3 else '正常'): raise Conflict()
    state[mode][i]+=1
    state['events'].append(dict(mode=mode,scene=i,name=SCENES[i],step=STEPS[n],value=value,
                                at=int(time.time()),round=state['round'] if mode=='auto' else 1))


def process(db,space,principal,cmd=None):
    actor=sha(str(principal).encode())
    if cmd is not None:
        db.execute('SELECT pg_advisory_xact_lock(113706)')
        db.execute('CREATE TABLE IF NOT EXISTS media_lab_v2 (actor text primary key, state jsonb not null)')
    s=dict(rev=0,manual=[0]*8,auto=[0]*8,events=[],round=0,manifest=None,audit=None,stock=None)
    if db.execute("SELECT to_regclass('media_lab_v2')").fetchone()[0]:
        row=db.execute('SELECT state FROM media_lab_v2 WHERE actor=%s',(actor,)).fetchone()
        if row: s=row[0]
    if cmd is not None:
        op=cmd.get('op')
        if cmd.get('rev')!=s['rev']: raise Conflict()
        if op=='generate':
            s['manifest']=manifest(space)
            if s['stock'] is None:
                s['stock']=source()
                del s['stock']['apsara']['installer']
            s['audit']=None
        elif op in ('audit','repair','gap'):
            if validate(space,s['manifest'])!='已验签': raise Conflict()
            if op!='audit' and not s['audit']: raise Conflict()
            if op=='repair':
                for d,res in compare(s['manifest'],s['stock']).items():
                    if res['shortfall']: raise Conflict()
                    for k,status in res['rows'].items():
                        if status!='匹配': s['stock'][d][k]=source()[d][k]
            if op=='gap': s['stock']['apsara'].pop('installer',None)
            s['audit']=compare(s['manifest'],s['stock'])
            s['checked']=int(time.time())
        elif op=='auto':
            s['auto']=[0]*8
            s['round']+=1
            for i in range(8):
                for _ in STEPS: advance(space,s,'auto',i)
        elif op=='manual':
            i=cmd.get('scene')
            if type(i)!=int or not 0<=i<8 or cmd.get('step')!=s['manual'][i]: raise Conflict()
            if s['manual'][i]==3 and cmd.get('confirm') is not True: raise Conflict()
            advance(space,s,'manual',i)
        else: raise Conflict()
        s['rev']+=1
        db.execute('INSERT INTO media_lab_v2 VALUES (%s,%s::jsonb) ON CONFLICT (actor) DO UPDATE SET state=excluded.state',
                   (actor,encode(s).decode()))
    result={k:v for k,v in s.items() if k!='stock'}
    verdict=validate(space,s['manifest'])
    if verdict!='已验签': result['audit']=None
    return dict(**result,actor=actor[:12],status=verdict,scenes=SCENES,steps=STEPS,faults=FAULTS,
                fingerprint=sha(space.signer.public_key().public_bytes(Encoding.DER,PublicFormat.SubjectPublicKeyInfo)))


def archive(space,s,storage,kind):
    meta=dict(format='media-v2',project=space.account,revision=s['rev'],actor=s['actor'],type=kind,
              exported=int(time.time()),verdict='NOT_TESTED',status=s['status'],scope='离线教学')
    docs={'media.json':meta,'teaching.json':s['manifest'],'inventory.json':storage,'comparison.json':s['audit'],
          'records.json':{m:dict(progress=s[m],events=[e for e in s['events'] if e['mode']==m]) for m in ('manual','auto')}}
    files={k:encode(v) for k,v in docs.items()}
    page='<meta charset=utf-8><title>离线介质</title><h1>双域教学 · NOT_TESTED</h1>'
    for k,v in docs.items():
        page+='<h2>'+k+'</h2><pre>'+html.escape(json.dumps(v,ensure_ascii=False,indent=2))+'</pre>'
    files['summary.html']=page.encode()
    return signed_archive(files,space.signer,'独立教学副本，正式库存仅为导出时快照。')
