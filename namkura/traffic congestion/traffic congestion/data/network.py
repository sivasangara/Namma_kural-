"""Chennai District OSMnx road network loader, clipper, corridor tagger, and cache.

Limits the road network strictly to ``Chennai, Tamil Nadu, India`` (Greater Chennai
Corporation / Chennai District boundary), maps all 14 canonical corridors onto
graph edges, and snaps all 24 selectable origins/destinations to valid road nodes.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import geopandas as gpd
import networkx as nx
import numpy as np
import osmnx as ox
from shapely.geometry import LineString, Point

from data.chennai_config import (
    CHENNAI_PLACE_QUERY,
    CORRIDOR_BY_ID,
    CORRIDORS,
    PLACES,
    ROAD_CLASS_FREE_FLOW,
    CorridorSpec,
)

CACHE_DIR = Path(__file__).resolve().parent / "cache"
GRAPH_PATH = CACHE_DIR / "chennai_drive.graphml"
BOUNDARY_PATH = CACHE_DIR / "chennai_boundary.geojson"
PLACES_PATH = CACHE_DIR / "places_snapped.json"
CORRIDORS_GEO_PATH = CACHE_DIR / "corridors.geojson"


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _normalize_highway(hw: Any) -> str:
    if isinstance(hw, list):
        hw = hw[0] if hw else "unclassified"
    s = str(hw or "unclassified").lower()
    for candidate in ("motorway", "trunk", "primary", "secondary", "tertiary", "residential"):
        if candidate in s:
            return candidate
    return "unclassified"


def _normalize_name(val: Any) -> str:
    if isinstance(val, list):
        return " ".join(str(x) for x in val if x)
    return str(val) if val else ""


def _match_corridor_by_name(name: str, ref: str) -> Optional[CorridorSpec]:
    combined = f"{name} {ref}".lower()
    if not combined.strip():
        return None
    for corridor in CORRIDORS:
        for alias in corridor.osm_aliases:
            if alias in combined:
                return corridor
    return None


def _point_to_polyline_min_dist_km(lat: float, lon: float, poly: Tuple[Tuple[float, float], ...]) -> float:
    if not poly:
        return 999.0
    best = 999.0
    for i in range(len(poly) - 1):
        ax, ay = poly[i]
        bx, by = poly[i + 1]
        # Project point onto segment in local degree space (adequate at ~500m scale)
        dx, dy = bx - ax, by - ay
        if dx == 0 and dy == 0:
            d = _haversine_km(lat, lon, ax, ay)
        else:
            t = max(0.0, min(1.0, ((lat - ax) * dx + (lon - ay) * dy) / (dx * dx + dy * dy)))
            px, py = ax + t * dx, ay + t * dy
            d = _haversine_km(lat, lon, px, py)
        if d < best:
            best = d
    if len(poly) == 1:
        best = _haversine_km(lat, lon, poly[0][0], poly[0][1])
    return best


def tag_graph_corridors(G: nx.MultiDiGraph) -> nx.MultiDiGraph:
    """Annotate graph edges with canonical corridor_id, road_class, and segment_id."""
    corridor_counts: Dict[str, int] = {c.id: 0 for c in CORRIDORS}

    # Pass 1: Match by OSM road name / ref
    for u, v, k, data in G.edges(keys=True, data=True):
        road_class = _normalize_highway(data.get("highway"))
        name = _normalize_name(data.get("name"))
        ref = _normalize_name(data.get("ref"))
        data["road_class"] = road_class
        data["clean_name"] = name or road_class.title()
        data["free_flow_kmh"] = ROAD_CLASS_FREE_FLOW.get(road_class, 28.0)

        matched = _match_corridor_by_name(name, ref)
        if matched is not None:
            data["corridor_id"] = matched.id
            data["corridor_name"] = matched.name_en
            data["free_flow_kmh"] = matched.free_flow_kmh
            corridor_counts[matched.id] += 1
        else:
            data["corridor_id"] = ""
            data["corridor_name"] = ""

    # Pass 2: For any corridor with few/no OSM name matches, assign nearest arterial edges
    # along its reference polyline so all 14 corridors exist in the graph and map.
    major_classes = {"motorway", "trunk", "primary", "secondary", "tertiary"}
    for corridor in CORRIDORS:
        if corridor_counts[corridor.id] >= 4:
            continue
        candidates: List[Tuple[float, Any, Any, Any]] = []
        for u, v, k, data in G.edges(keys=True, data=True):
            if data.get("road_class") not in major_classes:
                continue
            mid_lat = (G.nodes[u]["y"] + G.nodes[v]["y"]) / 2.0
            mid_lon = (G.nodes[u]["x"] + G.nodes[v]["x"]) / 2.0
            dist_km = _point_to_polyline_min_dist_km(mid_lat, mid_lon, corridor.ref_coords)
            if dist_km <= 0.45:
                candidates.append((dist_km, u, v, k))
        candidates.sort(key=lambda item: item[0])
        for _, u, v, k in candidates[:30]:
            edge_data = G[u][v][k]
            if not edge_data.get("corridor_id"):
                edge_data["corridor_id"] = corridor.id
                edge_data["corridor_name"] = corridor.name_en
                edge_data["clean_name"] = corridor.name_en
                edge_data["free_flow_kmh"] = corridor.free_flow_kmh
                corridor_counts[corridor.id] += 1

    # Assign segment_id buckets (1..n_segs) per corridor edge based on position
    for u, v, k, data in G.edges(keys=True, data=True):
        cid = data.get("corridor_id", "")
        if cid and cid in CORRIDOR_BY_ID:
            corridor = CORRIDOR_BY_ID[cid]
            pts = corridor.ref_coords
            n_segs = max(2, len(pts) - 1) if pts else 3
            mid_lat = (G.nodes[u]["y"] + G.nodes[v]["y"]) / 2.0
            mid_lon = (G.nodes[u]["x"] + G.nodes[v]["x"]) / 2.0
            best_idx = 1
            best_d = 999.0
            for idx in range(n_segs):
                if pts and idx + 1 < len(pts):
                    slat = (pts[idx][0] + pts[idx + 1][0]) / 2.0
                    slon = (pts[idx][1] + pts[idx + 1][1]) / 2.0
                    d = _haversine_km(mid_lat, mid_lon, slat, slon)
                    if d < best_d:
                        best_d = d
                        best_idx = idx + 1
            data["segment_id"] = f"{cid}_seg_{best_idx}"
        else:
            data["segment_id"] = ""

    return G


def _build_corridors_geojson(G: nx.MultiDiGraph) -> Dict[str, Any]:
    """Export tagged corridor edges as lightweight GeoJSON for map visualization."""
    features: List[Dict[str, Any]] = []
    seen_pairs = set()
    for u, v, k, data in G.edges(keys=True, data=True):
        cid = data.get("corridor_id", "")
        if not cid:
            continue
        pair_key = (min(u, v), max(u, v), cid)
        if pair_key in seen_pairs:
            continue
        seen_pairs.add(pair_key)

        geom = data.get("geometry")
        if isinstance(geom, LineString):
            coords = [[round(float(x), 5), round(float(y), 5)] for x, y in geom.coords]
        else:
            coords = [
                [round(float(G.nodes[u]["x"]), 5), round(float(G.nodes[u]["y"]), 5)],
                [round(float(G.nodes[v]["x"]), 5), round(float(G.nodes[v]["y"]), 5)],
            ]
        corridor = CORRIDOR_BY_ID.get(cid)
        features.append(
            {
                "type": "Feature",
                "properties": {
                    "corridor_id": cid,
                    "segment_id": data.get("segment_id", f"{cid}_seg_1"),
                    "name_en": corridor.name_en if corridor else data.get("corridor_name", ""),
                    "name_ta": corridor.name_ta if corridor else "",
                    "road_class": data.get("road_class", "primary"),
                    "free_flow_kmh": float(data.get("free_flow_kmh", 40.0)),
                },
                "geometry": {
                    "type": "LineString",
                    "coordinates": coords,
                },
            }
        )
    return {"type": "FeatureCollection", "features": features}


def _snap_places(G: nx.MultiDiGraph, boundary_gdf: gpd.GeoDataFrame) -> List[Dict[str, Any]]:
    """Snap all 24 Chennai places to nearest node in the Chennai District road network."""
    boundary_geom = boundary_gdf.geometry.union_all() if hasattr(boundary_gdf.geometry, "union_all") else boundary_gdf.geometry.unary_union
    lons = [p.lon for p in PLACES]
    lats = [p.lat for p in PLACES]
    nearest_node_ids = ox.distance.nearest_nodes(G, X=lons, Y=lats)

    snapped: List[Dict[str, Any]] = []
    for place, node_id in zip(PLACES, nearest_node_ids):
        node = G.nodes[node_id]
        in_poly = bool(boundary_geom.contains(Point(place.lon, place.lat)))
        snapped.append(
            {
                "id": place.id,
                "name_en": place.name_en,
                "name_ta": place.name_ta,
                "lat": place.lat,
                "lon": place.lon,
                "node_id": int(node_id),
                "snapped_lat": round(float(node["y"]), 6),
                "snapped_lon": round(float(node["x"]), 6),
                "in_district_boundary": in_poly,
                "zone": place.zone,
            }
        )
    return snapped


def build_and_cache_network(force_refresh: bool = False) -> Tuple[nx.MultiDiGraph, gpd.GeoDataFrame, List[Dict[str, Any]], Dict[str, Any]]:
    """Fetch Chennai District road network via OSMnx, clip to district, tag corridors, and cache."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    if (
        not force_refresh
        and GRAPH_PATH.exists()
        and BOUNDARY_PATH.exists()
        and PLACES_PATH.exists()
        and CORRIDORS_GEO_PATH.exists()
    ):
        G = ox.load_graphml(GRAPH_PATH)
        boundary_gdf = gpd.read_file(BOUNDARY_PATH)
        places = json.loads(PLACES_PATH.read_text(encoding="utf-8"))
        corridors_geo = json.loads(CORRIDORS_GEO_PATH.read_text(encoding="utf-8"))
        return G, boundary_gdf, places, corridors_geo

    ox.settings.use_cache = True
    ox.settings.log_console = False

    boundary_gdf = ox.geocode_to_gdf(CHENNAI_PLACE_QUERY)
    polygon = boundary_gdf.geometry.iloc[0]

    # Fetch drive network and clip strictly to Chennai District polygon
    G_raw = ox.graph_from_polygon(polygon, network_type="drive", simplify=True)
    # Retain largest strongly connected component so every OD pair can route cleanly
    if hasattr(ox, "truncate") and hasattr(ox.truncate, "largest_component"):
        G = ox.truncate.largest_component(G_raw, strongly=True)
    else:
        G = ox.utils_graph.get_largest_component(G_raw, strongly=True)

    G = tag_graph_corridors(G)
    corridors_geo = _build_corridors_geojson(G)
    places = _snap_places(G, boundary_gdf)

    ox.save_graphml(G, GRAPH_PATH)
    boundary_gdf.to_file(BOUNDARY_PATH, driver="GeoJSON")
    PLACES_PATH.write_text(json.dumps(places, ensure_ascii=False, indent=2), encoding="utf-8")
    CORRIDORS_GEO_PATH.write_text(json.dumps(corridors_geo, ensure_ascii=False), encoding="utf-8")

    return G, boundary_gdf, places, corridors_geo


def load_cached_network() -> Tuple[nx.MultiDiGraph, gpd.GeoDataFrame, List[Dict[str, Any]], Dict[str, Any]]:
    """Load cached Chennai District graph and metadata (building on first run if needed)."""
    return build_and_cache_network(force_refresh=False)


if __name__ == "__main__":
    G, boundary_gdf, places, corridors_geo = build_and_cache_network(force_refresh=True)
    area_km2 = float(boundary_gdf.to_crs(epsg=32644).geometry.area.iloc[0] / 1e6)
    tagged_cids = sorted({f["properties"]["corridor_id"] for f in corridors_geo["features"]})
    print(f"Chennai District boundary area: {area_km2:.1f} sq km")
    print(f"Graph nodes: {G.number_of_nodes():,}, edges: {G.number_of_edges():,}")
    print(f"Tagged corridors ({len(tagged_cids)}/14): {tagged_cids}")
    print(f"Snapped places: {len(places)}")
