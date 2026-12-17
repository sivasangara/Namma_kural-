"""Synthetic 6-month hourly traffic data generator for Chennai District.

Models realistic Chennai traffic dynamics:
- Morning peak (08:00-11:00) and evening peak (17:00-20:00)
- Lower weekend commute traffic
- Weekday IT corridor surge on Rajiv Gandhi Salai (OMR) & Sardar Patel Road
- Weekend evening leisure surge on East Coast Road (ECR) & Kamarajar Salai (Beach Road)
- Festival effects (Deepavali, Pongal, Gandhi Jayanti, Christmas, New Year)
- Northeast Monsoon (October-December) storm slowdowns & temperature cycle
- Random localized incidents & AR(1) autocorrelated residual noise
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np
import pandas as pd

from data.chennai_config import CORRIDORS, CorridorSpec, speed_to_congestion_class

DEFAULT_OUTPUT_PATH = Path(__file__).resolve().parent / "generated" / "chennai_traffic_6m.csv"


@dataclass(frozen=True)
class RoadSegmentSpec:
    segment_id: str
    corridor_id: str
    road_name: str
    road_name_ta: str
    road_class: str
    free_flow_kmh: float
    it_corridor: bool
    coastal_weekend: bool
    monsoon_sensitive: bool
    shopping_festival: bool
    segment_index: int
    lat: float
    lon: float


def build_segment_catalog() -> List[RoadSegmentSpec]:
    """Expand the 14 canonical Chennai corridors into directional/zone segments."""
    segments: List[RoadSegmentSpec] = []
    for corridor in CORRIDORS:
        pts = corridor.ref_coords
        n_segs = max(2, len(pts) - 1) if pts else 3
        for idx in range(n_segs):
            if pts and idx + 1 < len(pts):
                lat = round((pts[idx][0] + pts[idx + 1][0]) / 2.0, 5)
                lon = round((pts[idx][1] + pts[idx + 1][1]) / 2.0, 5)
            elif pts:
                lat, lon = pts[0]
            else:
                lat, lon = 13.05, 80.23
            # Slight variation along corridor (central segments slightly slower)
            center_bias = 1.0 - 0.04 * abs(idx - (n_segs - 1) / 2.0)
            segments.append(
                RoadSegmentSpec(
                    segment_id=f"{corridor.id}_seg_{idx + 1}",
                    corridor_id=corridor.id,
                    road_name=corridor.name_en,
                    road_name_ta=corridor.name_ta,
                    road_class=corridor.road_class,
                    free_flow_kmh=round(corridor.free_flow_kmh * center_bias, 2),
                    it_corridor=corridor.it_corridor,
                    coastal_weekend=corridor.coastal_weekend,
                    monsoon_sensitive=corridor.monsoon_sensitive,
                    shopping_festival=corridor.shopping_festival,
                    segment_index=idx + 1,
                    lat=lat,
                    lon=lon,
                )
            )
    return segments


# Major Chennai holidays/festivals inside the 6-month Jul 2026 - Jan 2027 window
FESTIVAL_DATES = {
    "2026-08-15": "independence_day",
    "2026-09-14": "vinayagar_chaturthi",
    "2026-10-02": "gandhi_jayanti",
    "2026-10-20": "ayudha_pooja",
    "2026-11-07": "deepavali_eve",
    "2026-11-08": "deepavali",
    "2026-12-25": "christmas",
    "2027-01-01": "new_year",
    "2027-01-14": "bhogi_pongal",
    "2027-01-15": "thai_pongal",
    "2027-01-16": "mattupongal",
}

SHOPPING_EVE_DATES = {"2026-10-19", "2026-11-06", "2026-11-07", "2027-01-13"}


def _simulate_weather(timestamps: pd.DatetimeIndex, rng: np.random.Generator) -> Tuple[np.ndarray, np.ndarray]:
    """Generate realistic Chennai hourly rain intensity (mm/h) and temperature (C)."""
    n = len(timestamps)
    months = timestamps.month.to_numpy()
    hours = timestamps.hour.to_numpy()

    # Northeast monsoon (Oct-Dec) has much higher storm probability and intensity
    rain_prob = np.where(np.isin(months, [10, 11, 12]), 0.20, 0.04)
    # Afternoon/evening convection boost
    rain_prob = np.where((hours >= 14) & (hours <= 22), rain_prob * 1.25, rain_prob)

    rain = np.zeros(n, dtype=float)
    in_storm = 0
    storm_intensity = 0.0
    for i in range(n):
        if in_storm > 0:
            rain[i] = max(0.0, storm_intensity * rng.uniform(0.55, 1.15))
            in_storm -= 1
        elif rng.random() < rain_prob[i]:
            is_monsoon = months[i] in (10, 11, 12)
            in_storm = int(rng.integers(1, 5 if is_monsoon else 3))
            storm_intensity = float(rng.gamma(shape=2.2 if is_monsoon else 1.4, scale=4.5 if is_monsoon else 2.5))
            rain[i] = storm_intensity

    rain = np.round(np.clip(rain, 0.0, 35.0), 2)

    # Chennai coastal tropical temperature: 24-36 C, cooler in Dec/Jan and during rain
    seasonal_base = np.where(np.isin(months, [7, 8, 9]), 31.0, np.where(np.isin(months, [10, 11]), 28.5, 26.5))
    diurnal = 3.8 * np.sin((hours - 9) * np.pi / 12.0)
    rain_cooling = np.minimum(rain * 0.22, 3.8)
    temp = seasonal_base + diurnal - rain_cooling + rng.normal(0.0, 0.7, size=n)
    temp = np.round(np.clip(temp, 21.5, 38.5), 1)
    return rain, temp


def generate_synthetic_traffic(
    start_date: str = "2026-07-15",
    days: int = 190,
    seed: int = 42,
) -> pd.DataFrame:
    """Generate 6+ months of hourly speed and congestion data across Chennai corridors."""
    rng = np.random.default_rng(seed)
    timestamps = pd.date_range(start=start_date, periods=days * 24, freq="h")
    n_hours = len(timestamps)

    rain_city, temp_city = _simulate_weather(timestamps, rng)
    hours = timestamps.hour.to_numpy()
    dow = timestamps.day_of_week.to_numpy()
    months = timestamps.month.to_numpy()
    is_weekend = (dow >= 5).astype(int)
    date_strs = timestamps.strftime("%Y-%m-%d")
    is_festival = np.array([1 if d in FESTIVAL_DATES else 0 for d in date_strs], dtype=int)
    is_shopping_eve = np.array([1 if d in SHOPPING_EVE_DATES else 0 for d in date_strs], dtype=int)

    # Base morning (8-11) and evening (17-20) peak curves
    morning_peak = np.exp(-0.5 * ((hours - 9.3) / 1.35) ** 2)
    evening_peak = np.exp(-0.5 * ((hours - 18.4) / 1.45) ** 2)
    midday_hum = 0.22 * np.exp(-0.5 * ((hours - 13.5) / 2.5) ** 2)

    # Weekend relaxes standard commute peaks
    commute_factor = np.where(is_weekend == 1, 0.42, 1.0)
    # Festival day relaxes morning office rush, shifts activity to afternoon/evening
    commute_factor = np.where(is_festival == 1, commute_factor * 0.60, commute_factor)

    segments = build_segment_catalog()
    frames: List[pd.DataFrame] = []

    for seg in segments:
        # Base congestion multiplier (0 = free flow, higher = slower)
        congestion_load = (
            0.44 * morning_peak * commute_factor
            + 0.48 * evening_peak * commute_factor
            + midday_hum * np.where(is_weekend == 1, 0.85, 1.0)
        )

        # Chennai-specific corridor adjustments
        if seg.it_corridor:
            # Heavy weekday IT traffic on OMR & Sardar Patel Road
            weekday_mask = (is_weekend == 0) & (is_festival == 0)
            congestion_load += np.where(weekday_mask, 0.22 * morning_peak + 0.24 * evening_peak, -0.06)

        if seg.coastal_weekend:
            # ECR and Kamarajar Salai (Marina Beach) spike on weekend & festival evenings
            leisure_peak = np.exp(-0.5 * ((hours - 18.0) / 1.8) ** 2)
            weekend_or_fest = (is_weekend == 1) | (is_festival == 1)
            congestion_load += np.where(weekend_or_fest, 0.36 * leisure_peak, 0.0)

        if seg.shopping_festival:
            # T. Nagar / Anna Salai / Arcot Rd shopping surges before Deepavali / Pongal
            shop_peak = np.exp(-0.5 * ((hours - 17.5) / 2.5) ** 2)
            congestion_load += np.where(is_shopping_eve == 1, 0.32 * shop_peak, 0.0)
            congestion_load += np.where(is_festival == 1, 0.14 * shop_peak, 0.0)

        # Northeast monsoon rain slowdown (Oct-Dec + local rain)
        seg_rain = np.round(np.clip(rain_city * rng.uniform(0.85, 1.15, size=n_hours), 0.0, 35.0), 2)
        monsoon_mult = 1.35 if seg.monsoon_sensitive else 1.0
        rain_penalty = monsoon_mult * (0.022 * seg_rain + 0.04 * np.sqrt(seg_rain))
        monsoon_ambient = np.where(np.isin(months, [10, 11, 12]), 0.04, 0.0)

        # Random localized incidents (~0.7% chance per hour, lasting 1-2h)
        incident = np.zeros(n_hours, dtype=float)
        i = 0
        while i < n_hours:
            if rng.random() < 0.007:
                dur = int(rng.integers(1, 3))
                drop = float(rng.uniform(0.22, 0.38))
                incident[i : min(i + dur, n_hours)] = drop
                i += dur + 2
            else:
                i += 1

        # Combine into target speed with AR(1) autocorrelated noise
        total_slowdown = np.clip(congestion_load + rain_penalty + monsoon_ambient + incident, 0.0, 0.84)
        base_speed = seg.free_flow_kmh * (1.0 - total_slowdown)

        noise = np.zeros(n_hours, dtype=float)
        eps = rng.normal(0.0, 1.7, size=n_hours)
        for t in range(1, n_hours):
            noise[t] = 0.55 * noise[t - 1] + eps[t]

        speed = np.round(np.clip(base_speed + noise, 6.0, seg.free_flow_kmh * 1.06), 2)
        congestion_cls = [speed_to_congestion_class(float(s)) for s in speed]

        frames.append(
            pd.DataFrame(
                {
                    "timestamp": timestamps,
                    "segment_id": seg.segment_id,
                    "corridor_id": seg.corridor_id,
                    "road_name": seg.road_name,
                    "road_class": seg.road_class,
                    "free_flow_kmh": seg.free_flow_kmh,
                    "speed_kmh": speed,
                    "congestion_class": congestion_cls,
                    "rain_intensity": seg_rain,
                    "temperature": temp_city,
                    "is_holiday_festival": is_festival,
                    "lat": seg.lat,
                    "lon": seg.lon,
                }
            )
        )

    df = pd.concat(frames, ignore_index=True)
    df = df.sort_values(["segment_id", "timestamp"]).reset_index(drop=True)
    return df


def generate_and_save(
    output_path: Path | str = DEFAULT_OUTPUT_PATH,
    start_date: str = "2026-07-15",
    days: int = 190,
    seed: int = 42,
) -> Path:
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    df = generate_synthetic_traffic(start_date=start_date, days=days, seed=seed)
    df.to_csv(out, index=False)
    print(f"Generated {len(df):,} rows across {df['segment_id'].nunique()} segments -> {out}")
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate 6-month synthetic Chennai traffic dataset.")
    parser.add_argument("--output", type=str, default=str(DEFAULT_OUTPUT_PATH))
    parser.add_argument("--start-date", type=str, default="2026-07-15")
    parser.add_argument("--days", type=int, default=190)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    generate_and_save(output_path=args.output, start_date=args.start_date, days=args.days, seed=args.seed)
