"""Optional, aggregate-only independent EE evidence. Never feeds install plans."""
import json
from pathlib import Path

def read(folder):
    path = Path(folder) / "ee-history-v1.json"
    try:
        if path.is_symlink() or path.stat().st_size > 4096:
            return None
        data = json.loads(path.read_text())
        counts, zones = data["counts"], data["zones"]
        if set(data) != {"counts","zones","at","extra","region"} or data["region"] != "cn-wulanchabu":
            return None
        if not all(type(data[k]) is int for k in ("at","extra")) or not 0 < data["at"] <= data["extra"] < 4102444800:
            return None
        if set(counts) != set("ECS VPC VSwitch SLB Disk SecurityGroup EIP NAT".split()):
            return None
        if not all(type(n) is int and 0 <= n < 10**9 for n in counts.values()):
            return None
        if not zones or not all(z in list("abcdefghijklmnopqrstuvwxyz") and isinstance(v,list)
                and len(v)==2 and all(type(n) is int for n in v) and 0<=v[1]<=v[0]<100000
                for z,v in zones.items()):
            return None
        return data
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
