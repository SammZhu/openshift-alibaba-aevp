"""Offline Secret Store Adapter. Authorize versioned references only, never resolve secret values."""
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import re
from typing import Protocol

from repository import Conflict


class SecretStore(Protocol):
    def describe(self, slot: str) -> dict: ...
    def change(self, slot: str, version: int, revoke: bool) -> None: ...


class MountedMetadata:
    """Read a projected, admin-owned metadata document, never a Secret or a value endpoint."""
    def __init__(self, root, account, now):
        self.root, self.account, self.now = root, account, now

    def describe(self, slot):
        if self.account not in ("north", "south") or not re.fullmatch("(public-lab|apsara-lab)/(inspect|lab)", slot):
            raise ValueError("unsupported scope")
        target, purpose = slot.split("/")
        path = self.root / self.account / target / (purpose + ".json")
        unavailable = dict(slot=slot, version=0, state="Unavailable", expires=None, reference=None)
        try:
            if (path.resolve() != path or not path.is_file() or path.stat().st_size > 1024
                    or path.stat().st_mode & 0o022):
                return unavailable
            raw = path.read_bytes()
            if not raw.lstrip().startswith(b"{"):
                return unavailable
            pairs = json.loads(raw.decode("utf8"), object_pairs_hook=list)
            doc = dict(pairs)
            if (len(pairs) != len(doc) or set(doc) != {"account","target","purpose","version","expires","revoked"}
                    or (doc["account"], doc["target"], doc["purpose"]) != (self.account, target, purpose)
                    or type(doc["version"]) is not int or not 1 <= doc["version"] < 2**31
                    or type(doc["revoked"]) is not bool
                    or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", doc["expires"])):
                return unavailable
            expires = datetime.fromisoformat(doc["expires"])
            state = "Revoked" if doc["revoked"] else "Expired" if expires <= self.now else "Active"
            return dict(slot=slot, state=state, expires=expires.isoformat(), version=doc["version"],
                        reference=f"projected://{self.account}/{slot}/v{doc['version']}")
        except (ValueError, TypeError, OSError, RuntimeError):
            return unavailable


class ProjectStore:
    def __init__(self, db, account, now, targets):
        self.db, self.account, self.now = db, account, now
        root = os.environ.get("AEVP_REFERENCE_ROOT")
        self.provider = MountedMetadata(Path(root), account, now) if root is not None else None
        self.slots = {name + "/" + role for name in targets for role in ("lab", "inspect")}

    def describe(self, slot):
        if slot not in self.slots:
            raise ValueError()
        if self.provider:
            return self.provider.describe(slot)
        row = self.db.execute("""
            SELECT version, valid_until, revoked FROM credential_versions
            WHERE slot=%s ORDER BY version DESC LIMIT 1""", (slot,)).fetchone()
        version, until, revoked = row or (0, None, False)
        state = ("Missing" if not row else "Revoked" if revoked else
                 "Expired" if until <= self.now else "Active")
        return dict(slot=slot, version=version, state=state, expires=until.isoformat() if until else None,
                    reference=f"fixture://{self.account}/{slot}/v{version}" if version else None)

    def change(self, slot, version, revoke):
        if self.provider:
            raise Conflict()
        self.db.execute("LOCK TABLE credential_versions IN SHARE ROW EXCLUSIVE MODE")
        old = self.describe(slot)
        if version != old["version"] or (revoke and old["state"] != "Active"):
            raise Conflict()
        self.db.execute("INSERT INTO credential_versions VALUES (%s,%s,%s,%s)",
                        (slot, version + 1, self.now + timedelta(hours=8), revoke))
