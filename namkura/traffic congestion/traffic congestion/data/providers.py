"""Pluggable traffic data provider interface and adapters.

Change the ``TRAFFIC_PROVIDER`` environment variable (or config argument)
from ``"synthetic"`` to ``"csv"``, ``"tomtom"``, ``"here"``, or ``"google_maps"``
to swap out the synthetic feed for real historical or live traffic feeds.
"""

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

from data.chennai_config import CORRIDORS

DEFAULT_SYNTHETIC_PATH = Path(__file__).resolve().parent / "generated" / "chennai_traffic_6m.csv"

REQUIRED_COLUMNS = (
    "timestamp",
    "segment_id",
    "corridor_id",
    "road_name",
    "road_class",
    "speed_kmh",
    "rain_intensity",
    "temperature",
    "is_holiday_festival",
)


class TrafficDataProvider(ABC):
    """Abstract interface for historical and live Chennai traffic feeds."""

    provider_name: str = "base"
    is_simulated: bool = False

    @abstractmethod
    def load_historical_data(self) -> pd.DataFrame:
        """Return hourly traffic records matching ``REQUIRED_COLUMNS``."""

    def get_corridor_metadata(self) -> List[Dict[str, Any]]:
        """Return corridor definitions used by downstream models and routing."""
        return [
            {
                "id": c.id,
                "name_en": c.name_en,
                "name_ta": c.name_ta,
                "road_class": c.road_class,
                "free_flow_kmh": c.free_flow_kmh,
            }
            for c in CORRIDORS
        ]

    @staticmethod
    def validate_dataframe(df: pd.DataFrame) -> pd.DataFrame:
        missing = [col for col in REQUIRED_COLUMNS if col not in df.columns]
        if missing:
            raise ValueError(f"Traffic dataset is missing required columns: {missing}")
        out = df.copy()
        out["timestamp"] = pd.to_datetime(out["timestamp"])
        return out.sort_values(["segment_id", "timestamp"]).reset_index(drop=True)


class SyntheticTrafficProvider(TrafficDataProvider):
    """Reads the simulated 6-month Chennai hourly dataset (generates if absent)."""

    provider_name = "synthetic"
    is_simulated = True

    def __init__(self, data_path: Optional[Path | str] = None) -> None:
        self.data_path = Path(data_path) if data_path else DEFAULT_SYNTHETIC_PATH

    def load_historical_data(self) -> pd.DataFrame:
        if not self.data_path.exists():
            from data.generate import generate_and_save

            generate_and_save(output_path=self.data_path)
        df = pd.read_csv(self.data_path)
        return self.validate_dataframe(df)


class CSVTrafficProvider(TrafficDataProvider):
    """Loads real traffic observations from a CSV file matching the standard schema."""

    provider_name = "csv"
    is_simulated = False

    def __init__(self, csv_path: Optional[Path | str] = None) -> None:
        env_path = os.getenv("TRAFFIC_CSV_PATH")
        resolved = csv_path or env_path
        if not resolved:
            raise ValueError("CSVTrafficProvider requires csv_path or TRAFFIC_CSV_PATH env var.")
        self.csv_path = Path(resolved)

    def load_historical_data(self) -> pd.DataFrame:
        if not self.csv_path.exists():
            raise FileNotFoundError(f"CSV traffic file not found: {self.csv_path}")
        df = pd.read_csv(self.csv_path)
        return self.validate_dataframe(df)


class TomTomTrafficProvider(TrafficDataProvider):
    """Stub adapter for TomTom Traffic Flow Segment Data API v4.

    Expected endpoint:
      GET https://api.tomtom.com/traffic/services/4/flowSegmentData/absolute/10/json
      params: point={lat},{lon}, unit=KMPH, key={TOMTOM_API_KEY}
    Map response ``flowSegmentData.currentSpeed`` -> ``speed_kmh``.
    """

    provider_name = "tomtom"
    is_simulated = False

    def __init__(self, api_key: Optional[str] = None) -> None:
        self.api_key = api_key or os.getenv("TOMTOM_API_KEY", "")
        self.endpoint = "https://api.tomtom.com/traffic/services/4/flowSegmentData/absolute/10/json"

    def fetch_segment_speed(self, lat: float, lon: float) -> Dict[str, Any]:
        if not self.api_key:
            raise RuntimeError("Set TOMTOM_API_KEY to query TomTom Traffic Flow API.")
        raise NotImplementedError(
            "TomTom live HTTP polling is a stub. Implement requests.get(self.endpoint, ...) "
            "and accumulate snapshots into the standard REQUIRED_COLUMNS schema."
        )

    def load_historical_data(self) -> pd.DataFrame:
        raise NotImplementedError(
            "TomTom Traffic API provides real-time snapshots rather than bulk 6-month history. "
            "Poll fetch_segment_speed() on a schedule into a CSV/database and load via CSVTrafficProvider."
        )


