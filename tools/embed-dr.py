"""Refresh the offline verifier embedded in the static Portal asset."""
import base64
import gzip
from pathlib import Path
root = Path(__file__).resolve().parents[1] / 'backend'
app = root / 'app.js'
prefix, marker, tail = app.read_text().partition("const DR_TOOL='")
assert marker and tail.endswith("'\n") and "'" not in tail[:-2]
encoded = base64.b64encode(gzip.compress((root/'dr-offline.html').read_bytes(), mtime=0))
app.write_text(prefix + marker + encoded.decode() + "'\n")
