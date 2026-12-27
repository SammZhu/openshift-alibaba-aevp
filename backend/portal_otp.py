"""Local teaching identities only. One serialized owner per Portal lab."""
import base64
import json
import os
import re
import secrets
import time

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.hashes import SHA1
from cryptography.hazmat.primitives.twofactor.totp import TOTP

from qrcodegen import QrCode

ROLES = ("engineer", "reviewer")


def code(seed, step):
    return TOTP(seed, 6, SHA1(), 30).generate(step * 30)


def matrix(seed, role):
    encoded = base64.b32encode(seed).decode()
    uri = (f"otpauth://totp/AEVP:north-{role}?secret={encoded}"
           "&issuer=AEVP&algorithm=SHA1&digits=6&period=30")
    qr = QrCode.encode_text(uri, QrCode.Ecc.MEDIUM)
    return ["".join("1" if qr.get_module(x, y) else "0" for x in range(qr.get_size()))
            for y in range(qr.get_size())]


class TeachingOTP:
    def __init__(self, lab):
        folder = lab / ".login"
        folder.mkdir(mode=0o700, exist_ok=True)
        self.file = folder / "bindings.enc"
        key = folder / "local.key"
        if not key.exists() and not self.file.exists():
            with os.fdopen(os.open(key, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as f:
                f.write(Fernet.generate_key())
        self.cipher = Fernet(key.read_bytes())
        self.pending = {}

    def read(self):
        if not self.file.exists():
            return {}
        return json.loads(self.cipher.decrypt(self.file.read_bytes()))

    def save(self, state):
        tmp = self.file.with_suffix(".tmp")
        with tmp.open("wb") as f:
            f.write(self.cipher.encrypt(json.dumps(state).encode()))
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(self.file)

    def view(self, role, manage):
        row = self.read().get(role, {})
        return dict(bound=row.get("bound"), manage=manage, events=row.get("events", []),
                    locked=max(0, row.get("until", 0)-int(time.time())))

    def act(self, role, action, token="", value=""):
        if role not in ROLES:
            return 403, {}
        state = self.read()
        row = state.setdefault(role, {})
        now = int(time.time())

        def record(event, status=200, **result):
            row["events"] = [[now, event]] + row.get("events", [])[:19]
            self.save(state)
            return status, result

        if action == "token":
            return record("应急令牌登录")
        if action == "remove":
            self.pending.pop(role, None)
            for k in ("secret", "bound", "last"):
                row.pop(k, None)
            return record("解除绑定")
        if action == "cancel":
            if self.pending.get(role, (None,))[0] == token:
                self.pending.pop(role)
            return 200, {}
        until = row.get("until", 0)
        if now < until:
            return 429, dict(wait=until-now)
        if action == "start":
            seed = secrets.token_bytes(20)
            self.pending[role] = token, seed, time.monotonic()+300, now+300
            return record("生成绑定码", qr=matrix(seed, role))
        if action == "confirm":
            pending = self.pending.get(role)
            if not pending or pending[0] != token or time.monotonic() >= pending[2] or now >= pending[3]:
                return 410, {}
            seed = pending[1]
        elif action == "login":
            seed = bytes.fromhex(row["secret"]) if "secret" in row else None
        else:
            return 400, {}
        if not isinstance(value, str) or not re.fullmatch("[0-9]{6}", value):
            return 400, {}
        step = now // 30
        matches = [i for i in (step-1, step, step+1)
                   if secrets.compare_digest(code(seed or bytes(20), i), value.encode())]
        if not seed or not matches or (action == "login" and max(matches) <= row["last"]):
            row["fails"] = row.get("fails", 0)+1
            if row["fails"] >= 5:
                row.update(until=now+300, fails=0)
                return record("连续失败，暂停 5 分钟", 429, wait=300)
            return record("动态码验证失败", 401)
        row.update(fails=0, until=0, last=max(matches))
        if action == "confirm":
            self.pending.pop(role)
            row.update(secret=seed.hex(), bound=now)
            return record("绑定验证通过")
        return record("动态码验证通过")
