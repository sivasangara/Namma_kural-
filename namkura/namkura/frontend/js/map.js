/* Namma Kural — Leaflet + OpenStreetMap helpers (real tiles, no fake map). */
(function (global) {
  const PILOT_CENTER = [12.916, 80.221]; // Sholinganallur
  const PILOT_ZOOM = 14;
  const OSM_ATTR =
    '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';

  /* Tiles come from the backend tile proxy (/api/tiles), which caches them on
     disk: cached tiles are served with no internet, and a neutral grid tile
     is shown for areas never visited while online. Pins, popups and pin
     picking keep working offline either way. */
  function tiles() {
    const base = (global.API && global.API.base) || "";
    return L.tileLayer(base + "/api/tiles/{z}/{x}/{y}.png", {
      attribution: OSM_ATTR,
      maxZoom: 19,
    });
  }

  /* Editable single-marker map (report page + manual pick).
     Tap/click anywhere on the map to place or move the pin; drag the pin to
     fine-tune. Every change fires opts.onChange(lat, lon). */
  function singleMarkerMap(elId, opts = {}) {
    const map = L.map(elId, { zoomControl: true }).setView(
      opts.center || PILOT_CENTER,
      opts.zoom || PILOT_ZOOM
    );
    tiles().addTo(map);
    let marker = null;
    let accuracyCircle = null;

    function popupHtml(lat, lon) {
      return `<strong>${I18N.t("marker.you")}</strong><br/>${lat.toFixed(5)}, ${lon.toFixed(5)}`;
    }

    function setMarker(lat, lon, accuracy, draggable = true, pan = true) {
      if (marker) map.removeLayer(marker);
      if (accuracyCircle) map.removeLayer(accuracyCircle);
      marker = L.marker([lat, lon], { draggable }).addTo(map);
      marker.bindPopup(popupHtml(lat, lon));
      if (accuracy) {
        accuracyCircle = L.circle([lat, lon], {
          radius: accuracy, color: "#1a5fb4", weight: 1, fillColor: "#1a5fb4", fillOpacity: 0.1,
        }).addTo(map);
      }
      if (pan) map.setView([lat, lon], Math.max(map.getZoom(), 16));
      if (draggable) {
        marker.on("dragend", () => {
          const p = marker.getLatLng();
          marker.setPopupContent(popupHtml(p.lat, p.lng));
          opts.onChange && opts.onChange(p.lat, p.lng);
        });
      }
      return marker;
    }

    // Click/tap the map to drop or reposition the pin (no re-centering so the
    // clicked spot stays under the pointer). Clicks on the pin, popups and
    // controls are ignored so they keep their own behaviour.
    map.on("click", (e) => {
      const t = e.originalEvent && e.originalEvent.target;
      if (t && t.closest && t.closest(".leaflet-marker-icon, .leaflet-popup, .leaflet-control")) {
        return;
      }
      const p = e.latlng;
      setMarker(p.lat, p.lng, null, true, false);
      opts.onChange && opts.onChange(p.lat, p.lng);
    });

    return {
      leaflet: map,
      setMarker,
      invalidateSize: () => map.invalidateSize(),
      getMarkerLatLng: () => (marker ? marker.getLatLng() : null),
    };
  }

  /* Multi-marker map for the live problem map + dashboards. */
  function markerMap(elId, opts = {}) {
    const map = L.map(elId).setView(opts.center || PILOT_CENTER, opts.zoom || PILOT_ZOOM);
    tiles().addTo(map);
    const qualityLayer = L.layerGroup().addTo(map);
    const layer = L.layerGroup().addTo(map);
    const routeLayer = L.layerGroup().addTo(map);
    const hazardLayer = L.layerGroup().addTo(map);

    const colors = { High: "#c0392b", Medium: "#d9822b", Low: "#12805c" };

    function icon(sev) {
      const c = colors[sev] || "#12468f";
      return L.divIcon({
        className: "",
        html: `<div style="width:18px;height:18px;border-radius:50%;background:${c};border:2px solid #fff;box-shadow:0 0 0 1px rgba(0,0,0,.25)"></div>`,
        iconSize: [18, 18],
        iconAnchor: [9, 9],
      });
    }

    function render(items, onClick) {
      layer.clearLayers();
      items.forEach((it) => {
        const m = L.marker([it.latitude, it.longitude], { icon: icon(it.severity) });
        m.bindPopup(opts.popup ? opts.popup(it) : it.complaint_code);
        if (onClick) m.on("click", () => onClick(it));
        m.addTo(layer);
      });
      if (items.length && opts.fit !== false) {
        const bounds = L.latLngBounds(items.map((i) => [i.latitude, i.longitude]));
        map.fitBounds(bounds.pad(0.25), { maxZoom: 16 });
      }
    }

    function renderQuality(cells) {
      qualityLayer.clearLayers();
      cells.forEach((cell) => {
        const score = cell.road_quality_score;
        const color = score < 45 ? "#c0392b" : score < 75 ? "#d9822b" : "#12805c";
        const marker = L.circleMarker([cell.latitude, cell.longitude], {
          radius: 15,
          color,
          weight: 2,
          fillColor: color,
          fillOpacity: 0.3,
        });
        if (opts.qualityPopup) marker.bindPopup(opts.qualityPopup(cell));
        if (opts.onQualityClick) {
          marker.on("click", () => opts.onQualityClick(cell));
        }
        marker.addTo(qualityLayer);
      });
    }

    function showQuality(visible) {
      if (visible) qualityLayer.addTo(map);
      else map.removeLayer(qualityLayer);
    }

    function renderRoutes(routes, recommendedIndex) {
      routeLayer.clearLayers();
      routes.forEach((route, index) => {
        const coordinates = route.geometry.coordinates.map(([lon, lat]) => [lat, lon]);
        L.polyline(coordinates, {
          color: index === recommendedIndex ? "#12805c" : "#2367a8",
          weight: index === recommendedIndex ? 7 : 5,
          opacity: index === recommendedIndex ? 0.9 : 0.65,
        }).addTo(routeLayer);
      });
      if (routes.length) {
        const bounds = L.featureGroup(routeLayer.getLayers()).getBounds();
        if (bounds.isValid()) map.fitBounds(bounds.pad(0.18), { maxZoom: 16 });
      }
    }

    function renderHazards(items, popup) {
      hazardLayer.clearLayers();
      items.forEach((item) => {
        const marker = L.circleMarker([item.latitude, item.longitude], {
          radius: 8,
          color: "#fff",
          weight: 2,
          fillColor: "#c0392b",
          fillOpacity: 0.95,
        });
        if (popup) marker.bindPopup(popup(item));
        marker.addTo(hazardLayer);
      });
    }

    function clearRoutes() {
      routeLayer.clearLayers();
      hazardLayer.clearLayers();
    }

    return {
      leaflet: map,
      render,
      renderQuality,
      showQuality,
      renderRoutes,
      renderHazards,
      clearRoutes,
      icon,
    };
  }

  global.NSMap = { singleMarkerMap, markerMap, PILOT_CENTER, PILOT_ZOOM, tiles };
})(window);
