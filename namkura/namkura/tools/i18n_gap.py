"""Which i18n keys do the new pages reference that the English dictionary lacks?"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = re.compile(r'data-i18n(?:-ph|-aria|-alt|-title)?="([^"]+)"')
LOOK = re.compile(r'\b(?:I18N\.)?(?:tOr|tf|t)\(\s*"([^"]+)"')
KEYLINE = re.compile(r'"((?:[^"\\]|\\.)+)"\s*:')

FILES = [
    "frontend/respond.html", "frontend/volunteer.html", "frontend/admin.html",
    "frontend/dashboard.html", "frontend/index.html",
    "frontend/js/respond.js", "frontend/js/volunteer.js", "frontend/js/admin.js",
    "frontend/js/dashboard.js", "frontend/js/assistant.js", "frontend/js/voice.js",
    "frontend/js/app.js", "frontend/js/auth.js",
]

keys, prefixes = set(), set()
for f in FILES:
    src = (ROOT / f).read_text(encoding="utf-8")
    for m in DATA.findall(src):
        if "${" not in m:
            keys.add(m)
    for k in LOOK.findall(src):
        (prefixes if k.endswith(".") and len(k) > 1 else keys).add(k)
    for m in re.findall(r'data-page-title="([^"]+)"', src):
        keys.add(m)

i18n = (ROOT / "frontend/js/i18n.js").read_text(encoding="utf-8")
en_part, ta_part = i18n.split('    ta: {')
en = set(KEYLINE.findall(en_part))
ta = set(KEYLINE.findall(ta_part))

print("literal keys referenced:", len(keys))
print("missing from en:", len(sorted(keys - en)))
for k in sorted(keys - en):
    print("  ", k)
print("families:", sorted(prefixes))
for p in sorted(prefixes):
    a = [k for k in en if k.startswith(p)]
    b = [k for k in ta if k.startswith(p)]
    print(f"   {p} en={len(a)} ta={len(b)}")
    if not a:
        print("     NEW family")
