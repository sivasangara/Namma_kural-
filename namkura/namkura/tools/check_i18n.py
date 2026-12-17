#!/usr/bin/env python3
"""Bilingual coverage checker for the Namma Kural frontend.

Proves, instead of asserting, that the Tamil/English system is complete:

  1. every key in the English dictionary also exists in the Tamil dictionary
     (and the other way round) — no key can exist in only one language;
  2. no key is declared twice in the same language (a silent duplicate means
     one of the two values is dead code);
  3. every key referenced by an HTML page or by a JS shell builder
     (data-i18n / data-i18n-ph / data-i18n-aria / data-i18n-alt /
     data-i18n-title) exists in BOTH dictionaries;
  4. every literal key passed to I18N.t()/I18N.tf()/I18N.tOr() in the JS
     controllers exists in BOTH dictionaries;
  5. placeholder variables ({name}, {count}, …) match between the two
     languages, so a translated string can never lose a value;
  6. keys that no page or script references any more (advisory only).

The dictionaries are read by evaluating i18n.js with Node and dumping plain
JSON, so a JS syntax error fails the check instead of being mis-parsed.

Run from the project root:  python tools/check_i18n.py
Exits non-zero on any hard problem (1–5).
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
I18N_FILE = FRONTEND / "js" / "i18n.js"

DATA_ATTR = re.compile(r'data-i18n(?:-ph|-aria|-alt|-title)?="([^"]+)"')
JS_LOOKUP = re.compile(r'\b(?:I18N\.)?(?:tOr|tf|t)\(\s*"([^"]+)"')
JS_DYNAMIC = re.compile(r'\b(?:I18N\.)?(?:tOr|tf|t)\(\s*"([a-z][a-zA-Z0-9_]*\.)"\s*\+')
INLINE_SCRIPT = re.compile(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", re.S | re.I)
PLACEHOLDER = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}")

HARNESS = r"""
const fs = require("fs"), vm = require("vm");
const path = process.argv[2];
const src = fs.readFileSync(path, "utf8");
// i18n.js is a browser IIFE, so it runs in a stub DOM just to read `dict`.
const sandbox = {
  window: {},
  localStorage: { getItem: () => null, setItem: () => {}, removeItem: () => {} },
  document: {
    documentElement: {}, querySelectorAll: () => [], addEventListener: () => {},
    getElementById: () => null, createElement: () => ({ classList: { toggle: () => {} } }),
    body: { appendChild: () => {} }, readyState: "complete",
  },
  CustomEvent: function () {},
  console: { log: () => {} },
};
vm.createContext(sandbox);
vm.runInContext(src + "\n;globalThis.__i18n = window.I18N;", sandbox, { filename: path });
const dict = sandbox.__i18n.dict;

const out = { langs: {}, duplicates: {} };
for (const [name, table] of Object.entries(dict)) out.langs[name] = table;

