"""Pydantic request and response schemas for the Chennai Traffic Pulse API."""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, model_validator

from data.chennai_config import PLACE_BY_ID


class PredictRequest(BaseModel):
    hour: int = Field(default=9, ge=0, le=23, description="Departure hour in 24h format (0-23)")
    is_weekend: bool = Field(default=False, description="Whether the day is Saturday or Sunday")
    rain_intensity: float = Field(default=0.0, ge=0.0, le=50.0, description="Rain intensity in mm/h")
    is_holiday_festival: bool = Field(default=False, description="Festival or public holiday flag")
    month: int = Field(default=12, ge=1, le=12, description="Calendar month (1-12)")
    horizon_hours: int = Field(default=1, ge=1, le=24, description="Forecast horizon up to 24 hours")
    include_geojson: bool = Field(default=False, description="Include Chennai corridor GeoJSON features")


class RouteRequest(BaseModel):
    origin_id: str = Field(..., min_length=2, description="Origin place ID from /places")
    destination_id: str = Field(..., min_length=2, description="Destination place ID from /places")
    departure_hour: int = Field(default=9, ge=0, le=23, description="Departure hour (0-23)")
    is_weekend: bool = Field(default=False)
    rain_intensity: float = Field(default=0.0, ge=0.0, le=50.0)
    is_holiday_festival: bool = Field(default=False)
    month: int = Field(default=12, ge=1, le=12)

    @model_validator(mode="after")
    def validate_places(self) -> "RouteRequest":
        if self.origin_id not in PLACE_BY_ID:
            raise ValueError(f"Invalid origin_id '{self.origin_id}'. Call /places for valid IDs.")
        if self.destination_id not in PLACE_BY_ID:
            raise ValueError(f"Invalid destination_id '{self.destination_id}'. Call /places for valid IDs.")
        if self.origin_id == self.destination_id:
            raise ValueError("origin_id and destination_id must be different.")
        return self


class ForecastRequest(BaseModel):
    origin_id: str = Field(..., min_length=2)
    destination_id: str = Field(..., min_length=2)
    start_hour: int = Field(default=0, ge=0, le=23)
    is_weekend: bool = Field(default=False)
    rain_intensity: float = Field(default=0.0, ge=0.0, le=50.0)
    is_holiday_festival: bool = Field(default=False)
    month: int = Field(default=12, ge=1, le=12)

    @model_validator(mode="after")
    def validate_places(self) -> "ForecastRequest":
        if self.origin_id not in PLACE_BY_ID:
            raise ValueError(f"Invalid origin_id '{self.origin_id}'. Call /places for valid IDs.")
        if self.destination_id not in PLACE_BY_ID:
            raise ValueError(f"Invalid destination_id '{self.destination_id}'. Call /places for valid IDs.")
        if self.origin_id == self.destination_id:
            raise ValueError("origin_id and destination_id must be different.")
        return self


class RouteSegmentOut(BaseModel):
    coordinates: List[List[float]]
    speed_kmh: float
    congestion_class: Literal["light", "moderate", "heavy"]
    road_name: str
    corridor_id: str


class RouteSummaryOut(BaseModel):
    route_type: Literal["fastest", "alternative"]
    travel_time_min: float
    distance_km: float
    avg_speed_kmh: float
    avg_congestion: Literal["light", "moderate", "heavy"]
    congestion_score: float
    main_roads: List[str]
    main_roads_ta: List[str]
    coordinates: List[List[float]]
    segments: List[RouteSegmentOut]


class RouteResponse(BaseModel):
    is_simulated: bool
    provider: str
    origin: Dict[str, Any]
    destination: Dict[str, Any]
    departure_hour: int
    is_weekend: bool
    rain_intensity: float
    fastest_route: RouteSummaryOut
    alternative_route: RouteSummaryOut


class HourlyForecastItem(BaseModel):
    offset_hour: int
    hour: int
    travel_time_min: float
    distance_km: float
    avg_speed_kmh: float
    avg_congestion: Literal["light", "moderate", "heavy"]


class ForecastResponse(BaseModel):
    is_simulated: bool
    provider: str
    origin: Dict[str, Any]
    destination: Dict[str, Any]
    start_hour: int
    best_departure_hour: int
    best_travel_time_min: float
    worst_departure_hour: int
    worst_travel_time_min: float
    time_saved_min: float
    hourly_forecast: List[HourlyForecastItem]


class HealthResponse(BaseModel):
    status: str
    graph_loaded: bool
    model_loaded: bool
    provider: str
    is_simulated: bool
    num_nodes: int
    num_edges: int
    num_places: int
    num_corridors: int