class HERETrafficProvider(TrafficDataProvider):
    """Stub adapter for HERE Traffic API v7.

    Expected endpoint:
      GET https://data.traffic.hereapi.com/v7/flow
      params: in=bbox:80.10,12.88,80.32,13.20, locationReferencing=shape, apiKey={HERE_API_KEY}
    Map ``results[].currentFlow.speed`` (m/s -> km/h) to ``speed_kmh``.
    """

    provider_name = "here"
    is_simulated = False

    def __init__(self, api_key: Optional[str] = None) -> None:
        self.api_key = api_key or os.getenv("HERE_API_KEY", "")
        self.endpoint = "https://data.traffic.hereapi.com/v7/flow"

    def fetch_corridor_flows(self) -> List[Dict[str, Any]]:
        if not self.api_key:
            raise RuntimeError("Set HERE_API_KEY to query HERE Traffic API v7.")
        raise NotImplementedError(
            "HERE Traffic API v7 client is a stub. Map currentFlow.speed * 3.6 -> speed_kmh."
        )

    def load_historical_data(self) -> pd.DataFrame:
        raise NotImplementedError(
            "HERE Traffic API v7 provides live flow feeds. Store snapshots and load via CSVTrafficProvider."
        )


class GoogleMapsDistanceMatrixProvider(TrafficDataProvider):
    """Stub adapter for Google Maps Routes / Distance Matrix API.

    Expected endpoint:
      GET https://maps.googleapis.com/maps/api/distancematrix/json
      params: origins=..., destinations=..., departure_time=now, traffic_model=best_guess, key={GOOGLE_MAPS_API_KEY}
    Derive segment speed from ``distance.value / duration_in_traffic.value * 3.6``.
    """

    provider_name = "google_maps"
    is_simulated = False

    def __init__(self, api_key: Optional[str] = None) -> None:
        self.api_key = api_key or os.getenv("GOOGLE_MAPS_API_KEY", "")
        self.endpoint = "https://maps.googleapis.com/maps/api/distancematrix/json"

    def fetch_od_speeds(self, origins: List[str], destinations: List[str]) -> List[Dict[str, Any]]:
        if not self.api_key:
            raise RuntimeError("Set GOOGLE_MAPS_API_KEY to query Google Maps Distance Matrix API.")
        raise NotImplementedError(
            "Google Maps Distance Matrix adapter is a stub. Convert distance/duration_in_traffic to km/h."
        )

    def load_historical_data(self) -> pd.DataFrame:
        raise NotImplementedError(
            "Google Maps Distance Matrix does not export bulk 6-month historical series; "
            "archive periodic queries and load via CSVTrafficProvider."
        )


PROVIDER_REGISTRY = {
    "synthetic": SyntheticTrafficProvider,
    "csv": CSVTrafficProvider,
    "tomtom": TomTomTrafficProvider,
    "here": HERETrafficProvider,
    "google_maps": GoogleMapsDistanceMatrixProvider,
}


def get_provider(provider_name: Optional[str] = None, **kwargs: Any) -> TrafficDataProvider:
    """Instantiate the configured traffic data provider.

    Reads ``TRAFFIC_PROVIDER`` from the environment when ``provider_name`` is omitted.
    """
    selected = (provider_name or os.getenv("TRAFFIC_PROVIDER", "synthetic")).strip().lower()
    if selected not in PROVIDER_REGISTRY:
        valid = ", ".join(sorted(PROVIDER_REGISTRY.keys()))
        raise ValueError(f"Unknown traffic provider '{selected}'. Valid options: {valid}")
    return PROVIDER_REGISTRY[selected](**kwargs)
