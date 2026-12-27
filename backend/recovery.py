"""Tenant-scoped, read-only comparison. Retention never drops a database."""
import hashlib
import html
import json
import re
import time

from psycopg import sql
from ledger import connect, fingerprint
from repository import Conflict
from multi_delivery import signed_archive

SCOPE = ["包含本租户 PostgreSQL 元数据", "Git 仓库、文件密钥、镜像、业务卷和集群需单独保护"]


def snapshot(name):
    with connect(name) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        db.execute("SET LOCAL statement_timeout='15s'")
        oid, size, others = db.execute("""
            SELECT oid,pg_database_size(oid),
              (SELECT count(*) FROM pg_stat_activity WHERE datname=current_database()
               AND pid<>pg_backend_pid()) FROM pg_database WHERE datname=current_database()
        """).fetchone()
        tables = {}
        for schema, table in db.execute("""SELECT schemaname,tablename FROM pg_tables
                WHERE schemaname NOT IN ('pg_catalog','information_schema')""").fetchall():
            query = sql.SQL("SELECT to_jsonb(t)::text FROM {} t ORDER BY to_jsonb(t)::text COLLATE \"C\"")
            digest = hashlib.sha256()
            count = 0
            with db.cursor(name='recovery_rows') as cur:
                cur.execute(query.format(sql.Identifier(schema, table)))
                for (value,) in cur:
                    digest.update(value.encode()+b'\n')
                    count += 1
            tables[schema+'.'+table] = (count,digest.hexdigest())
        return dict(oid=oid, size=size, connections=others, fp=fingerprint(db), tables=tables)


def target(space, record):
    if record.get("restoreDb"):
        return record["restoreDb"], False
    path = space.folder / (record["id"] + ".candidate")
    if path.is_file():
        return path.read_text().strip(), True
    raise Conflict()


def compare(space, key):
    if not re.fullmatch('[a-f0-9]{24}', key):
        raise Conflict()
    path = space.folder / key
    rec = json.loads(path.with_suffix('.record').read_text())
    if rec['id'] != key or rec['state'] != 'Verified':
        raise Conflict()
    name, legacy = target(space, rec)
    if not re.fullmatch('aevp_[0-9a-f]{16}', name):
        raise Conflict()
    manifest = json.loads(path.with_suffix('.dump.json').read_text())
    digest = hashlib.sha256()
    with path.with_suffix('.dump').open('rb') as f:
        for block in iter(lambda: f.read(1048576), b''):
            digest.update(block)
    if not (manifest['format']=='aevp-pg/v1' and manifest['database']==space.database
            and manifest['sha256']==rec['sha256']==digest.hexdigest()
            and rec['bytes']==path.with_suffix('.dump').stat().st_size):
        raise Conflict()
    dest = snapshot(name)
    if legacy and dest['fp'] != manifest['fingerprint']:
        raise Conflict()
    src = snapshot(space.database)
    a,b = src.pop('tables'),dest.pop('tables')
    rows = [dict(name=t, source=a.get(t,[None])[0], restored=b.get(t,[None])[0],
                 equal=a.get(t)==b.get(t)) for t in sorted(a.keys()|b.keys())]
    rows.sort(key=lambda x:(x['equal'],-(x['source'] or 0)))
    timeline = [['创建租户备份',rec['created']],['工程师申请',rec.get('requested')],
                ['复核员批准',rec.get('approved')],['文件校验',None],['独立库恢复',None],
                ['恢复指纹验证完成',rec.get('verified')]]
    restored = dest['fp']==manifest['fingerprint']
    consistent = restored and all(t['equal'] for t in rows) and src['fp']==dest['fp']
    return dict(backup=dict(format='recovery-v1',project=space.account,id=key,
                created=rec['created'],sha256=digest.hexdigest(),bytes=rec['bytes'],
                checked=int(time.time()),source=space.database,sourceFP=src['fp'],
                reference=manifest['fingerprint'],restoredFP=dest['fp'],restored=restored,
                verdict='三方一致' if consistent else '存在差异，需复核'),
                tables=rows,scope=SCOPE,timeline=timeline,
                lifecycle=dict(database=name,legacy=legacy,size=dest['size'],connections=dest['connections'],
                               days=rec.get('days',0),until=rec.get('until'),review=rec.get('review','保留')))


