"""Training, chronological evaluation, baseline comparison, and SHAP explanation."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, Tuple

import joblib
import lightgbm as lgb
import matplotlib
import numpy as np
import pandas as pd
import shap
from sklearn.metrics import f1_score, mean_absolute_error, root_mean_squared_error

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from data.chennai_config import speed_to_congestion_class
from data.providers import get_provider
from model.features import (
    CATEGORICAL_FEATURES,
    CONGESTION_CLASSES,
    CONGESTION_TO_IDX,
    FEATURE_COLUMNS,
    IDX_TO_CONGESTION,
    build_feature_matrix,
)

ARTIFACTS_DIR = Path(__file__).resolve().parent / "artifacts"
MODEL_BUNDLE_PATH = ARTIFACTS_DIR / "traffic_models.joblib"
METRICS_PATH = ARTIFACTS_DIR / "metrics.json"
SHAP_SUMMARY_PATH = ARTIFACTS_DIR / "shap_summary.png"
SHAP_BAR_PATH = ARTIFACTS_DIR / "shap_importance_bar.png"


def chronological_split(
    df: pd.DataFrame,
    train_frac: float = 0.65,
    val_frac: float = 0.175,
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Split DataFrame strictly by timestamp (no random shuffling)."""
    unique_ts = np.sort(df["timestamp"].unique())
    n_ts = len(unique_ts)
    train_end = unique_ts[int(n_ts * train_frac)]
    val_end = unique_ts[int(n_ts * (train_frac + val_frac))]

    train_df = df[df["timestamp"] <= train_end].copy()
    val_df = df[(df["timestamp"] > train_end) & (df["timestamp"] <= val_end)].copy()
    test_df = df[df["timestamp"] > val_end].copy()
    return train_df, val_df, test_df


def build_historical_baseline(train_df: pd.DataFrame) -> pd.DataFrame:
    """Compute historical-average speed lookup by (segment_id, hour, is_weekend)."""
    tmp = train_df.copy()
    tmp["is_weekend"] = (tmp["day_of_week"] >= 5).astype(int)
    baseline = (
        tmp.groupby(["segment_id", "hour", "is_weekend"], as_index=False)["speed_kmh"]
        .mean()
        .rename(columns={"speed_kmh": "baseline_speed_kmh"})
    )
    return baseline


def evaluate_predictions(
    y_speed_true: np.ndarray,
    y_speed_pred: np.ndarray,
    y_cls_true: np.ndarray,
    y_cls_pred: np.ndarray,
) -> Dict[str, float]:
    """Compute MAE, RMSE, macro F1, and weighted F1."""
    return {
        "mae": round(float(mean_absolute_error(y_speed_true, y_speed_pred)), 4),
        "rmse": round(float(root_mean_squared_error(y_speed_true, y_speed_pred)), 4),
        "f1_macro": round(float(f1_score(y_cls_true, y_cls_pred, average="macro")), 4),
        "f1_weighted": round(float(f1_score(y_cls_true, y_cls_pred, average="weighted")), 4),
    }


def _generate_shap_plots(
    regressor: lgb.LGBMRegressor,
    X_sample: pd.DataFrame,
    summary_path: Path,
    bar_path: Path,
) -> Dict[str, float]:
    """Generate SHAP beeswarm and bar importance plots and return mean |SHAP| values."""
    explainer = shap.TreeExplainer(regressor)
    shap_values = explainer.shap_values(X_sample)
    if isinstance(shap_values, list):
        shap_arr = np.asarray(shap_values[0])
    else:
        shap_arr = np.asarray(shap_values)

    mean_abs = np.mean(np.abs(shap_arr), axis=0)
    importance_dict = {
        col: round(float(val), 4)
        for col, val in sorted(zip(X_sample.columns, mean_abs), key=lambda kv: kv[1], reverse=True)
    }

    plt.figure(figsize=(10, 6))
    shap.summary_plot(shap_arr, X_sample, show=False, max_display=15)
    plt.title("Chennai Traffic Pulse — SHAP Feature Impact on Predicted Speed (km/h)")
    plt.tight_layout()
    plt.savefig(summary_path, dpi=150, bbox_inches="tight")
    plt.close()

    plt.figure(figsize=(9, 5.5))
    shap.summary_plot(shap_arr, X_sample, plot_type="bar", show=False, max_display=15)
    plt.title("Chennai Traffic Pulse — Mean |SHAP| Feature Importance")
    plt.tight_layout()
    plt.savefig(bar_path, dpi=150, bbox_inches="tight")
    plt.close()

    return importance_dict


