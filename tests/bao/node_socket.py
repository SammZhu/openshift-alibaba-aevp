import socket,json,secrets,time,sys,os
binding=sys.argv[1]
os.umask(0o077)
with socket.socket(socket.AF_UNIX) as s:
    s.bind('/run/aevp-job/sts.sock')
    s.listen(1)
    print('ready',flush=True)
    while True:
        c,_=s.accept()
        with c:
            req=json.loads(c.makefile('rb').readline(256))
            op=req['operation']
            assert req['binding']==binding and op in ('check','oss:PutObject')
            print(op,flush=True)
            ok=input()=='yes'
            result=dict(binding='',operation='')
            if op=='check':
                result=dict(binding=binding,active=ok)
            elif ok:
                result=dict(req,AccessKeyId='offline'+secrets.token_hex(10),AccessKeySecret=secrets.token_hex(24),
                            SecurityToken=secrets.token_hex(24),expires_epoch=time.time()+34)
            c.sendall(json.dumps(result).encode()+b'\n')