def retention(space, record, data, actor, action):
    if record['state']!='Verified':
        raise Conflict()
    if action=='retain-db':
        days=data['days']
        if type(days)!=int or days not in (0,1,7,30):
            raise Conflict()
        record.update(days=days,until=int(time.time())+days*86400 if days else None,review='保留')
    elif action=='reject-retirement':
        if record.get('review')!='待复核':
            raise Conflict()
        record.update(review='保留',days=0,until=None)
    else:
        life=compare(space,record['id'])['lifecycle']
        if life['legacy'] or life['connections'] or not life['until'] or life['until']>time.time():
            raise Conflict()
        if action=='request-retirement' and life['review']=='保留':
            record.update(review='待复核',requester=actor)
        elif action=='approve-retirement' and life['review']=='待复核' and record['requester']!=actor:
            record.update(review='批准待运维处理')
        else:
            raise Conflict()
    record.setdefault('policyHistory',[]).append(dict(action=action,at=int(time.time()),days=record['days']))


def report(space, key):
    data=compare(space,key)
    b=data['backup']
    page="""<!doctype html><meta charset=utf-8><meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline'">
    <title>恢复验证报告</title><style>body{margin:4%% auto;max-width:920px;font:16px/1.7 sans-serif;color:#143657}td,th{padding:7px;border-bottom:1px solid #ddd;text-align:left}table{width:100%%}pre{white-space:pre-wrap;overflow-wrap:anywhere}</style>
    <h1>租户恢复验证 · %s</h1><p>%s · %s · 同实例独立库核对，未做异机接管。当前源库可能已变化。</p>
    <table><tr><th>表名</th><th>原库</th><th>验证库</th><th>行内容</th></tr>""" % (b['verdict'],space.account,key)
    for row in data['tables']:
        page+='<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (
            html.escape(row['name']),row['source'],row['restored'],'一致' if row['equal'] else '差异')
    page+='</table><h2>核验依据 · 时间为 Unix 秒，空值表示未记录</h2><pre>'+html.escape(
        json.dumps({k:v for k,v in data.items() if k!='tables'},ensure_ascii=False,indent=2))+'</pre>'
    files={k+'.json':json.dumps(v,ensure_ascii=False,indent=2).encode() for k,v in data.items()}
    return signed_archive({'summary.html':page.encode(),**files},space.signer,
                          '恢复报告签署六份文件，验签后打开 summary.html。仅含核验结果，不含转储。')


