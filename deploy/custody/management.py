"""Per-run dual control over a fixed sequence. No API for tokens or arbitrary paths."""
import secrets
import threading
import time

STEPS=('恢复四席备份与首次解封','启用只读策略并核对审计','验证拒绝与紧急撤销','授权单次 EE 核验','重启并重新解封')


class Review:
    def __init__(self):
        self.lock=threading.Lock()
        self.index=0
        self.pending=None
        self.failed=False
        self.events=[]

    def handle(self, seat, data, execute):
        with self.lock:
            if seat not in ('1','2'):
                raise PermissionError
            if self.pending and self.pending[2] < time.monotonic():
                self.pending=None
            op=data['op']
            if op!='state':
                if self.failed or self.index>=len(STEPS) or data.get('step')!=self.index:
                    raise PermissionError
                if op=='request' and not self.pending:
                    self.pending=(seat,secrets.token_hex(16),time.monotonic()+120)
                elif op in ('confirm','cancel') and self.pending and data.get('id')==self.pending[1]:
                    if op=='confirm' and seat==self.pending[0]:
                        raise PermissionError
                    self.pending=None
                    if op=='confirm':
                        self.failed=True
                        execute(self.index)
                        self.failed=False
                        self.index+=1
                else:
                    raise PermissionError
                self.events.append((seat,op,int(time.time())))
            return dict(steps=STEPS,step=self.index,failed=self.failed,seat=seat,
                        id=self.pending[1] if self.pending else '',
                        canConfirm=bool(self.pending and seat!=self.pending[0]))
