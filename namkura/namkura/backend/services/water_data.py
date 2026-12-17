"""Load and summarize the bundled Chennai reservoir dataset."""
from __future__ import annotations

import csv
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from statistics import fmean

from config import PROJECT_ROOT

DATA_DIR = PROJECT_ROOT / "backend" / "data" / "water"
LEVELS_FILE = DATA_DIR / "chennai_reservoir_levels.csv"
RAINFALL_FILE = DATA_DIR / "chennai_reservoir_rainfall.csv"
RESERVOIRS = ("POONDI", "CHOLAVARAM", "REDHILLS", "CHEMBARAMBAKKAM")
COMBINED_CAPACITY_MCFT = 11_057
SOURCE_URL = "https://www.kaggle.com/datasets/sudalairajkumar/chennai-water-management"


def _read_series(path: Path) -> list[dict]:
    rows = []
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            try:
                observation_date = datetime.strptime(row["Date"], "%d-%m-%Y").date()
                values = {name: float(row[name]) for name in RESERVOIRS}
            except (KeyError, TypeError, ValueError) as exc:
                raise RuntimeError(f"Invalid water dataset row in {path.name}") from exc
            rows.append({"date": observation_date, **values})
    if not rows:
        raise RuntimeError(f"Water dataset is empty: {path.name}")
    return rows


@lru_cache(maxsize=1)
def load() -> tuple[list[dict], list[dict]]:
    levels = _read_series(LEVELS_FILE)
    rainfall = _read_series(RAINFALL_FILE)
    if [row["date"] for row in levels] != [row["date"] for row in rainfall]:
        raise RuntimeError("Reservoir and rainfall datasets have mismatched dates")
    return levels, rainfall


def latest() -> dict:
    levels, rainfall = load()
    level = levels[-1]
    rain = rainfall[-1]
    reservoirs = {
        name: {
            "storage_mcft": level[name],
            "rainfall_mm": rain[name],
        }
        for name in RESERVOIRS
    }
    total_storage = sum(level[name] for name in RESERVOIRS)
    total_rainfall = sum(rain[name] for name in RESERVOIRS)
    return {
        "date": level["date"],
        "reservoirs": reservoirs,
        "storage_mcft": total_storage,
        "capacity_mcft": COMBINED_CAPACITY_MCFT,
        "storage_percent": round(total_storage / COMBINED_CAPACITY_MCFT * 100, 1),
        "rainfall_mm": total_rainfall,
    }


def alert_level(storage_percent: float) -> str:
    if storage_percent < 30:
        return "red"
    if storage_percent < 60:
        return "orange"
    return "green"


def storage_trend(days: int = 30) -> list[dict]:
    levels, _ = load()
    selected = levels[-days:]
    return [
        {
            "date": row["date"].isoformat(),
            "storage_mcft": round(sum(row[name] for name in RESERVOIRS), 1),
        }
        for row in selected
    ]


def projections() -> tuple[dict, dict]:
    levels, rainfall = load()
    recent = levels[-30:]
    totals = [sum(row[name] for name in RESERVOIRS) for row in recent]
    mean_x = fmean(range(len(totals)))
    mean_y = fmean(totals)
    denominator = sum((index - mean_x) ** 2 for index in range(len(totals)))
    slope = (
        sum((index - mean_x) * (value - mean_y) for index, value in enumerate(totals))
        / denominator
        if denominator
        else 0.0
    )
    latest_date = levels[-1]["date"]
    latest_rain = rainfall[-1]
    latest_rainfall = sum(latest_rain[name] for name in RESERVOIRS)
    current = totals[-1]

    forecasts = []
    for horizon in (7, 15):
        projected = min(
            float(COMBINED_CAPACITY_MCFT),
            max(0.0, current + slope * horizon),
        )
        projected_percent = round(projected / COMBINED_CAPACITY_MCFT * 100, 1)
        forecasts.append(
            {
                "horizon_days": horizon,
                "risk_level": alert_level(projected_percent),
                "locality": "Chennai",
                "expected_period": (
                    f"{(latest_date + timedelta(days=1)).isoformat()} to "
                    f"{(latest_date + timedelta(days=horizon)).isoformat()} "
                    "(historical dataset period)"
                ),
                "projected_storage_mcft": round(projected, 1),
                "projected_storage_percent": projected_percent,
                "contributing_factors": [
                    f"Combined storage at dataset end: {current:,.1f} mcft "
                    f"({current / COMBINED_CAPACITY_MCFT * 100:.1f}% of capacity)",
                    f"30-day linear storage trend: {slope:+,.1f} mcft/day",
                    f"Latest recorded rainfall across four reservoirs: {latest_rainfall:.1f} mm",
                ],
            }
        )
    return forecasts[0], forecasts[1]
