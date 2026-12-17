"""Time-dependent shortest-path routing and 24-hour optimal departure calculation."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Set, Tuple

import networkx as nx
from shapely.geometry import LineString

from data.chennai_config import (
    CORRIDOR_BY_ID,
    PLACE_BY_ID,
    ROAD_CLASS_FREE_FLOW,
    speed_to_congestion_class,
)
from model.predict import TrafficPredictor


def _haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2.0 * r * math.asin(math.sqrt(a))


def _extract_edge_coords(G: nx.MultiDiGraph, u: int, v: int, data: Dict[str, Any]) -> List[List[float]]:
    geom = data.get("geometry")
    if isinstance(geom, LineString):
        return [[round(float(y), 5), round(float(x), 5)] for x, y in geom.coords]
    return [
        [round(float(G.nodes[u]["y"]), 5), round(float(G.nodes[u]["x"]), 5)],
        [round(float(G.nodes[v]["y"]), 5), round(float(G.nodes[v]["x"]), 5)],
    ]


@dataclass
class LightweightRoadGraph:
    """Thread-safe directed graph collapsed for fast time-dependent A* routing."""

    graph: nx.DiGraph
    node_coords: Dict[int, Tuple[float, float]]
    places_by_id: Dict[str, Dict[str, Any]]

    @classmethod
    def from_osmnx(cls, G: nx.MultiDiGraph, places: List[Dict[str, Any]]) -> "LightweightRoadGraph":
        dg = nx.DiGraph()
        node_coords: Dict[int, Tuple[float, float]] = {}
        for nid, ndata in G.nodes(data=True):
            nid_int = int(nid)
            lat = float(ndata["y"])
            lon = float(ndata["x"])
            node_coords[nid_int] = (lat, lon)
            dg.add_node(nid_int, y=lat, x=lon)

        # Keep shortest physical edge between each directed (u, v) pair
        for u, v, k, data in G.edges(keys=True, data=True):
            u_int, v_int = int(u), int(v)
            if u_int == v_int:
                continue
            length_m = float(data.get("length", 50.0))
            existing = dg.get_edge_data(u_int, v_int)
            if existing is not None and existing["length_m"] <= length_m:
                continue
            dg.add_edge(
                u_int,
                v_int,
                length_m=length_m,
                segment_id=str(data.get("segment_id", "")),
                corridor_id=str(data.get("corridor_id", "")),
                road_class=str(data.get("road_class", "unclassified")),
                clean_name=str(data.get("clean_name", "")),
                free_flow_kmh=float(data.get("free_flow_kmh", ROAD_CLASS_FREE_FLOW.get(str(data.get("road_class", "")), 28.0))),
                coords=_extract_edge_coords(G, u, v, data),
            )

        places_by_id = {p["id"]: p for p in places}
        return cls(graph=dg, node_coords=node_coords, places_by_id=places_by_id)


class ChennaiRouter:
    """Computes fastest and penalized-alternative routes using predicted edge speeds."""

    def __init__(self, road_graph: LightweightRoadGraph, predictor: TrafficPredictor) -> None:
        self.rg = road_graph
        self.predictor = predictor

    def _build_speed_maps(
        self, segment_predictions: List[Dict[str, Any]]
    ) -> Tuple[Dict[str, float], Dict[str, float], float]:
        seg_speeds: Dict[str, float] = {}
        class_ratios: Dict[str, List[float]] = {}
        all_ratios: List[float] = []

        for item in segment_predictions:
            spd = float(item["predicted_speed_kmh"])
            ff = max(10.0, float(item["free_flow_kmh"]))
            ratio = max(0.20, min(1.05, spd / ff))
            seg_speeds[item["segment_id"]] = spd
            rc = str(item["road_class"])
            class_ratios.setdefault(rc, []).append(ratio)
            all_ratios.append(ratio)

        class_ratio_avg = {rc: float(sum(vals) / len(vals)) for rc, vals in class_ratios.items()}
        city_ratio = float(sum(all_ratios) / len(all_ratios)) if all_ratios else 0.78
        return seg_speeds, class_ratio_avg, city_ratio

    def _edge_speed_kmh(
        self,
        edge_data: Dict[str, Any],
        seg_speeds: Dict[str, float],
        class_ratios: Dict[str, float],
        city_ratio: float,
    ) -> float:
        sid = edge_data.get("segment_id", "")
        if sid and sid in seg_speeds:
            return seg_speeds[sid]
        ff = float(edge_data.get("free_flow_kmh", 28.0))
        rc = str(edge_data.get("road_class", "unclassified"))
        ratio = class_ratios.get(rc, city_ratio)
        return max(8.0, min(68.0, ff * ratio))

    def _run_astar(
        self,
        orig_node: int,
        dest_node: int,
        seg_speeds: Dict[str, float],
        class_ratios: Dict[str, float],
        city_ratio: float,
        penalized_edges: Optional[Set[Tuple[int, int]]] = None,
        penalty_factor: float = 1.0,
    ) -> List[int]:
        dg = self.rg.graph
        coords = self.rg.node_coords
        dest_lat, dest_lon = coords[dest_node]
        pen_set = penalized_edges or set()

        def heuristic(u: int, _v: int) -> float:
            ulat, ulon = coords[u]
            # 22.0 m/s (~79 km/h) upper bound ensures strict admissibility
            return _haversine_meters(ulat, ulon, dest_lat, dest_lon) / 22.0

        def weight_fn(u: int, v: int, data: Dict[str, Any]) -> float:
            spd_kmh = self._edge_speed_kmh(data, seg_speeds, class_ratios, city_ratio)
            spd_ms = max(2.0, spd_kmh / 3.6)
            t_sec = float(data["length_m"]) / spd_ms
            if (u, v) in pen_set:
                t_sec *= penalty_factor
            return t_sec

        return nx.astar_path(dg, orig_node, dest_node, heuristic=heuristic, weight=weight_fn)

    def _summarize_path(
        self,
        path: List[int],
        seg_speeds: Dict[str, float],
        class_ratios: Dict[str, float],
        city_ratio: float,
        route_type: str,
    ) -> Dict[str, Any]:
        dg = self.rg.graph
        total_dist_m = 0.0
        total_time_s = 0.0
        weighted_ff_speed = 0.0
        full_coords: List[List[float]] = []
        route_segments: List[Dict[str, Any]] = []
        main_roads: List[str] = []
        main_roads_ta: List[str] = []
        seen_roads: Set[str] = set()

        for i in range(len(path) - 1):
            u, v = path[i], path[i + 1]
            data = dg[u][v]
            length_m = float(data["length_m"])
            spd_kmh = self._edge_speed_kmh(data, seg_speeds, class_ratios, city_ratio)
            spd_ms = max(2.0, spd_kmh / 3.6)
            edge_time_s = length_m / spd_ms

            total_dist_m += length_m
            total_time_s += edge_time_s
            weighted_ff_speed += float(data.get("free_flow_kmh", 35.0)) * length_m

            edge_coords = data["coords"]
            if not full_coords:
                full_coords.extend(edge_coords)
            else:
                full_coords.extend(edge_coords[1:])

            cid = data.get("corridor_id", "")
            corridor = CORRIDOR_BY_ID.get(cid)
            road_label_en = corridor.name_en if corridor else data.get("clean_name", "")
            road_label_ta = corridor.name_ta if corridor else road_label_en

            if corridor or (data.get("road_class") in ("motorway", "trunk", "primary") and road_label_en):
                if road_label_en and road_label_en not in seen_roads and not road_label_en.lower().startswith("unclassified"):
                    seen_roads.add(road_label_en)
                    main_roads.append(road_label_en)
                    main_roads_ta.append(road_label_ta)

            route_segments.append(
                {
                    "coordinates": edge_coords,
                    "speed_kmh": round(spd_kmh, 1),
                    "congestion_class": speed_to_congestion_class(spd_kmh),
                    "road_name": road_label_en or "Local Road",
                    "corridor_id": cid,
                }
            )

        distance_km = round(total_dist_m / 1000.0, 2)
        travel_time_min = round(total_time_s / 60.0, 1)
        avg_speed_kmh = round((total_dist_m / 1000.0) / max(total_time_s / 3600.0, 1e-4), 1)
        avg_congestion = speed_to_congestion_class(avg_speed_kmh)

        avg_ff = weighted_ff_speed / max(total_dist_m, 1.0)
        congestion_score = round(max(0.0, min(1.0, 1.0 - (avg_speed_kmh / max(avg_ff, 15.0)))), 3)

        if not main_roads:
            main_roads = ["Chennai Arterial Roads"]
            main_roads_ta = ["சென்னை முக்கிய சாலைகள்"]

        return {
            "route_type": route_type,
            "travel_time_min": travel_time_min,
            "distance_km": distance_km,
            "avg_speed_kmh": avg_speed_kmh,
            "avg_congestion": avg_congestion,
            "congestion_score": congestion_score,
            "main_roads": main_roads[:6],
            "main_roads_ta": main_roads_ta[:6],
            "coordinates": full_coords,
            "segments": route_segments,
        }

    def find_routes(
        self,
        origin_id: str,
        destination_id: str,
        hour: int,
        is_weekend: bool = False,
        rain_intensity: float = 0.0,
        is_holiday_festival: bool = False,
        segment_predictions: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Compute fastest route and one penalized alternative route."""
        if origin_id not in self.rg.places_by_id:
            raise ValueError(f"Unknown origin '{origin_id}'")
        if destination_id not in self.rg.places_by_id:
            raise ValueError(f"Unknown destination '{destination_id}'")
        if origin_id == destination_id:
            raise ValueError("Origin and destination must be different.")

        orig_place = self.rg.places_by_id[origin_id]
        dest_place = self.rg.places_by_id[destination_id]
        orig_node = int(orig_place["node_id"])
        dest_node = int(dest_place["node_id"])

        if segment_predictions is None:
            segment_predictions = self.predictor.predict_segments(
                hour=hour,
                is_weekend=is_weekend,
                rain_intensity=rain_intensity,
                is_holiday_festival=is_holiday_festival,
            )

        seg_speeds, class_ratios, city_ratio = self._build_speed_maps(segment_predictions)

        fastest_path = self._run_astar(orig_node, dest_node, seg_speeds, class_ratios, city_ratio)
        fastest_summary = self._summarize_path(fastest_path, seg_speeds, class_ratios, city_ratio, "fastest")

        # Penalize primary route edges to discover a genuinely distinct alternative route
        primary_edges: Set[Tuple[int, int]] = set(zip(fastest_path[:-1], fastest_path[1:]))
        # Also penalize reverse direction on the same corridor segments to avoid trivial U-turns
        for u, v in list(primary_edges):
            primary_edges.add((v, u))

        alt_path = self._run_astar(
            orig_node,
            dest_node,
            seg_speeds,
            class_ratios,
            city_ratio,
            penalized_edges=primary_edges,
            penalty_factor=2.8,
        )
        overlap = len(set(alt_path) & set(fastest_path)) / max(len(fastest_path), 1)
        if overlap > 0.85:
            alt_path = self._run_astar(
                orig_node,
                dest_node,
                seg_speeds,
                class_ratios,
                city_ratio,
                penalized_edges=primary_edges,
                penalty_factor=6.0,
            )

        alt_summary = self._summarize_path(alt_path, seg_speeds, class_ratios, city_ratio, "alternative")

        return {
            "origin": orig_place,
            "destination": dest_place,
            "departure_hour": int(hour),
            "is_weekend": bool(is_weekend),
            "rain_intensity": float(rain_intensity),
            "fastest_route": fastest_summary,
            "alternative_route": alt_summary,
        }

    def forecast_best_departure(
        self,
        origin_id: str,
        destination_id: str,
        start_hour: int = 0,
        is_weekend: bool = False,
        rain_intensity: float = 0.0,
        is_holiday_festival: bool = False,
    ) -> Dict[str, Any]:
        """Evaluate fastest travel time across the next 24 hours and identify the best hour."""
        if origin_id not in self.rg.places_by_id or destination_id not in self.rg.places_by_id:
            raise ValueError("Invalid origin or destination place ID.")
        if origin_id == destination_id:
            raise ValueError("Origin and destination must be different.")

        orig_node = int(self.rg.places_by_id[origin_id]["node_id"])
        dest_node = int(self.rg.places_by_id[destination_id]["node_id"])

        hourly_forecasts = self.predictor.forecast_next_24h(
            start_hour=start_hour,
            is_weekend=is_weekend,
            rain_intensity=rain_intensity,
            is_holiday_festival=is_holiday_festival,
            horizon_hours=24,
        )

        hourly_series: List[Dict[str, Any]] = []
        for step in hourly_forecasts:
            seg_speeds, class_ratios, city_ratio = self._build_speed_maps(step["segments"])
            path = self._run_astar(orig_node, dest_node, seg_speeds, class_ratios, city_ratio)
            # Fast travel-time / distance accumulation without full geometry building
            dg = self.rg.graph
            total_dist_m = 0.0
            total_time_s = 0.0
            for i in range(len(path) - 1):
                data = dg[path[i]][path[i + 1]]
                length_m = float(data["length_m"])
                spd_kmh = self._edge_speed_kmh(data, seg_speeds, class_ratios, city_ratio)
                total_dist_m += length_m
                total_time_s += length_m / max(2.0, spd_kmh / 3.6)

            avg_spd = round((total_dist_m / 1000.0) / max(total_time_s / 3600.0, 1e-4), 1)
            hourly_series.append(
                {
                    "offset_hour": int(step["offset_hour"]),
                    "hour": int(step["hour"]),
                    "travel_time_min": round(total_time_s / 60.0, 1),
                    "distance_km": round(total_dist_m / 1000.0, 2),
                    "avg_speed_kmh": avg_spd,
                    "avg_congestion": speed_to_congestion_class(avg_spd),
                }
            )

        best_entry = min(hourly_series, key=lambda x: x["travel_time_min"])
        worst_entry = max(hourly_series, key=lambda x: x["travel_time_min"])

        return {
            "origin": self.rg.places_by_id[origin_id],
            "destination": self.rg.places_by_id[destination_id],
            "start_hour": int(start_hour),
            "best_departure_hour": int(best_entry["hour"]),
            "best_travel_time_min": float(best_entry["travel_time_min"]),
            "worst_departure_hour": int(worst_entry["hour"]),
            "worst_travel_time_min": float(worst_entry["travel_time_min"]),
            "time_saved_min": round(float(worst_entry["travel_time_min"] - best_entry["travel_time_min"]), 1),
            "hourly_forecast": hourly_series,
        }
