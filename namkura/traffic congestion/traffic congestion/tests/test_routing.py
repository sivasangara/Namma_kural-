"""Unit tests for Chennai District routing and 24-hour departure optimization."""

from __future__ import annotations

import pytest

from data.network import GRAPH_PATH, load_cached_network
from model.predict import DEFAULT_BUNDLE_PATH, TrafficPredictor
from model.routing import ChennaiRouter, LightweightRoadGraph


@pytest.fixture(scope="module")
def router() -> ChennaiRouter:
    if not GRAPH_PATH.exists() or not DEFAULT_BUNDLE_PATH.exists():
        pytest.skip("Cached OSMnx graph or model bundle not yet built")
    G, _boundary, places, _geo = load_cached_network()
    rg = LightweightRoadGraph.from_osmnx(G, places)
    predictor = TrafficPredictor(DEFAULT_BUNDLE_PATH)
    return ChennaiRouter(road_graph=rg, predictor=predictor)


def test_route_tambaram_to_egmore_peak_vs_midday(router: ChennaiRouter):
    peak = router.find_routes("tambaram", "egmore", hour=9, is_weekend=False, rain_intensity=0.0)
    midday = router.find_routes("tambaram", "egmore", hour=14, is_weekend=False, rain_intensity=0.0)

    for res in (peak, midday):
        fast = res["fastest_route"]
        alt = res["alternative_route"]
        assert fast["distance_km"] > 5.0
        assert fast["travel_time_min"] > 5.0
        assert fast["avg_congestion"] in {"light", "moderate", "heavy"}
        assert len(fast["main_roads"]) >= 1
        assert len(fast["coordinates"]) > 10

        assert alt["distance_km"] > 5.0
        assert alt["travel_time_min"] >= fast["travel_time_min"] * 0.95
        assert alt["avg_congestion"] in {"light", "moderate", "heavy"}
        assert len(alt["coordinates"]) > 10

    # Morning 9 AM peak travel time should exceed 2 PM midday off-peak travel time
    assert peak["fastest_route"]["travel_time_min"] > midday["fastest_route"]["travel_time_min"]


def test_forecast_best_departure_24h(router: ChennaiRouter):
    fc = router.forecast_best_departure("tambaram", "egmore", start_hour=6, is_weekend=False, rain_intensity=0.0)
    assert len(fc["hourly_forecast"]) == 24
    assert 0 <= fc["best_departure_hour"] <= 23
    assert fc["best_travel_time_min"] <= fc["worst_travel_time_min"]
    assert fc["time_saved_min"] >= 0.0


def test_invalid_od_raises(router: ChennaiRouter):
    with pytest.raises(ValueError):
        router.find_routes("tambaram", "tambaram", hour=9)
    with pytest.raises(ValueError):
        router.find_routes("unknown_place", "egmore", hour=9)
