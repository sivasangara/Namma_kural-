"""Feature engineering pipeline for hourly traffic speed and congestion prediction."""

from __future__ import annotations

from typing import Dict, List, Tuple

import numpy as np
import pandas as pd

CONGESTION_CLASSES: Tuple[str, ...] = ("heavy", "moderate", "light")
CONGESTION_TO_IDX: Dict[str, int] = {cls: idx for idx, cls in enumerate(CONGESTION_CLASSES)}
IDX_TO_CONGESTION: Dict[int, str] = {idx: cls for idx, cls in enumerate(CONGESTION_CLASSES)}

FEATURE_COLUMNS: List[str] = [
    "hour",
    "day_of_week",
    "month",
    "is_holiday_festival",
    "rain_intensity",
    "temperature",
    "road_segment_id",
    "road_class",
    "lag_speed_1h",
    "lag_speed_2h",
    "lag_speed_3h",
    "lag_speed_24h",
    "rolling_mean_3h",
    "rolling_mean_6h",
    "rolling_mean_24h",
]

CATEGORICAL_FEATURES: List[str] = ["road_segment_id", "road_class"]


def build_feature_matrix(
    df: pd.DataFrame,
    segment_vocab: Dict[str, int] | None = None,
    road_class_vocab: Dict[str, int] | None = None,
) -> Tuple[pd.DataFrame, Dict[str, int], Dict[str, int]]:
    """Compute time, lag, rolling, and encoded road features without data leakage.

    All lag and rolling features use strictly past speeds (shifted by >= 1 hour)
    within each ``segment_id`` sorted chronologically.
    """
    work = df.copy()
    work["timestamp"] = pd.to_datetime(work["timestamp"])
    work = work.sort_values(["segment_id", "timestamp"]).reset_index(drop=True)

    work["hour"] = work["timestamp"].dt.hour.astype(int)
    work["day_of_week"] = work["timestamp"].dt.day_of_week.astype(int)
    work["month"] = work["timestamp"].dt.month.astype(int)
    work["is_holiday_festival"] = work["is_holiday_festival"].astype(int)
    work["rain_intensity"] = work["rain_intensity"].astype(float)
    work["temperature"] = work["temperature"].astype(float)

    grouped = work.groupby("segment_id", sort=False)["speed_kmh"]
    work["lag_speed_1h"] = grouped.shift(1)
    work["lag_speed_2h"] = grouped.shift(2)
    work["lag_speed_3h"] = grouped.shift(3)
    work["lag_speed_24h"] = grouped.shift(24)

    # Strictly causal rolling averages based on lag_speed_1h (t-1 backwards)
    work["rolling_mean_3h"] = grouped.transform(lambda s: s.shift(1).rolling(3, min_periods=1).mean())
    work["rolling_mean_6h"] = grouped.transform(lambda s: s.shift(1).rolling(6, min_periods=1).mean())
    work["rolling_mean_24h"] = grouped.transform(lambda s: s.shift(1).rolling(24, min_periods=1).mean())

    # Drop the initial 24h warmup rows per segment where lag_24h is unavailable
    work = work.dropna(subset=["lag_speed_1h", "lag_speed_2h", "lag_speed_3h", "lag_speed_24h"]).reset_index(drop=True)

    if segment_vocab is None:
        unique_segs = sorted(work["segment_id"].unique().tolist())
        segment_vocab = {seg: idx for idx, seg in enumerate(unique_segs)}
    if road_class_vocab is None:
        unique_classes = sorted(work["road_class"].unique().tolist())
        road_class_vocab = {rc: idx for idx, rc in enumerate(unique_classes)}

    work["road_segment_id"] = work["segment_id"].map(segment_vocab).fillna(-1).astype(int)
    work["road_class"] = work["road_class"].map(road_class_vocab).fillna(-1).astype(int)

    return work, segment_vocab, road_class_vocab


def encode_inference_rows(
    rows: pd.DataFrame,
    segment_vocab: Dict[str, int],
    road_class_vocab: Dict[str, int],
) -> pd.DataFrame:
    """Prepare a DataFrame of inference rows with exact ``FEATURE_COLUMNS`` ordering."""
    df = rows.copy()
    df["road_segment_id"] = df["segment_id"].map(segment_vocab).fillna(0).astype(int)
    df["road_class"] = df["road_class_raw"].map(road_class_vocab).fillna(0).astype(int)
    for col in FEATURE_COLUMNS:
        if col not in df.columns:
            raise ValueError(f"Missing inference feature column: {col}")
    return df[FEATURE_COLUMNS]
