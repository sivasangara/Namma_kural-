/* Route options are supplied by OSRM; hazards come only from Namma Kural
   reports and are guidance, not confirmation of current road conditions. */
(function (global) {
  const $ = (id) => document.getElementById(id);
  let map;
  let selectedOrigin = null;
  let selectedHazardPoint = null;
  let pickingHazard = false;
  let lastRoutes = [];
  let routeHazards = [];
  let recommendedIndex = -1;
  let resolvedEndpoints = null;
  let hazardSubmitted = false;

  function t(key, fallback) {
    return I18N.tOr(key, fallback || key);
  }

  function labelForHazard(item) {
    const communityTypes = {
      traffic: "route.type.traffic",
      roadblock: "route.type.roadblock",
      waterlogging: "route.type.waterlogging",
      road_damage: "route.type.road_damage",
      other: "route.type.other",
    };
    if (item.source === "community" && communityTypes[item.kind]) {
      return t(communityTypes[item.kind], item.kind);
    }
    const issueKeys = {
      Pothole: "issue.pothole",
      "Road Crack": "issue.road_crack",
      "Damaged Road": "issue.damaged_road",
      Waterlogging: "issue.waterlogging",
      "Fallen Tree": "issue.fallen_tree",
      Roadblock: "route.type.roadblock",
      "Traffic / crowd": "route.type.traffic",
    };
    return t(issueKeys[item.kind] || "issue.other", item.kind);
  }

  function pointSegmentDistanceMeters(point, start, end) {
    const latitude = point[1] * Math.PI / 180;
    const scaleX = 111320 * Math.cos(latitude);
    const scaleY = 110574;
    const px = point[0] * scaleX;
    const py = point[1] * scaleY;
    const ax = start[0] * scaleX;
    const ay = start[1] * scaleY;
    const bx = end[0] * scaleX;
    const by = end[1] * scaleY;
    const dx = bx - ax;
    const dy = by - ay;
    const lengthSquared = dx * dx + dy * dy;
    const fraction = lengthSquared
      ? Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / lengthSquared))
      : 0;
    return Math.hypot(px - (ax + fraction * dx), py - (ay + fraction * dy));
  }

  function distanceToRouteMeters(hazard, coordinates) {
    const point = [hazard.longitude, hazard.latitude];
    let minimum = Infinity;
    for (let index = 1; index < coordinates.length; index += 1) {
      minimum = Math.min(
        minimum,
        pointSegmentDistanceMeters(point, coordinates[index - 1], coordinates[index])
      );
    }
    if (coordinates.length === 1) {
      minimum = pointSegmentDistanceMeters(point, coordinates[0], coordinates[0]);
    }
    return minimum;
  }

  function formatDistance(meters) {
    return meters >= 1000
      ? `${(meters / 1000).toFixed(1)} ${t("route.km", "km")}`
      : `${Math.round(meters)} ${t("route.m", "m")}`;
  }

  function formatDuration(seconds) {
    const minutes = Math.max(1, Math.round(seconds / 60));
    const hours = Math.floor(minutes / 60);
    const remaining = minutes % 60;
    if (hours) return `${hours} ${t("route.hours", "h")} ${remaining} ${t("route.minutes", "min")}`;
    return `${minutes} ${t("route.minutes", "min")}`;
  }

  function routePopup(item) {
    const date = NS.fmtDate(item.created_at);
    const source = item.source === "complaint"
      ? t("route.complaint_source", "Complaint")
      : item.source === "rapid_report"
        ? t("route.rapid_source", "Road obstruction report")
        : t("route.community_source", "Community pointer");
    const verification = item.verified
      ? t("route.authority_recorded", "Authority status recorded")
      : t("route.unverified", "Unverified report");
    return `<strong>${NS.esc(labelForHazard(item))}</strong><br/>
      ${NS.esc(source)} · ${NS.esc(verification)}<br/>
      <span class="small">${NS.esc(date)}${item.locality ? ` · ${NS.esc(item.locality)}` : ""}</span>`;
  }

  function classifyRoutes(routes) {
    const radiusMeters = 75;
    const withHazards = routes.map((route) => {
      const indices = [];
      routeHazards.forEach((hazard, hazardIndex) => {
        if (distanceToRouteMeters(hazard, route.geometry.coordinates) <= radiusMeters) {
          indices.push(hazardIndex);
        }
      });
      return { ...route, hazardIndices: indices };
    });
    recommendedIndex = withHazards.reduce((bestIndex, route, index) => {
      if (bestIndex < 0) return index;
      const best = withHazards[bestIndex];
      return route.hazardIndices.length < best.hazardIndices.length ||
        (route.hazardIndices.length === best.hazardIndices.length &&
          route.duration < best.duration)
        ? index
        : bestIndex;
    }, -1);
    return withHazards;
  }

  function renderHazardWarnings(routes) {
    const relevant = new Set();
    routes.forEach((route) => route.hazardIndices.forEach((index) => relevant.add(index)));
    const matching = [...relevant].map((index) => routeHazards[index]);
    map.renderHazards(matching, routePopup);
    if (!matching.length) {
      $("routeHazards").innerHTML =
        `<p class="small muted">${NS.esc(t("route.no_hazards", "No matching reports near these route options."))}</p>`;
      return;
    }
    const rows = matching.slice(0, 8).map((item) => {
      const date = NS.fmtDate(item.created_at);
      return `<li>${NS.esc(labelForHazard(item))} <span class="muted">(${NS.esc(date)})</span></li>`;
    }).join("");
    const more = matching.length > 8
      ? `<p class="small muted">${NS.esc(I18N.tf("route.more_hazards", { count: matching.length - 8 }))}</p>`
      : "";
    $("routeHazards").innerHTML =
      `<strong class="small">${NS.esc(I18N.tf("route.hazard_count", { count: matching.length }))}</strong>
       <ol class="small" style="padding-left:20px">${rows}</ol>${more}`;
  }

  function renderRoutes(routes) {
    const classified = classifyRoutes(routes);
    map.renderRoutes(classified, recommendedIndex);
    renderHazardWarnings(classified);
    $("routeResults").innerHTML = classified.map((route, index) => {
      const recommendation = index === recommendedIndex
        ? `<strong style="color:#12805c">${NS.esc(t("route.recommended", "Fewest reported hazards"))}</strong><br/>`
        : "";
      return `<article class="card" style="padding:8px;margin:6px 0">
        ${recommendation}<strong>${NS.esc(I18N.tf("route.option", { number: index + 1 }))}</strong><br/>
        <span class="small">${NS.esc(formatDistance(route.distance))} · ${NS.esc(formatDuration(route.duration))}</span><br/>
        <span class="small">${NS.esc(I18N.tf("route.hazard_count", { count: route.hazardIndices.length }))}</span>
      </article>`;
    }).join("");
  }

  async function geocode(query) {
    const results = await API.searchLocation(query.trim());
    if (!results.length) throw new Error(t("route.place_not_found", "No matching place was found."));
    return results[0];
  }

  function validPoint(point) {
    return point && Number.isFinite(point.latitude) && Number.isFinite(point.longitude);
  }

  async function fetchHazards() {
    routeHazards = await API.routeHazards();
    return routeHazards;
  }

  async function findRoutes(event) {
    event.preventDefault();
    const button = $("findRoutes");
    button.disabled = true;
    $("routeResults").replaceChildren();
    $("routeHazards").replaceChildren();
    map.clearRoutes();
    $("routeStatus").textContent = t("route.searching", "Finding places and route options…");
    try {
      const origin = validPoint(selectedOrigin)
        ? selectedOrigin
        : await geocode($("routeOrigin").value);
      const destination = await geocode($("routeDestination").value);
      const places = encodeURIComponent(
        `${origin.longitude},${origin.latitude};${destination.longitude},${destination.latitude}`
      );
      const url = `https://router.project-osrm.org/route/v1/driving/${places}?alternatives=true&overview=full&geometries=geojson&steps=false`;
      let response;
      try {
        response = await fetch(url, { headers: { Accept: "application/json" } });
      } catch {
        throw new Error("route_service_unavailable");
      }
      if (!response.ok) throw new Error("route_service_unavailable");
      const result = await response.json();
      if (result.code !== "Ok" || !Array.isArray(result.routes) || !result.routes.length) {
        throw new Error("route_not_found");
      }
      await fetchHazards();
      lastRoutes = result.routes.filter((route) =>
        route.geometry && Array.isArray(route.geometry.coordinates) &&
        route.geometry.coordinates.length > 1 &&
        Number.isFinite(route.distance) && Number.isFinite(route.duration)
      );
      if (!lastRoutes.length) throw new Error("route_not_found");
      renderRoutes(lastRoutes);
      resolvedEndpoints = {
        start: origin.label || $("routeOrigin").value,
        destination: destination.label || $("routeDestination").value,
      };
      $("routeStatus").textContent = I18N.tf("route.endpoints", resolvedEndpoints);
    } catch (error) {
      map.clearRoutes();
      lastRoutes = [];
      resolvedEndpoints = null;
      $("routeStatus").textContent = error.message === "route_not_found"
        ? t("route.not_found", "No driving route was returned for these places.")
        : error.message === "route_service_unavailable"
          ? t("route.service_error", "The routing service is unavailable. Try again later.")
          : error.code === "location_search_unavailable" ||
            error.code === "location_search_disabled"
            ? t("route.geocode_error", "Place search is unavailable. Try again later.")
            : error.message || t("route.service_error", "The routing service is unavailable.");
    } finally {
      button.disabled = false;
    }
  }

  function useCurrentLocation() {
    if (!navigator.geolocation) {
      $("routeStatus").textContent = t("route.gps_unavailable", "Location is unavailable on this device.");
      return;
    }
    $("routeStatus").textContent = t("route.gps_waiting", "Requesting your location…");
    navigator.geolocation.getCurrentPosition(
      (position) => {
        selectedOrigin = {
          latitude: position.coords.latitude,
          longitude: position.coords.longitude,
          label: t("route.current_location", "Current location"),
        };
        $("routeOrigin").value = selectedOrigin.label;
        $("routeStatus").textContent = t("route.gps_ready", "Starting point set to your current location.");
      },
      () => {
        selectedOrigin = null;
        $("routeStatus").textContent = t("route.gps_error", "Could not read your location. Enter a place name instead.");
      },
      { enableHighAccuracy: true, timeout: 10000, maximumAge: 60000 }
    );
  }

  function chooseHazardPoint(event) {
    event.preventDefault();
    pickingHazard = true;
    selectedHazardPoint = null;
    $("submitHazard").disabled = true;
    $("hazardPointStatus").textContent = t("route.click_map", "Click the map to place the hazard pointer.");
  }

  function saveHazardPoint(event) {
    if (!pickingHazard) return;
    selectedHazardPoint = event.latlng;
    pickingHazard = false;
    $("hazardPointStatus").textContent = I18N.tf("route.point_selected", {
      latitude: selectedHazardPoint.lat.toFixed(5),
      longitude: selectedHazardPoint.lng.toFixed(5),
    });
    $("submitHazard").disabled = false;
  }

  async function submitHazard() {
    if (!selectedHazardPoint) return;
    const button = $("submitHazard");
    button.disabled = true;
    $("hazardSubmitStatus").textContent = t("route.submitting", "Submitting pointer…");
    try {
      await API.createRouteHazard({
        hazard_type: $("routeHazardType").value,
        latitude: selectedHazardPoint.lat,
        longitude: selectedHazardPoint.lng,
      });
      selectedHazardPoint = null;
      $("hazardPointStatus").textContent = "";
      $("hazardSubmitStatus").textContent = t("route.submitted", "Pointer submitted. It is unverified and will expire in 12 hours.");
      hazardSubmitted = true;
      if (lastRoutes.length) {
        await fetchHazards();
        renderRoutes(lastRoutes);
      }
    } catch (error) {
      $("hazardSubmitStatus").textContent = error.message || t("route.submit_error", "Could not submit the pointer.");
    } finally {
      button.disabled = !selectedHazardPoint;
    }
  }

  function init(mapInstance) {
    if (map) return;
    map = mapInstance;
    $("routeForm").addEventListener("submit", findRoutes);
    $("useCurrentLocation").addEventListener("click", useCurrentLocation);
    $("pickHazardLocation").addEventListener("click", chooseHazardPoint);
    $("submitHazard").addEventListener("click", submitHazard);
    $("routeOrigin").addEventListener("input", () => { selectedOrigin = null; });
    map.leaflet.on("click", saveHazardPoint);
    document.addEventListener("ns:rerender", () => {
      if (lastRoutes.length) renderRoutes(lastRoutes);
      if (resolvedEndpoints) {
        $("routeStatus").textContent = I18N.tf("route.endpoints", resolvedEndpoints);
      }
      if (hazardSubmitted) {
        $("hazardSubmitStatus").textContent = t("route.submitted");
      }
    });
  }

  global.RoutePlanner = { init };
})(window);
