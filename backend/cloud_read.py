"""Read-only provider boundary. Offline tenants have no cloud endpoint or write operation."""
from datetime import timezone
from decimal import Decimal
import json
from pathlib import Path
import re
from repository import Conflict

REGIONS = ("public/cn-wulanchabu", "public/cn-hangzhou", "apsara/apsara-lab")
DATA = Path(__file__).resolve().parents[1] / "fixtures/cloud-read.json"


class Catalog:
    def __init__(self, account):
        self.account = account
        self.data = json.loads(DATA.read_bytes())

    def read(self, region, now):
        return dict(account=self.account, region=region, currency="CNY", period="Hour",
                    captured=now, **self.data[region])


def normalize(region, row):
    if row["currency"] != "CNY" or row["period"] != "Hour":
        raise Conflict()
    if region.startswith("public/"):
        if any(type(n) is not int or n < 0 for n in row["quota"] + row["used"]):
            raise Conflict()
        left = [total-used for total, used in zip(row["quota"], row["used"], strict=True)]
        prices = row["hourCNY"]
        if not all(isinstance(x, str) and re.fullmatch(r"[0-9]{1,5}\.[0-9]{2}", x) for x in prices):
            raise Conflict()
        rates = [int(Decimal(x)*100) for x in prices]
    else:
        left, rates = row["remaining"], row["hourFen"]
    if len(rates) != 6 or any(type(n) is not int or n <= 0 for n in rates):
        raise Conflict()
    if len(left) != 6 or any(type(n) is not int or n < 0 for n in left):
        raise Conflict()
    return dict(available=left, workersByZone=row["zoneFree"], reserved=row["vpcs"], fenPerHour=rates)


def collect(client, account, now):
    pools, oldest = {}, now
    for region in REGIONS:
        row = client.read(region, now)
        if row["account"] != account or row["region"] != region or row["captured"] > now:
            raise Conflict()
        oldest = min(oldest, row["captured"])
        pools[region] = normalize(region, row)
    return dict(format="aevp-inventory/v1", account=account, pools=pools,
                capturedAt=oldest.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"))
