"""Inference and 24-hour iterative forecasting using trained LightGBM models."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

import joblib
import numpy as np
import pandas as pd

from data.chennai_config import CORRIDOR_BY_ID, speed_to_congestion_class
from model.features import FEATURE_COLUMNS

DEFAULT_BUNDLE_PATH = Path(__file__).resolve().parent / "artifacts" / "traffic_models.joblib"


class TrafficPredictor:
    """Loads serialized LightGBM models and predicts segment & corridor speeds."""

    def __init__(self, bundle_path: Path | str = DEFAULT_BUNDLE_PATH) -> None:
        self.bundle_path = Path(bundle_path)
        if not self.bundle_path.exists():
            raise FileNotFoundError(
                f"Model bundle not found at {self.bundle_path}. Run `python -m model.train` first."
            )
        bundle = joblib.load(self.bundle_path)
        self.regressor = bundle["regressor"]
        self.classifier = bundle["classifier"]
        self.feature_columns: List[str] = bundle["feature_columns"]
        self.segment_vocab: Dict[str, int] = bundle["segment_vocab"]
        self.road_class_vocab: Dict[str, int] = bundle["road_class_vocab"]
        self.idx_to_congestion: Dict[int, str] = bundle["idx_to_congestion"]
        self.segment_meta: List[Dict[str, Any]] = bundle["segment_meta"]
        self.hourly_profile: pd.DataFrame = bundle["hourly_profile"]
        self.metrics: Dict[str, Any] = bundle["metrics"]

        # Pre-index hourly baseline lookup: (segment_id, hour, is_weekend) -> speed
        self._profile_lookup: Dict[tuple[str, int, int], float] = {
            (str(r.segment_id), int(r.hour), int(r.is_weekend)): float(r.baseline_speed_kmh)
            for r in self.hourly_profile.itertuples(index=False)
        }

    def _seed_history(self, segment_id: str, start_hour: int, is_weekend: int, fallback: float) -> List[float]:
        """Return 24-hour historical speed buffer ending at (start_hour - 1)."""
        history: List[float] = []
        for back in range(24, 0, -1):
            h = (start_hour - back) % 24
            val = self._profile_lookup.get((segment_id, h, is_weekend), fallback)
            history.append(val)
        return history

    def _build_step_dataframe(
        self,
        hour: int,
        day_of_week: int,
        month: int,
        is_holiday_festival: int,
        rain_intensity: float,
        temperature: float,
        buffers: Dict[str, List[float]],
    ) -> pd.DataFrame:
        rows: List[Dict[str, Any]] = []
        for seg in self.segment_meta:
            sid = seg["segment_id"]
            buf = buffers[sid]
            rows.append(
                {
                    "hour": int(hour),
                    "day_of_week": int(day_of_week),
                    "month": int(month),
                    "is_holiday_festival": int(is_holiday_festival),
                    "rain_intensity": float(rain_intensity),
                    "temperature": float(temperature),
                    "road_segment_id": int(self.segment_vocab.get(sid, 0)),
                    "road_class": int(self.road_class_vocab.get(seg["road_class"], 0)),
                    "lag_speed_1h": float(buf[-1]),
                    "lag_speed_2h": float(buf[-2]),
                    "lag_speed_3h": float(buf[-3]),
                    "lag_speed_24h": float(buf[-24]),
                    "rolling_mean_3h": float(np.mean(buf[-3:])),
                    "rolling_mean_6h": float(np.mean(buf[-6:])),
                    "rolling_mean_24h": float(np.mean(buf[-24:])),
                }
            )
        return pd.DataFrame(rows, columns=self.feature_columns)

    def predict_segments(
        self,
        hour: int,
        is_weekend: bool = False,
        rain_intensity: float = 0.0,
        temperature: Optional[float] = None,
        month: int = 12,
        is_holiday_festival: bool = False,
    ) -> List[Dict[str, Any]]:
        """Predict speed and congestion class for every road segment at a target hour."""
        forecasts = self.forecast_next_24h(
            start_hour=hour,
            is_weekend=is_weekend,
            rain_intensity=rain_intensity,
            temperature=temperature,
            month=month,
            is_holiday_festival=is_holiday_festival,
            horizon_hours=1,
        )
        return forecasts[0]["segments"]

    def forecast_next_24h(
        self,
        start_hour: int,
        is_weekend: bool = False,
        rain_intensity: float = 0.0,
        temperature: Optional[float] = None,
        month: int = 12,
        is_holiday_festival: bool = False,
        horizon_hours: int = 24,
    ) -> List[Dict[str, Any]]:
        """Autoregressively forecast speed & congestion across the next ``horizon_hours`` (up to 24)."""
        horizon = max(1, min(24, int(horizon_hours)))
        start_dow = 5 if is_weekend else 2  # Saturday or Wednesday representative
        if temperature is None:
            base_temp = 26.5 if month in (11, 12, 1) else 30.0
            temperature = base_temp - min(float(rain_intensity) * 0.18, 3.0)

        buffers: Dict[str, List[float]] = {}
        for seg in self.segment_meta:
            sid = seg["segment_id"]
            buffers[sid] = self._seed_history(sid, start_hour, int(is_weekend), float(seg["free_flow_kmh"]) * 0.78)

        results: List[Dict[str, Any]] = []
        for offset in range(horizon):
            h = (start_hour + offset) % 24
            day_shift = (start_hour + offset) // 24
            dow = (start_dow + day_shift) % 7
            step_temp = float(temperature) + 2.5 * np.sin((h - 9) * np.pi / 12.0)

            X_step = self._build_step_dataframe(
                hour=h,
                day_of_week=dow,
                month=month,
                is_holiday_festival=int(is_holiday_festival),
                rain_intensity=float(rain_intensity),
                temperature=step_temp,
                buffers=buffers,
            )

            pred_speeds = np.clip(self.regressor.predict(X_step), 6.0, 72.0)
            pred_cls_idx = self.classifier.predict(X_step)
            pred_probs = self.classifier.predict_proba(X_step)

            step_segments: List[Dict[str, Any]] = []
            for idx, seg in enumerate(self.segment_meta):
                sid = seg["segment_id"]
                spd = round(float(pred_speeds[idx]), 2)
                # Blend classifier prediction with speed-threshold consistency
                cls_from_clf = self.idx_to_congestion.get(int(pred_cls_idx[idx]), speed_to_congestion_class(spd))
                cls_from_spd = speed_to_congestion_class(spd)
                # Keep speed-aligned label if speed and classifier disagree due to balanced weights
                congestion_cls = cls_from_spd if abs(spd - 25.0) > 4.0 else cls_from_clf

                buffers[sid].append(spd)
                if len(buffers[sid]) > 24:
                    buffers[sid].pop(0)

                corridor = CORRIDOR_BY_ID.get(seg["corridor_id"])
                step_segments.append(
                    {
                        "segment_id": sid,
                        "corridor_id": seg["corridor_id"],
                        "road_name": seg["road_name"],
                        "road_name_ta": corridor.name_ta if corridor else seg["road_name"],
                        "road_class": seg["road_class"],
                        "free_flow_kmh": float(seg["free_flow_kmh"]),
                        "predicted_speed_kmh": spd,
                        "congestion_class": congestion_cls,
                        "classifier_class": cls_from_clf,
                        "class_probabilities": {
                            self.idx_to_congestion[c_idx]: round(float(pred_probs[idx][c_idx]), 3)
                            for c_idx in range(len(pred_probs[idx]))
                        },
                        "lat": float(seg["lat"]),
                        "lon": float(seg["lon"]),
                    }
                )

            avg_speed = round(float(np.mean(pred_speeds)), 2)
            results.append(
                {
                    "offset_hour": offset,
                    "hour": h,
                    "day_of_week": dow,
                    "avg_speed_kmh": avg_speed,
                    "avg_congestion": speed_to_congestion_class(avg_speed),
                    "segments": step_segments,
                }
            )
        return results


@lru_cache(maxsize=2)
def get_predictor(bundle_path: str = str(DEFAULT_BUNDLE_PATH)) -> TrafficPredictor:
    return TrafficPredictor(bundle_path=bundle_path)