// An object literal silently keeps only the last duplicate; count occurrences
// in the source so a redeclared key is reported instead of hidden.
let current = null;
const blocks = {};
for (const line of src.split("\n")) {
  const start = line.match(/^    (\w+): \{/);
  if (start) { current = start[1]; blocks[current] = []; continue; }
  if (/^    \},?$/.test(line)) { current = null; continue; }
  if (!current) continue;
  for (const m of line.matchAll(/"((?:[^"\\]|\\.)+)"\s*:/g)) blocks[current].push(m[1]);
}
for (const [name, keys] of Object.entries(blocks)) {
  const counts = {};
  for (const k of keys) counts[k] = (counts[k] || 0) + 1;
  out.duplicates[name] = Object.entries(counts)
    .filter(([, n]) => n > 1)
    .map(([k, n]) => k + " (" + n + "x)");
}
process.stdout.write(JSON.stringify(out));
"""


def load_dictionaries() -> dict:
    if not I18N_FILE.exists():
        print(f"missing {I18N_FILE}")
        sys.exit(2)
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as fh:
        fh.write(HARNESS)
        harness = Path(fh.name)
    try:
        proc = subprocess.run(
            ["node", str(harness), str(I18N_FILE)],
            capture_output=True, text=True, encoding="utf-8",
        )
    finally:
        harness.unlink(missing_ok=True)
    if proc.returncode != 0:
        print(f"i18n.js could not be evaluated by Node:\n{proc.stderr.strip()}")
        sys.exit(2)
    return json.loads(proc.stdout)


def referenced_keys() -> tuple[set[str], set[str], dict[str, set[str]]]:
    """(keys used in HTML, literal keys used in JS, dynamic prefix families)."""
    html_keys: set[str] = set()
    js_keys: set[str] = set()
    prefixes: dict[str, set[str]] = {}

    for page in sorted(FRONTEND.glob("*.html")):
        source = page.read_text(encoding="utf-8")
        html_keys.update(DATA_ATTR.findall(source))
        # Inline <script> blocks are page logic too: their literal keys count.
        for body in INLINE_SCRIPT.findall(source):
            js_keys.update(k for k in JS_LOOKUP.findall(body) if not k.endswith("."))
            for prefix in {k for k in JS_LOOKUP.findall(body) if k.endswith(".") and len(k) > 1}:
                prefixes.setdefault(prefix, set()).add(page.name)

    for js in sorted((FRONTEND / "js").glob("*.js")):
        if js.name == "i18n.js":
            continue
        source = js.read_text(encoding="utf-8")
        # Shell builders (app.js, account.js) emit HTML strings, so the
        # data-i18n* attributes they write are references as well.
        # `data-i18n="${key}"` is computed at runtime — those are prefixes.
        for value in DATA_ATTR.findall(source):
            if "${" in value:
                continue
            html_keys.add(value)
        literals = {k for k in JS_LOOKUP.findall(source) if not k.endswith(".")}
        js_keys.update(literals)
        found = {k for k in JS_LOOKUP.findall(source) if k.endswith(".") and len(k) > 1}
        found.update(JS_DYNAMIC.findall(source))
        for prefix in found:
            prefixes.setdefault(prefix, set()).add(js.name)
    return html_keys, js_keys, prefixes


def dead_key_report(en, html_keys, js_keys, prefixes) -> None:
    dead = sorted(
        k
        for k in en
        if k not in html_keys
        and k not in js_keys
        and not any(k.startswith(p) for p in prefixes)
    )
    print(f"referenced keys: html={len(html_keys)} js_literal={len(js_keys)}")
    if dead:
        print(f"advisory — {len(dead)} defined key(s) no page references yet:")
        for key in dead[:25]:
            print(f"  {key}")
        if len(dead) > 25:
            print(f"  … {len(dead) - 25} more")


# --------------------------------------------------------------------------
# Hardcoded English scanner (advisory)
# --------------------------------------------------------------------------
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link",
        "meta", "param", "source", "track", "wbr"}
SKIP_TAGS = {"script", "style", "head", "title", "meta", "noscript", "template"}
TAMIL_CHARS = re.compile(r"[\u0B80-\u0BFF]")
ALPHA_WORDS = re.compile(r"[A-Za-z]{3,}")
# Words that stay the same in both languages: product names, acronyms, place
# names, URLs and file/path fragments. The acronym group needs word boundaries:
# without them "AI" hides inside "compl-a-i-nt" and whole paragraphs go unreported.
UNTRANSLATABLE = re.compile(
    r"^(https?://|/|\.)|Namma Kural|OpenStreetMap|Nominatim|Leaflet|Chart\.js|"
    r"\b(YOLO|OpenCV|GCC|GPS|AI|UTC|HTML|API|XML|JSON)\b|v[\d.]",
    re.I,
)
PROPER_NOUNS = {
    "chennai", "sholinganallur", "tamil", "nadu", "email", "name", "yes", "no",
    "ok", "id", "osm", "tan", "ist",
}
# UI chrome: a single Latin word here ("Search", "Actions", "Status") is a label
# the reader should see in their own language, so it is reported on its own.
STRUCTURAL_TAGS = {
    "label", "h1", "h2", "h3", "h4", "h5", "h6", "button", "th", "option",
    "summary", "caption", "legend", "a", "strong",
}
# "English" / "தமிழ்" in a language picker stay in their own language on
# purpose — that is how the speaker recognises the option.
STRUCTURAL_ALLOW = {
    "nammakural", "ai", "gps", "id", "leaflet", "osm", "api", "html", "url",
    "english",
}


class EnglishScanner(HTMLParser):
    """Collect visible text whose element (or ancestor) has no data-i18n* hook."""

    # Screen-reader text is part of the interface, so a hardcoded aria-label or
    # placeholder is as much of a leak as a hardcoded heading.
    ATTR_HOOKS = {
        "aria-label": "data-i18n-aria",
        "placeholder": "data-i18n-ph",
        "alt": "data-i18n-alt",
        "title": "data-i18n-title",
    }

    def __init__(self, path: str):
        super().__init__(convert_charrefs=True)
        self.path = path
        self.stack: list[tuple[str, bool]] = []
        self.hits: list[tuple[int, str]] = []

    def _covered(self) -> bool:
        return any(flag for _, flag in self.stack)

    def _check_attrs(self, tag, got):
        for attr, hook in self.ATTR_HOOKS.items():
            text = " ".join((got.get(attr) or "").split())
            if not text or hook in got:
                continue
            if TAMIL_CHARS.search(text) or UNTRANSLATABLE.search(text):
                continue
            words = [
                w for w in ALPHA_WORDS.findall(text)
                if w.lower() not in PROPER_NOUNS and w.lower() not in STRUCTURAL_ALLOW
            ]
            if words:
                self.hits.append((self.getpos()[0], f"{tag}[{attr}]: {text[:70]}"))

    def handle_starttag(self, tag, attrs):
        got = {str(k): (v or "") for k, v in attrs}
        self._check_attrs(tag, got)
        translatable = any(k.startswith("data-i18n") for k in got)
        if tag in SKIP_TAGS:
            self.stack.append((tag, True))
        elif tag not in VOID:
            self.stack.append((tag, translatable))

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        text = " ".join(data.split())
        if len(text) < 4 or self._covered():
            return
        if TAMIL_CHARS.search(text) or UNTRANSLATABLE.search(text):
            return
        words = [w for w in ALPHA_WORDS.findall(text) if w.lower() not in PROPER_NOUNS]
        inside = self.stack[-1][0] if self.stack else ""
        if inside in STRUCTURAL_TAGS:
            words = [w for w in words if w.lower() not in STRUCTURAL_ALLOW]
        if not words or (len(words) < 2 and inside not in STRUCTURAL_TAGS):
            return
        self.hits.append((self.getpos()[0], text[:90]))


def hardcoded_english() -> list[str]:
    found: list[str] = []
    for page in sorted(FRONTEND.glob("*.html")):
        scanner = EnglishScanner(page.name)
        scanner.feed(page.read_text(encoding="utf-8"))
        for line, text in scanner.hits:
            found.append(f"{page.name}:{line}: {text}")
    return found


def main() -> int:
    data = load_dictionaries()
    langs, dupes = data["langs"], data["duplicates"]
    if "en" not in langs or "ta" not in langs:
        print(f"i18n.js must define en and ta dictionaries, found {sorted(langs)}")
        return 2

    en, ta = langs["en"], langs["ta"]
    problems: list[str] = []
    print(f"dictionaries: " + ", ".join(f"{k}={len(v)}" for k, v in langs.items()))

    only_en = sorted(set(en) - set(ta))
    only_ta = sorted(set(ta) - set(en))
    if only_en:
        problems.append(
            f"{len(only_en)} key(s) with no Tamil translation:\n  " + "\n  ".join(only_en)
        )
    if only_ta:
        problems.append(
            f"{len(only_ta)} key(s) with no English translation:\n  " + "\n  ".join(only_ta)
        )

    for lang, names in sorted(dupes.items()):
        if names:
            problems.append(f"duplicate key(s) declared in {lang}: " + ", ".join(names))

    ph_mismatch = []
    for key in sorted(set(en) & set(ta)):
        a = set(PLACEHOLDER.findall(str(en[key])))
        b = set(PLACEHOLDER.findall(str(ta[key])))
        if a != b:
            ph_mismatch.append(f"  {key}: en={sorted(a) or '{}'} ta={sorted(b) or '{}'}")
    if ph_mismatch:
        problems.append("placeholder variables differ between languages:\n" + "\n".join(ph_mismatch))

    html_keys, js_keys, prefixes = referenced_keys()
    missing_html = sorted(k for k in html_keys if k not in en or k not in ta)
    missing_js = sorted(k for k in js_keys if k not in en or k not in ta)
    if missing_html:
        problems.append(
            "HTML data-i18n keys missing from a dictionary:\n  " + "\n  ".join(missing_html)
        )
    if missing_js:
        problems.append("JS I18N.t() keys missing from a dictionary:\n  " + "\n  ".join(missing_js))

    for prefix, files in sorted(prefixes.items()):
        in_en = [k for k in en if k.startswith(prefix)]
        in_ta = [k for k in ta if k.startswith(prefix)]
        if not in_en or len(in_en) != len(in_ta):
            problems.append(
                f'dynamic prefix "{prefix}" (used in {", ".join(sorted(files))}) '
                f"has en={len(in_en)} ta={len(in_ta)} keys"
            )
        else:
            print(f'dynamic prefix "{prefix}": en={len(in_en)} ta={len(in_ta)} ({", ".join(sorted(files))})')

    dead_key_report(en, html_keys, js_keys, prefixes)
    for hit in hardcoded_english():
        print("  advisory — possible untranslated text: " + hit)

    if problems:
        print(f"\nFAIL — {len(problems)} bilingual problem(s):")
        for p in problems:
            print(f"* {p}")
        return 1

    print("\nPASS — English and Tamil dictionaries are complete, unique and in use.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
