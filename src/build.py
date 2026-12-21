"""Build one self-contained page. Inputs are checked-in synthetic or public data."""
import json
import hashlib
from pathlib import Path

src = Path(__file__).resolve().parent
root = src.parent


def inline(name, path):
    value = json.loads(path.read_text(encoding="utf8"))
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return "const " + name + "=" + text.replace("<", r"\u003c") + ";"


scripts = [
    'const policyDigest="' + hashlib.sha256((src / "installation.json").read_bytes()).hexdigest() + '";',
    inline("releaseOptions", src / "plan-options.json"),
    inline("catalog", src / "catalog.json"),
    inline("installation", src / "installation.json"),
    inline("architecture", src / "architecture.json"),
    inline("storefront", root / "gitops/storefront.json"),
    inline("acmFixture", root / "fixtures/acm.json"),
    *((src / (name + ".js")).read_text(encoding="utf8")
      for name in ("acm", "gitops", "schema", "installer", "assessment", "delivery", "portal")),
]
js = "\n".join(scripts)
if "</script" in js.lower():
    raise ValueError("Unsafe inline script content")
html = (src / "shell.html").read_text(encoding="utf8")
html = html.replace("/*THEME*/", (src / "theme.css").read_text(encoding="utf8"))
(root / "index.html").write_text(html.replace("/*APP*/", js), encoding="utf8")
