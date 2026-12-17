"""Unit tests for feature engineering, model input shapes, and 24h forecasting."""

from __future__ import annotations

import pandas as pd
import pytest

from data.chennai_config import CORRIDORS, PLACES
from data.generate import generate_synthetic_traffic
from model.features import FEATURE_COLUMNS, build_feature_matrix
from model.predict import DEFAULT_BUNDLE_PATH, TrafficPredictor
from model.train import chronological_split


def test_feature_columns_and_shape():
    df = generate_synthetic_traffic(start_date="2026-10-01", days=5, seed=7)
    feat_df, seg_vocab, rc_vocab = build_feature_matrix(df)

    assert len(FEATURE_COLUMNS) == 15
    for col in FEATURE_COLUMNS:
        assert col in feat_df.columns
        assert feat_df[col].isna().sum() == 0

    X = feat_df[FEATURE_COLUMNS]
    assert X.shape[1] == 15
    assert len(seg_vocab) == df["segment_id"].nunique()
    assert len(rc_vocab) >= 3

    train_df, val_df, test_df = chronological_split(feat_df)
    assert train_df["timestamp"].max() < val_df["timestamp"].min()
    assert val_df["timestamp"].max() < test_df["timestamp"].min()


def test_chennai_catalog_counts():
    assert len(CORRIDORS) == 14
    assert len(PLACES) == 24
    for place in PLACES:
        assert place.name_en
        assert place.name_ta


@pytest.mark.skipif(not DEFAULT_BUNDLE_PATH.exists(), reason="Trained model bundle not yet built")
def test_trained_model_input_shape_and_24h_forecast():
    predictor = TrafficPredictor(DEFAULT_BUNDLE_PATH)
    assert predictor.regressor.n_features_in_ == len(FEATURE_COLUMNS)
    assert predictor.classifier.n_features_in_ == len(FEATURE_COLUMNS)

    forecasts = predictor.forecast_next_24h(start_hour=6, is_weekend=False, rain_intensity=0.0)
    assert len(forecasts) == 24
    hours_seen = [step["hour"] for step in forecasts]
    assert hours_seen[0] == 6
    assert hours_seen[-1] == 5

    for step in forecasts:
        assert step["avg_congestion"] in {"light", "moderate", "heavy"}
        assert len(step["segments"]) > 0
        for seg in step["segments"]:
            assert 5.0 <= seg["predicted_speed_kmh"] <= 75.0
            assert seg["congestion_class"] in {"light", "moderate", "heavy"}
