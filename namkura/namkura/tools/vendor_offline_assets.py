"""Vendor the frontend JavaScript libraries so Namma Kural runs offline.

The pages used to load Leaflet and Chart.js from public CDNs, which meant the
map and analytics pages broke without internet. This script downloads the
pinned builds once (while online) into frontend/vendor/, after which every
page works with no network at all.

Run from the project root:
    python tools/vendor_offline_assets.py          # skips files already present
    python tools/vendor_offline_assets.py --force  # re-download everything
"""
from __future__ import annotations

import argparse
import sys
import urllib.request
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
VENDOR_DIR = PROJECT_ROOT / "frontend" / "vendor"

USER_AGENT = "Namma Kural-vendor-script/1.0 (offline asset setup)"

# (url, destination relative to frontend/vendor/)
ASSETS: list[tuple[str, str]] = [
    # Leaflet 1.9.4 - JS (dist/leaflet.js is already minified), CSS and the
    # default marker images referenced by the CSS.
    ("https://unpkg.com/leaflet@1.9.4/dist/leaflet.js", "leaflet/leaflet.js"),
    ("https://unpkg.com/leaflet@1.9.4/dist/leaflet.css", "leaflet/leaflet.css"),
    ("https://unpkg.com/leaflet@1.9.4/dist/images/marker-icon.png", "leaflet/images/marker-icon.png"),
    ("https://unpkg.com/leaflet@1.9.4/dist/images/marker-icon-2x.png", "leaflet/images/marker-icon-2x.png"),
    ("https://unpkg.com/leaflet@1.9.4/dist/images/marker-shadow.png", "leaflet/images/marker-shadow.png"),
    ("https://unpkg.com/leaflet@1.9.4/dist/images/layers.png", "leaflet/images/layers.png"),
    ("https://unpkg.com/leaflet@1.9.4/dist/images/layers-2x.png", "leaflet/images/layers-2x.png"),
    # Chart.js 4.4.1 UMD build — used by the analytics page.
    ("https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js", "chartjs/chart.umd.min.js"),
]

MIN_BYTES = 500  # anything smaller is treated as a failed download


def download(url: str, dest: Path) -> int:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = resp.read()
    if len(data) < MIN_BYTES:
        raise RuntimeError(f"downloaded only {len(data)} bytes")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    tmp.write_bytes(data)
    tmp.replace(dest)
    return len(data)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true", help="re-download even if present")
    args = parser.parse_args()

    failures = 0
    for url, rel in ASSETS:
        dest = VENDOR_DIR / rel
        if dest.is_file() and dest.stat().st_size >= MIN_BYTES and not args.force:
            print(f"skip   {rel} (already vendored)")
            continue
        try:
            size = download(url, dest)
            print(f"ok     {rel} ({size // 1024} KB)")
        except Exception as exc:  # noqa: BLE001 - report and continue
            failures += 1
            print(f"FAILED {rel}: {exc}")

    if failures:
        print(f"\n{failures} file(s) failed - check your internet connection and re-run.")
        return 1
    print("\nAll libraries vendored. The frontend now loads with no internet.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
