import React, { useEffect, useRef } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";

const TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";

const TILE_ATTR =
  '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';

function congestionColor(cls, theme) {
  if (cls === "heavy") return theme === "dark" ? "#ef4444" : "#dc2626";
  if (cls === "moderate") return theme === "dark" ? "#f59e0b" : "#d97706";
  return theme === "dark" ? "#22c55e" : "#16a34a";
}

export default function ChennaiMap({
  theme,
  lang,
  t,
  boundaryGeojson,
  corridorsGeojson,
  segmentPredictions,
  routeData,
}) {
  const containerRef = useRef(null);
  const mapRef = useRef(null);
  const tileRef = useRef(null);
  const boundaryLayerRef = useRef(null);
  const corridorLayerRef = useRef(null);
  const routeLayerRef = useRef(null);

  // Initialize Leaflet map once
  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = L.map(containerRef.current, {
      center: [13.0475, 80.2375],
      zoom: 12,
      zoomControl: true,
      scrollWheelZoom: true,
    });

    tileRef.current = L.tileLayer(TILE_URL, {
      attribution: TILE_ATTR,
      maxZoom: 19,
      className: theme === "dark" ? "map-tiles-dark" : "map-tiles-light",
    }).addTo(map);

    boundaryLayerRef.current = L.layerGroup().addTo(map);
    corridorLayerRef.current = L.layerGroup().addTo(map);
    routeLayerRef.current = L.layerGroup().addTo(map);
    mapRef.current = map;

    const handleResize = () => {
      map.invalidateSize();
    };
    window.addEventListener("resize", handleResize);

    return () => {
      window.removeEventListener("resize", handleResize);
      map.remove();
      mapRef.current = null;
    };
  }, []);

  // Swap map tiles on dark/light theme toggle
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    if (tileRef.current) {
      map.removeLayer(tileRef.current);
    }
    tileRef.current = L.tileLayer(TILE_URL, {
      attribution: TILE_ATTR,
      maxZoom: 19,
      className: theme === "dark" ? "map-tiles-dark" : "map-tiles-light",
    }).addTo(map);
  }, [theme]);

  // Draw Chennai District boundary outline
  useEffect(() => {
    const layer = boundaryLayerRef.current;
    if (!layer) return;
    layer.clearLayers();
    if (!boundaryGeojson) return;

    L.geoJSON(boundaryGeojson, {
      style: {
        color: theme === "dark" ? "#64748b" : "#475569",
        weight: 2,
        dashArray: "6 6",
        fillOpacity: 0.02,
        interactive: false,
      },
    }).addTo(layer);
  }, [boundaryGeojson, theme]);

  // Draw major Chennai corridors colored green/amber/red by predicted speed
  useEffect(() => {
    const layer = corridorLayerRef.current;
    if (!layer) return;
    layer.clearLayers();
    if (!corridorsGeojson || !corridorsGeojson.features) return;

    const predBySeg = {};
    for (const seg of segmentPredictions || []) {
      predBySeg[seg.segment_id] = seg;
    }

    L.geoJSON(corridorsGeojson, {
      style: (feature) => {
        const sid = feature?.properties?.segment_id;
        const pred = predBySeg[sid];
        const cls = pred?.congestion_class || "light";
        return {
          color: congestionColor(cls, theme),
          weight: 3.5,
          opacity: 0.72,
        };
      },
      onEachFeature: (feature, leafletLayer) => {
        const props = feature.properties || {};
        const pred = predBySeg[props.segment_id];
        const name = lang === "ta" && props.name_ta ? props.name_ta : props.name_en;
        const speedText = pred ? `${pred.predicted_speed_kmh} ${t("kmhUnit")}` : `${props.free_flow_kmh} ${t("kmhUnit")}`;
        const clsKey = pred?.congestion_class || "light";
        const clsLabel = t(`congestion.${clsKey}`);
        leafletLayer.bindPopup(
          `<div class="map-popup">
            <strong>${name}</strong><br/>
            <span>${t("corridorTooltipSpeed")}: <b>${speedText}</b> (${clsLabel})</span>
          </div>`
        );
      },
    }).addTo(layer);
  }, [corridorsGeojson, segmentPredictions, theme, lang, t]);

  // Draw fastest recommended route, alternative route, and origin/destination pins
  useEffect(() => {
    const map = mapRef.current;
    const layer = routeLayerRef.current;
    if (!map || !layer) return;
    layer.clearLayers();
    if (!routeData) return;

    const { fastest_route: fast, alternative_route: alt, origin, destination } = routeData;
    const boundsPoints = [];

    if (alt && Array.isArray(alt.coordinates) && alt.coordinates.length > 1) {
      L.polyline(alt.coordinates, {
        color: theme === "dark" ? "#a78bfa" : "#7c3aed",
        weight: 5,
        opacity: 0.85,
        dashArray: "10 8",
      })
        .bindPopup(
          `<strong>${t("alternativeRouteTitle")}</strong><br/>${alt.travel_time_min} ${t("minutesUnit")} · ${alt.distance_km} ${t("kmUnit")}`
        )
        .addTo(layer);
      boundsPoints.push(...alt.coordinates);
    }

    if (fast && Array.isArray(fast.coordinates) && fast.coordinates.length > 1) {
      // Casing line for crisp contrast on dark and light basemaps
      L.polyline(fast.coordinates, {
        color: theme === "dark" ? "#0f172a" : "#ffffff",
        weight: 9,
        opacity: 0.9,
      }).addTo(layer);

      L.polyline(fast.coordinates, {
        color: theme === "dark" ? "#38bdf8" : "#0284c7",
        weight: 5.5,
        opacity: 0.98,
      })
        .bindPopup(
          `<strong>${t("fastestRouteTitle")}</strong><br/>${fast.travel_time_min} ${t("minutesUnit")} · ${fast.distance_km} ${t("kmUnit")}`
        )
        .addTo(layer);
      boundsPoints.push(...fast.coordinates);
    }

    const createPin = (label, bg) =>
      L.divIcon({
        className: "custom-route-pin",
        html: `<div style="background:${bg};color:#fff;width:28px;height:28px;border-radius:50%;display:flex;align-items:center;justify-content:center;font-weight:700;font-size:13px;border:2px solid #fff;box-shadow:0 2px 6px rgba(0,0,0,0.4)">${label}</div>`,
        iconSize: [28, 28],
        iconAnchor: [14, 14],
      });

    if (origin) {
      const oLat = origin.snapped_lat ?? origin.lat;
      const oLon = origin.snapped_lon ?? origin.lon;
      const oName = t(`places.${origin.id}`);
      L.marker([oLat, oLon], { icon: createPin("A", "#16a34a") })
        .bindPopup(`<strong>${t("originMarker")}:</strong> ${oName}`)
        .addTo(layer);
    }

    if (destination) {
      const dLat = destination.snapped_lat ?? destination.lat;
      const dLon = destination.snapped_lon ?? destination.lon;
      const dName = t(`places.${destination.id}`);
      L.marker([dLat, dLon], { icon: createPin("B", "#dc2626") })
        .bindPopup(`<strong>${t("destinationMarker")}:</strong> ${dName}`)
        .addTo(layer);
    }

    if (boundsPoints.length > 1) {
      map.fitBounds(boundsPoints, { padding: [38, 38], maxZoom: 14 });
    }
  }, [routeData, theme, lang, t]);

  return (
    <div className="map-wrapper">
      <div
        ref={containerRef}
        className="leaflet-container-host"
        role="region"
        aria-label={t("mapTitle")}
      />
      <div className="map-legend" aria-label={t("legendTitle")}>
        <div className="legend-item">
          <span className="legend-swatch swatch-light" />
          <span>{t("legendLight")}</span>
        </div>
        <div className="legend-item">
          <span className="legend-swatch swatch-moderate" />
          <span>{t("legendModerate")}</span>
        </div>
        <div className="legend-item">
          <span className="legend-swatch swatch-heavy" />
          <span>{t("legendHeavy")}</span>
        </div>
        <div className="legend-item">
          <span className="legend-line line-fastest" />
          <span>{t("legendFastest")}</span>
        </div>
        <div className="legend-item">
          <span className="legend-line line-alt" />
          <span>{t("legendAlternative")}</span>
        </div>
      </div>
    </div>
  );
}
