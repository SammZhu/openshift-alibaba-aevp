"""Check the generated download without depending on gzip encoder versions."""
import base64
import gzip
from pathlib import Path
import re

backend = Path(__file__).resolve().parents[1] / "backend"
script = (backend / "app.js").read_text()
embedded = re.search(r"const DR_TOOL='([A-Za-z0-9+/=]+)'", script)
source = (backend / "dr-offline.html").read_bytes()
if not embedded or gzip.decompress(base64.b64decode(embedded[1], validate=True)) != source:
    raise SystemExit("Regenerate the recovery tool with tools/embed-dr.py")
for marker in ("__AEVP_BATCH__", "__AEVP_SPKI__"):
    if marker.encode() not in source or f".replaceAll('{marker}'," not in script:
        raise SystemExit("Missing recovery tool substitution: " + marker)
