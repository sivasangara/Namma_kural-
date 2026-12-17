#!/usr/bin/env python3
"""Value-level bilingual check (the companion to check_i18n.py).

check_i18n.py proves both dictionaries carry the SAME keys. That is not enough
for feature 7: a Tamil entry can still hold untranslated English, and an English
entry can accidentally hold Tamil (which is how `track.channel.email` shipped
for a few minutes). This script compares the VALUES.

What it flags:
  * an `en` value containing Tamil characters,
  * a `ta` value identical to its `en` twin, unless the string is on the
    allowlist below (brand names, acronyms, code-like templates),
  * a `ta` value with no Tamil at all that is longer than a word,
  * `{placeholder}` sets that differ between the two languages.

Run:  python tools/check_i18n_values.py [--all]
Exit code 1 when something is flagged, so it can sit next to check_i18n.py in CI.
"""
from __future__ import annotations

import io
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
JS = ROOT / "frontend" / "js" / "i18n.js"

LINE = re.compile(r'^\s*"((?:[^"\\]|\\.)*)":\s*"((?:[^"\\]|\\.)*)",?\s*$')
LANG = re.compile(r"^\s{4}(en|ta):\s*\{\s*$")
PLACEHOLDER = re.compile(r"\{\w+\}")

# Strings that are correct in either language: brand, acronyms, addresses and
# templates that only interpolate values.
ALLOW_SAME = {
    "Namma Kural",
    "SMS",
    "GPS",
    "Wi-Fi",
    "QR",
    "AI",
    "OK",
    "{channel}: {state}",
    "@",
    "—",
    "·",
    "*",
    "/month",
}

# Whole-word Latin fragments that stay Latin inside a Tamil sentence.
PROPER_NOUNS = re.compile(
    r"Namma Kural|Namma\s?AI|SMS|GPS|Wi-Fi|QR|HTTP|API|HTML|e-?mail|"
    r"OpenStreetMap|Nominatim|WebP|JPEG|PNG|GIF|YOLO|PDF|Aadhaar|OTP|"
    r"OpenCV|Leaflet|Chrome|Edge|Firefox|Safari|Solution|"
    r"Chennai|Tamil\s?Nadu|Sholinganallur|NS-2026|PM|CM|"
    r"rupees|INR|km|ml|kg|www|\.com|\.in|\.test|\.site|@?[a-z]+@example\S*",
    re.IGNORECASE,
)


def has_tamil(text: str) -> bool:
    return any(
        unicodedata.name(ch, "").startswith("TAMIL") for ch in text
    )


# An English entry may still quote a Tamil word when it names the language
# switch itself or the assistant's own name.
EN_TAMIL_OK = ["தமிழ்", "நம்ம"]


def tamil_leak_in_en(text: str) -> bool:
    residue = text
    for token in EN_TAMIL_OK:
        residue = residue.replace(token, " ")
    return has_tamil(residue)


def load() -> tuple[dict[str, str], dict[str, str], int]:
    src = io.open(JS, encoding="utf-8").read().split("\n")
    lang: str | None = None
    en: dict[str, str] = {}
    ta: dict[str, str] = {}
    skipped = 0
    for line in src:
        m = LANG.match(line)
        if m:
            lang = m.group(1)
            continue
        m = LINE.match(line)
        if not m or lang is None:
            # A quoted value that wraps to the next line is not checkable here.
            if lang and re.match(r'^\s*"[^"]+":\s*$', line):
                skipped += 1
            continue
        (en if lang == "en" else ta)[m.group(1)] = m.group(2)
    return en, ta, skipped


def main() -> int:
    show_all = "--all" in sys.argv
    en, ta, skipped = load()
    problems: list[str] = []
    for key in sorted(set(en) | set(ta)):
        if key not in en or key not in ta:
            continue  # key parity is check_i18n.py's job
        a, b = en[key], ta[key]
        ph_a = sorted(PLACEHOLDER.findall(a))
        ph_b = sorted(PLACEHOLDER.findall(b))
        if ph_a != ph_b:
            problems.append(f"placeholders {ph_a} != {ph_b}: {key}")
        if tamil_leak_in_en(a):
            problems.append(f"en value contains Tamil: {key} -> {a[:70]}")
        if a == b:
            if b in ALLOW_SAME or len(b) <= 3:
                continue
            if not re.findall(r"[A-Za-z]{4,}",
                              PROPER_NOUNS.sub(" ", PLACEHOLDER.sub(" ", b))):
                continue  # a product name or a pure template, same in both
            problems.append(f"ta not translated: {key} -> {b[:70]}")
            continue
        if has_tamil(b):
            # Strip the Latin fragments that legitimately stay in a Tamil
            # sentence, then look for any remaining English word. Interpolation
            # tokens are the JS variable names, so they are not text either.
            residue = PLACEHOLDER.sub(" ", b)
            residue = PROPER_NOUNS.sub(" ", residue)
            words = re.findall(r"[A-Za-z]{4,}", residue)
            if words and not show_all:
                problems.append(
                    f"ta holds untranslated words {sorted(set(words))[:6]}: {key}"
                )
        elif len(re.sub(r"[^A-Za-z]", "", b)) > 4:
            problems.append(f"ta value has no Tamil at all: {key} -> {b[:70]}")

    print(f"checked {len(en)} en / {len(ta)} ta values "
          f"({skipped} multi-line entries not checkable)")
    if not problems:
        print("PASS — no language leakage between the two dictionaries")
        return 0
    print(f"FAIL — {len(problems)} value problem(s):")
    for p in problems:
        print("  " + p)
    return 1


if __name__ == "__main__":
    sys.exit(main())