def platform_dr(space, role, request=None, export=False):
    import time, secrets, pathlib
    status=pathlib.Path('/tmp/dr-status')
    if space.account!='north' or role!='engineer' or not status.is_file():
        raise PermissionError()
    s=json.loads(status.read_text())
    queue=status.with_name('dr-request')
    s['online']=abs(time.time()-s['heartbeat'])<25
    s['pending']=queue.exists()
    if request is not None:
        op=request.get('op')
        batch=s['batch']
        if not s['online'] or s['pending'] or s['status']=='运行中' or request.get('batch')!=batch:
            raise PermissionError()
        if s.get('portable',{}).get('phase','').endswith('中'):
            raise PermissionError()
        cat=s.get('catalog',{})
        target=request.get('target',batch)
        row=next((x for x in cat.get('rows',[]) if x['batch']==target),None)
        if not row or s['status']!='已验证':
            raise PermissionError()
        params=dict(op=op,batch=target,parent=batch,at=time.time())
        if op=='backup' and target==batch and s.get('portable',{}).get('fp') and cat['free']>=15:
            params['batch']='dr-'+secrets.token_hex(12)
        elif op=='policy':
            for k,maxval in [('days',3650),('keep',99)]:
                n=request.get(k)
                if type(n)!=int or not 1<=n<=maxval:
                    raise ValueError()
                params[k]=n
        elif op in ('lock','unlock') and not row['pinned']:
            pass
        elif op in ('stop','start') and not row['locked'] and not row['pinned']:
            pass
        elif op=='scan' and target==batch:
            pass
        elif op=='pack' and target==batch and not row['locked'] and not s.get('portable',{}).get('fp'):
            pass
        else:
            raise PermissionError()
        tmp=queue.with_suffix('.new')
        tmp.write_text(json.dumps(params))
        tmp.replace(queue)
        return dict(pending=True)
    if not export:
        s['serverTime']=time.time()
        try:
            obs=json.loads(status.with_name('dr-observed.json').read_text())
            if obs['batch']==s['batch'] and obs['digest']==s.get('digest'):
                s['observed']=obs
            records=json.loads((space.folder/'custody-v1.json').read_text())
            s['custodyApproved']=any(not r['demo'] and r['state']=='approved'
                and r['source']['batch']==s['batch'] and r['source']['trusted']==s.get('portable',{}).get('fp')
                for r in records)
        except (OSError,ValueError,KeyError,TypeError):
            pass
        return s
    if s['status']!='已验证' or s['pending'] or not s['online']:
        raise PermissionError()
    data=dict(batch=dict(format='platform-dr-v1',batch=s['batch'],verdict='同机隔离恢复已验证',digest=s['digest']),
              stages=s['events'],inventory=dict(bytes=s['size'],scope='Portal 后端、Pod 清单、数据库、Portal 数据、工具和发行卷，不含宿主系统、容器镜像本体及外部业务卷'),
              replica=dict(retained=s['copy'],basis='最近一次任务结果'),readiness=dict(remote='未验证',checks='清单校验、卷比对、三库关键计数、双租户访问与 Git 检查'))
    files={k+'.json':json.dumps(v,ensure_ascii=False,indent=2).encode() for k,v in data.items()}
    files['summary.html']=('<meta charset=utf-8><h1>Portal 灾备演练 · 同机隔离恢复已验证</h1><pre>'+html.escape(json.dumps(data,ensure_ascii=False,indent=2))+'</pre>').encode()
    return signed_archive(files,space.signer,'灾备报告签署六份文件，不含备份本体。')


