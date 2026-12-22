"""Publish the first outage measurement and distribution of like-for-like rebuilds."""
import json
from pathlib import Path
import statistics
import sys

lab = Path(sys.argv[1]).resolve()
count = int(sys.argv[2])
assert lab.parent==Path.cwd()/"artifacts" and lab.name.startswith("media-regression-") and 1<=count<=5
rows = [json.loads((lab/f"round-{i}.json").read_text()) for i in range(1,count+1)]
report = rows[0].copy()
assert all(row["rtoSeconds"] is None for row in rows[1:])
for field in ("transport","files","restoredFiles","rateMiB","parts","rpoSeconds","lostCanaries"):
    assert all(row[field]==report[field] for row in rows)
samples = [{k:row[k] for k in ("rebuildSeconds","transferSeconds","restoreSeconds","rehashSeconds",
            "switchSeconds","restartSeconds","resumedBytes")} for row in rows]
times = [row["rebuildSeconds"] for row in rows]
report.update(format="aevp-recovery/v3",rounds=samples,minimum=min(times),maximum=max(times),
              median=statistics.median(times))
tmp = lab/"final.json"
tmp.write_text(json.dumps(report))
tmp.replace(lab.parent/"media-recovery.json")
print(json.dumps(report))