def train_and_evaluate(provider_name: str | None = None, artifacts_dir: Path | str = ARTIFACTS_DIR) -> Dict[str, Any]:
    """End-to-end training pipeline: load data, engineer features, split, train, evaluate, SHAP, save."""
    out_dir = Path(artifacts_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    provider = get_provider(provider_name)
    raw_df = provider.load_historical_data()

    feat_df, segment_vocab, road_class_vocab = build_feature_matrix(raw_df)
    train_df, val_df, test_df = chronological_split(feat_df)

    X_train = train_df[FEATURE_COLUMNS]
    y_train_speed = train_df["speed_kmh"].to_numpy()
    y_train_cls = train_df["congestion_class"].map(CONGESTION_TO_IDX).to_numpy()

    X_val = val_df[FEATURE_COLUMNS]
    y_val_speed = val_df["speed_kmh"].to_numpy()
    y_val_cls = val_df["congestion_class"].map(CONGESTION_TO_IDX).to_numpy()

    X_test = test_df[FEATURE_COLUMNS]
    y_test_speed = test_df["speed_kmh"].to_numpy()
    y_test_cls = test_df["congestion_class"].map(CONGESTION_TO_IDX).to_numpy()

    # LightGBM Speed Regressor
    regressor = lgb.LGBMRegressor(
        n_estimators=550,
        learning_rate=0.045,
        num_leaves=47,
        subsample_for_bin=50000,
        colsample_bytree=0.85,
        subsample=0.85,
        random_state=42,
        n_jobs=-1,
        verbose=-1,
    )
    regressor.fit(
        X_train,
        y_train_speed,
        eval_set=[(X_val, y_val_speed)],
        categorical_feature=CATEGORICAL_FEATURES,
        callbacks=[lgb.early_stopping(stopping_rounds=40, verbose=False)],
    )

    # LightGBM Congestion Classifier (light / moderate / heavy)
    classifier = lgb.LGBMClassifier(
        objective="multiclass",
        num_class=len(CONGESTION_CLASSES),
        n_estimators=450,
        learning_rate=0.05,
        num_leaves=41,
        class_weight="balanced",
        colsample_bytree=0.85,
        subsample=0.85,
        random_state=42,
        n_jobs=-1,
        verbose=-1,
    )
    classifier.fit(
        X_train,
        y_train_cls,
        eval_set=[(X_val, y_val_cls)],
        categorical_feature=CATEGORICAL_FEATURES,
        callbacks=[lgb.early_stopping(stopping_rounds=40, verbose=False)],
    )

    # Predictions on validation & test sets
    val_speed_pred = np.clip(regressor.predict(X_val), 5.0, 75.0)
    val_cls_pred = classifier.predict(X_val)
    test_speed_pred = np.clip(regressor.predict(X_test), 5.0, 75.0)
    test_cls_pred = classifier.predict(X_test)

    lgbm_val_metrics = evaluate_predictions(y_val_speed, val_speed_pred, y_val_cls, val_cls_pred)
    lgbm_test_metrics = evaluate_predictions(y_test_speed, test_speed_pred, y_test_cls, test_cls_pred)

    # Historical-average baseline (fit strictly on train split)
    baseline_table = build_historical_baseline(train_df)
    test_base = test_df[["segment_id", "hour", "day_of_week"]].copy()
    test_base["is_weekend"] = (test_base["day_of_week"] >= 5).astype(int)
    test_base = test_base.merge(baseline_table, on=["segment_id", "hour", "is_weekend"], how="left")
    global_mean = float(y_train_speed.mean())
    base_speed_pred = test_base["baseline_speed_kmh"].fillna(global_mean).to_numpy()
    base_cls_pred = np.array([CONGESTION_TO_IDX[speed_to_congestion_class(float(s))] for s in base_speed_pred])
    baseline_test_metrics = evaluate_predictions(y_test_speed, base_speed_pred, y_test_cls, base_cls_pred)

    # Build segment metadata + hourly profile lookup for 24h forecasting seeds
    segment_meta = (
        raw_df.groupby("segment_id", as_index=False)
        .agg(
            corridor_id=("corridor_id", "first"),
            road_name=("road_name", "first"),
            road_class=("road_class", "first"),
            free_flow_kmh=("free_flow_kmh", "first"),
            lat=("lat", "first"),
            lon=("lon", "first"),
        )
        .to_dict(orient="records")
    )

    # Full-data hourly baseline for fast inference lag seeding
    full_hourly_profile = build_historical_baseline(feat_df)

    # SHAP explanation on stratified/evenly spaced test sample
    sample_n = min(1500, len(X_test))
    sample_idx = np.linspace(0, len(X_test) - 1, num=sample_n, dtype=int)
    X_shap = X_test.iloc[sample_idx].copy()
    shap_importance = _generate_shap_plots(
        regressor,
        X_shap,
        out_dir / "shap_summary.png",
        out_dir / "shap_importance_bar.png",
    )

    metrics_payload: Dict[str, Any] = {
        "provider": provider.provider_name,
        "is_simulated": provider.is_simulated,
        "split_sizes": {
            "train": int(len(train_df)),
            "validation": int(len(val_df)),
            "test": int(len(test_df)),
        },
        "split_ranges": {
            "train": [str(train_df["timestamp"].min()), str(train_df["timestamp"].max())],
            "validation": [str(val_df["timestamp"].min()), str(val_df["timestamp"].max())],
            "test": [str(test_df["timestamp"].min()), str(test_df["timestamp"].max())],
        },
        "feature_columns": FEATURE_COLUMNS,
        "lightgbm_validation": lgbm_val_metrics,
        "lightgbm_test": lgbm_test_metrics,
        "historical_average_baseline_test": baseline_test_metrics,
        "shap_mean_abs_importance": shap_importance,
    }

    bundle = {
        "regressor": regressor,
        "classifier": classifier,
        "feature_columns": FEATURE_COLUMNS,
        "segment_vocab": segment_vocab,
        "road_class_vocab": road_class_vocab,
        "idx_to_congestion": IDX_TO_CONGESTION,
        "segment_meta": segment_meta,
        "hourly_profile": full_hourly_profile,
        "metrics": metrics_payload,
    }

    joblib.dump(bundle, out_dir / "traffic_models.joblib", compress=3)
    (out_dir / "metrics.json").write_text(json.dumps(metrics_payload, indent=2), encoding="utf-8")
    return metrics_payload


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Train LightGBM traffic models and generate SHAP plots.")
    parser.add_argument("--provider", type=str, default=None)
    args = parser.parse_args()
    metrics = train_and_evaluate(provider_name=args.provider)
    print(json.dumps(metrics, indent=2))
