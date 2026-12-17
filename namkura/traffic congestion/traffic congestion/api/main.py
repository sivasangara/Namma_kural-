"""FastAPI backend for Chennai Traffic Pulse.

Provides cached graph & LightGBM model inference across:
- GET /health
- GET /places
- POST /predict (and GET /predict)
- POST /route
- POST /forecast
"""

from __future__ import annotations

import json
import os
from contextlib import asynccontextmanager
from functools import lru_cache
from typing import Any, Dict

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from api.schemas import (
    ForecastRequest,
    ForecastResponse,
    HealthResponse,
    PredictRequest,
    RouteRequest,
    RouteResponse,
)
from data.chennai_config import CORRIDORS
from data.network import load_cached_network
from model.predict import TrafficPredictor, get_predictor
from model.routing import ChennaiRouter, LightweightRoadGraph


@lru_cache(maxsize=1)
def get_cached_resources() -> Dict[str, Any]:
    """Load and cache the Chennai District OSMnx graph, places, geojson, and ML predictor."""
    G, boundary_gdf, places, corridors_geo = load_cached_network()
    road_graph = LightweightRoadGraph.from_osmnx(G, places)
    predictor = get_predictor()
    router = ChennaiRouter(road_graph=road_graph, predictor=predictor)
    boundary_json = json.loads(boundary_gdf.to_json())
    return {
        "osmnx_graph": G,
        "road_graph": road_graph,
        "boundary_geojson": boundary_json,
        "places": places,
        "corridors_geo": corridors_geo,
        "predictor": predictor,
        "router": router,
    }


@asynccontextmanager
async def lifespan(_app: FastAPI):
    get_cached_resources()
    yield


app = FastAPI(
    title="Chennai Traffic Pulse API",
    description="Bilingual traffic forecasting and alternate routing API for Chennai District.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    res = get_cached_resources()
    predictor: TrafficPredictor = res["predictor"]
    rg: LightweightRoadGraph = res["road_graph"]
    metrics = predictor.metrics or {}
    return HealthResponse(
        status="ok",
        graph_loaded=rg.graph.number_of_nodes() > 0,
        model_loaded=predictor is not None,
        provider=str(metrics.get("provider", os.getenv("TRAFFIC_PROVIDER", "synthetic"))),
        is_simulated=bool(metrics.get("is_simulated", True)),
        num_nodes=rg.graph.number_of_nodes(),
        num_edges=rg.graph.number_of_edges(),
        num_places=len(res["places"]),
        num_corridors=len(CORRIDORS),
    )


@app.get("/places")
def get_places() -> Dict[str, Any]:
    res = get_cached_resources()
    predictor: TrafficPredictor = res["predictor"]
    metrics = predictor.metrics or {}
    return {
        "is_simulated": bool(metrics.get("is_simulated", True)),
        "provider": str(metrics.get("provider", "synthetic")),
        "places": res["places"],
        "corridors": [
            {
                "id": c.id,
                "name_en": c.name_en,
                "name_ta": c.name_ta,
                "road_class": c.road_class,
                "free_flow_kmh": c.free_flow_kmh,
            }
            for c in CORRIDORS
        ],
        "corridors_geojson": res["corridors_geo"],
        "boundary_geojson": res["boundary_geojson"],
    }


@app.post("/predict")
def predict_post(req: PredictRequest) -> Dict[str, Any]:
    res = get_cached_resources()
    predictor: TrafficPredictor = res["predictor"]
    metrics = predictor.metrics or {}
    forecasts = predictor.forecast_next_24h(
        start_hour=req.hour,
        is_weekend=req.is_weekend,
        rain_intensity=req.rain_intensity,
        month=req.month,
        is_holiday_festival=req.is_holiday_festival,
        horizon_hours=req.horizon_hours,
    )
    payload: Dict[str, Any] = {
        "is_simulated": bool(metrics.get("is_simulated", True)),
        "provider": str(metrics.get("provider", "synthetic")),
        "forecasts": forecasts,
    }
    if req.include_geojson:
        payload["corridors_geojson"] = res["corridors_geo"]
    return payload


@app.get("/predict")
def predict_get(
    hour: int = Query(default=9, ge=0, le=23),
    is_weekend: bool = Query(default=False),
    rain_intensity: float = Query(default=0.0, ge=0.0, le=50.0),
    is_holiday_festival: bool = Query(default=False),
    month: int = Query(default=12, ge=1, le=12),
    horizon_hours: int = Query(default=1, ge=1, le=24),
    include_geojson: bool = Query(default=False),
) -> Dict[str, Any]:
    return predict_post(
        PredictRequest(
            hour=hour,
            is_weekend=is_weekend,
            rain_intensity=rain_intensity,
            is_holiday_festival=is_holiday_festival,
            month=month,
            horizon_hours=horizon_hours,
            include_geojson=include_geojson,
        )
    )


@app.post("/route", response_model=RouteResponse)
def compute_route(req: RouteRequest) -> RouteResponse:
    res = get_cached_resources()
    router: ChennaiRouter = res["router"]
    predictor: TrafficPredictor = res["predictor"]
    metrics = predictor.metrics or {}
    try:
        route_data = router.find_routes(
            origin_id=req.origin_id,
            destination_id=req.destination_id,
            hour=req.departure_hour,
            is_weekend=req.is_weekend,
            rain_intensity=req.rain_intensity,
            is_holiday_festival=req.is_holiday_festival,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return RouteResponse(
        is_simulated=bool(metrics.get("is_simulated", True)),
        provider=str(metrics.get("provider", "synthetic")),
        **route_data,
    )


@app.post("/forecast", response_model=ForecastResponse)
def compute_forecast(req: ForecastRequest) -> ForecastResponse:
    res = get_cached_resources()
    router: ChennaiRouter = res["router"]
    predictor: TrafficPredictor = res["predictor"]
    metrics = predictor.metrics or {}
    try:
        forecast_data = router.forecast_best_departure(
            origin_id=req.origin_id,
            destination_id=req.destination_id,
            start_hour=req.start_hour,
            is_weekend=req.is_weekend,
            rain_intensity=req.rain_intensity,
            is_holiday_festival=req.is_holiday_festival,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return ForecastResponse(
        is_simulated=bool(metrics.get("is_simulated", True)),
        provider=str(metrics.get("provider", "synthetic")),
        **forecast_data,
    )


@app.get("/metrics")
def get_model_metrics() -> Dict[str, Any]:
    res = get_cached_resources()
    predictor: TrafficPredictor = res["predictor"]
    return predictor.metrics