def custody(space, role, actor, data=None, report=None):
    """Node-local custody register. Evidence references never contain the secret."""
    import os, secrets
    from pathlib import Path
    from datetime import datetime, timezone
    from cryptography.hazmat.primitives import serialization as ser
    if space.account != 'north' or role not in ('engineer','reviewer'):
        raise PermissionError()
    path=space.folder/'custody-v1.json'
    records=json.loads(path.read_text()) if path.exists() else []
    def canonical(v):
        return json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()
    def require(cond):
        if not cond:
            raise ValueError()
    def event(r,action):
        r['events'].append(dict(at=datetime.now(timezone.utc).isoformat(),role=role,actor=actor,action=action))
    def find(key):
        return next(r for r in records if r['id']==key)
    if report:
        r=next((v for v in records if v['id']==report),None)
        require(r and r['state']=='approved')
        raw=canonical(dict(format='custody-v1',project=space.account,record=r,
            scope='演练审批，仅证明离线流程' if r['demo'] else '保管声明复核，未实测异地接管'))
        pub=space.signer.public_key().public_bytes(ser.Encoding.Raw,ser.PublicFormat.Raw)
        return dict(payload=raw.decode(),publicKey=pub.hex(),signature=space.signer.sign(raw).hex())
    if data is None:
        return records
    if (space.folder/'.maintenance').exists():
        raise Conflict()
    op=data['op']
    if op not in ('import','submit','approve','return') or (role=='engineer')!=(op in ('import','submit')):
        raise PermissionError()
    if op=='import':
        import planning
        raw=data['raw']
        require(isinstance(raw,str) and len(raw.encode())<=4096)
        d=json.loads(raw,object_pairs_hook=planning.unique)
        flags=['separate','reviewed','retrieved','actualPackageVerified','actualDecryption']
        require(set(d)==set(flags+['batch','trusted','assessment','method','checkedAt']))
        require(all(type(d[k]) is bool for k in flags))
        require(d['assessment']=='人工自查，未经签名，非异地证明' and d['method'] in ('','独立密码保险库','异地离线介质','受控应急保管'))
        require(re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z',d['checkedAt']))
        datetime.fromisoformat(d['checkedAt'][:-1])
        require(not d['actualDecryption'] or d['actualPackageVerified'])
        node=json.loads(Path('/tmp/dr-status').read_text())
        require(abs(time.time()-node['heartbeat'])<30 and d['batch']==node['batch'] and d['trusted']==node['portable']['fp'])
        require(type(data['demo']) is bool)
        digest=hashlib.sha256(raw.encode()).hexdigest()
        old=next((x for x in records if x['sha']==digest and x['demo']==data['demo'] and x['state']!='approved'),None)
        if old:
            return records
        r=dict(id=secrets.token_hex(8),sha=digest,source=d,demo=data['demo'],state='draft',events=[],versions=[])
        event(r,'导入未签名自查')
        records.insert(0,r)
    else:
        r=next((x for x in records if x['id']==data['id']),None)
        if not r or data['version']!=len(r['events']):
            raise Conflict()
        note=data.get('note','')
        require(isinstance(note,str) and len(note)<=200 and all(c.isprintable() for c in note))
        note=note.strip()
        if op=='return' or (op=='submit' and r['state']=='returned'):
            require(sum(c.isalnum() for c in note)>=3)
        if op=='submit':
            require(r['state'] in ('draft','returned'))
            d=r['source']
            require(d['method'] and d['retrieved'] and d['actualPackageVerified'] and d['actualDecryption'])
            a,b=data['sites']
            require(a!=b and all(x in ('A','B','C') for x in (a,b)))
            require(re.fullmatch('[A-Za-z0-9_-]{3,40}',data['ref']))
            require(re.fullmatch('[0-9a-f]{64}',data['evidence']))
            require(data['confirmed'] is True)
            require(all(data['evidence']!=x['plan']['evidence'] for x in r['versions']))
            if r['demo']:
                require(data['ref'] in ('DR-07','DR-08','DR-09') and
                        data['evidence']==hashlib.sha256((data['ref']+' simulated evidence').encode()).hexdigest())
            v=dict(sites=[a,b],ref=data['ref'],evidence=data['evidence'],author=actor,
                   source=r['sha'],demo=r['demo'],id=r['id'],revision=len(r['versions'])+1)
            if r['versions']:
                v.update(previousDigest=r['versions'][-1]['digest'],returnReason=r['events'][-1].get('note','历史退回'),explanation=note)
            r['versions'].append(dict(plan=v,digest=hashlib.sha256(canonical(v)).hexdigest()))
            r['state']='pending'
            event(r,'冻结并送审')
        else:
            require(r['state']=='pending')
            v=r['versions'][-1]
            if actor==v['plan']['author'] or data['digest']!=v['digest']:
                raise PermissionError()
            require(data['confirmed'] is True)
            if op=='approve':
                require(data.get('evidence')==v['plan']['evidence'])
            r['state']='approved' if op=='approve' else 'returned'
            event(r,'批准' if op=='approve' else '退回补证')
        latest=r['versions'][-1]
        r['events'][-1].update(revision=len(r['versions']),digest=latest['digest'],note=note)
    tmp=path.with_suffix('.tmp')
    with tmp.open('wb') as f:
        f.write(canonical(records))
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(path)
    return records
