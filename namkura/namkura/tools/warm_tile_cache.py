"""Prefill the offline tile cache for the pilot area (run while online).

Downloads OpenStreetMap tiles for a small area around the pilot locality
(Sholinganallur by default) into the exact folder the backend tile proxy
reads (tile_cache/{z}/{x}/{y}.png), so the live map shows real streets with
no internet afterwards.

Usage (from the project root):
    python tools/warm_tile_cache.py
    python tools/warm_tile_cache.py --zoom 13 14 15 --radius-km 6
    python tools/warm_tile_cache.py --center 12.916,80.221 --delay 0.6

The script throttles requests (~1.6/second by default) to stay polite to the
OpenStreetMap tile servers, and skips tiles that are already cached.
"""
from __future__ import annotations

import argparse
import math
import sys
import time
import urllib.request
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
USER_AGENT = "Namma Kural-offline-pilot/1.0 (educational prototype; tile cache warmer)"

KM_PER_DEG_LAT = 111.0
KM_PER_DEG_LON_AT_EQUATOR = 111.320


def deg2tile(lat: float, lon: float, z: int) -> tuple[int, int]:
    """Slippy-map tile coordinates for a lat/lon at zoom z."""
    n = 1 << z
    x = int(math.floor((lon + 180.0) / 360.0 * n))
    lat_rad = math.radians(lat)
    y = int(math.floor((1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n))
    return x, y


def tile_ranges(center_lat: float, center_lon: float, radius_km: float, z: int):
    d_lat = radius_km / KM_PER_DEG_LAT
    d_lon = radius_km / (KM_PER_DEG_LON_AT_EQUATOR * math.cos(math.radians(center_lat)))
    west, east = center_lon - d_lon, center_lon + d_lon
    south, north = center_lat - d_lat, center_lat + d_lat
    x0, _ = deg2tile(south, west, z)
    x1, _ = deg2tile(north, east, z)
    _, y0 = deg2tile(north, west, z)
    _, y1 = deg2tile(south, east, z)
    n = 1 << z
    xs = range(max(0, x0), min(n - 1, x1) + 1)
    ys = range(max(0, y0), min(n - 1, y1) + 1)
    return xs, ys


def fetch_tile(url: str, dest: Path, delay: float) -> bool:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = resp.read()
    if resp.headers.get("content-type", "").startswith("image/") and data.startswith(b"\x89PNG"):
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + ".part")
        tmp.write_bytes(data)
        tmp.replace(dest)
        return True
    return False


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--zoom", "-z", nargs="+", type=int, default=[13, 14, 15, 16],
                   help="zoom levels to fetch (default: 13 14 15 16)")
    p.add_argument("--center", default="12.916,80.221",
                   help='center as "lat,lon" (default: 12.916,80.221, Sholinganallur)')
    p.add_argument("--radius-km", type=float, default=6.0,
                   help="half-size of the area to cache in km (default: 6)")
    p.add_argument("--delay", type=float, default=0.6,
                   help="seconds between requests (default: 0.6, keep >= 0.5)")
    p.add_argument("--cache-dir", default=str(PROJECT_ROOT / "tile_cache"),
                   help="tile cache folder (must match TILE_CACHE_DIR)")
    p.add_argument("--upstream", default="https://tile.openstreetmap.org",
                   help="upstream tile server")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    try:
        lat_s, lon_s = args.center.split(",")
        center_lat, center_lon = float(lat_s), float(lon_s)
    except ValueError:
        print("Invalid --center, expected 'lat,lon' e.g. 12.916,80.221")
        return 2

    cache_dir = Path(args.cache_dir)
    upstream = args.upstream.rstrip("/")

    total = done = skipped = failed = 0
    started = time.time()
    try:
        for z in sorted(set(args.zoom)):
            xs, ys = tile_ranges(center_lat, center_lon, args.radius_km, z)
            n_tiles = len(xs) * len(ys)
            print(f"zoom {z}: {n_tiles} tiles")
            for x in xs:
                for y in ys:
                    total += 1
                    dest = cache_dir / str(z) / str(x) / f"{y}.png"
                    if dest.is_file():
                        skipped += 1
                        continue
                    url = f"{upstream}/{z}/{x}/{y}.png"
                    try:
                        if fetch_tile(url, dest, args.delay):
                            done += 1
                        else:
                            failed += 1
                            print(f"  unexpected response for {z}/{x}/{y}")
                        if args.delay > 0:
                            time.sleep(args.delay)
                    except KeyboardInterrupt:
                        raise
                    except Exception as exc:  # noqa: BLE001 - keep going, report at the end
                        failed += 1
                        print(f"  failed {z}/{x}/{y}: {exc}")
                        if args.delay > 0:
                            time.sleep(args.delay)
    except KeyboardInterrupt:
        print("\nInterrupted - progress so far is kept in the cache.")

    mins = (time.time() - started) / 60.0
    print(
        f"\nDone in {mins:.1f} min: {done} downloaded, {skipped} already cached, "
        f"{failed} failed (of {total})."
    )
    print(f"Cache folder: {cache_dir}")
    if failed:
        print("Some tiles failed - re-run later to fill the gaps.")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
