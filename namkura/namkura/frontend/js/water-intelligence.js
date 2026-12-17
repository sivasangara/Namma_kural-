(function () {
  const $ = (id) => document.getElementById(id);
  let waterMap;
  let mapLayer;
  let localities = [];
  let dashboardData = null;
  let gpsStatus = null;
  let lastComplaintCode = null;

  function setStatus(id, text, isError) {
    const el = $(id);
    el.textContent = text || "";
    el.classList.toggle("alert-error", Boolean(isError));
    el.classList.toggle("alert-info", Boolean(text) && !isError);
  }

  function setGpsStatus(key, params, isError) {
    gpsStatus = { key, params: params || {}, isError: Boolean(isError) };
    setStatus("waterGpsStatus", I18N.tf(key, gpsStatus.params), gpsStatus.isError);
  }

  function escapeHtml(value) {
    return NS.esc(String(value == null ? "" : value));
  }

  function displayMeasurement(value, unit) {
    if (value == null || value === "") return "—";
    const formatted = typeof value === "number" ? value.toLocaleString() : String(value);
    return unit ? `${formatted} ${unit}` : formatted;
  }

  function forecastFor(predictions, horizon) {
    return (predictions.forecasts || []).find((forecast) => forecast.horizon_days === horizon) || null;
  }

  function renderForecast(predictions) {
    const week = forecastFor(predictions, 7);
    const fortnight = forecastFor(predictions, 15);
    function risk(forecast) {
      return forecast && forecast.risk_level
        ? I18N.tOr("water.level." + String(forecast.risk_level).toLowerCase(), forecast.risk_level)
        : I18N.t("water.not_generated");
    }
    $("risk7").textContent = risk(week);
    $("risk15").textContent = risk(fortnight);
    $("riskLocality").textContent =
      (week && week.locality) || (fortnight && fortnight.locality) || I18N.t("water.not_determined");
    const confidence = week && week.confidence != null ? week.confidence : fortnight && fortnight.confidence;
    $("riskConfidence").textContent = confidence == null
      ? I18N.t("water.not_calculated")
      : `${(confidence * 100).toLocaleString(undefined, { maximumFractionDigits: 1 })}%`;
    const period = week && week.expected_period;
    $("riskPeriod").textContent = period || I18N.t("water.not_determined");
    const factors = (week && week.contributing_factors) || (fortnight && fortnight.contributing_factors) || [];
    $("riskFactors").innerHTML = factors.length
      ? factors.map((factor) => `<li>${escapeHtml(factor)}</li>`).join("")
      : `<li>${escapeHtml(I18N.t("water.not_available"))}</li>`;
  }

  function renderStorageTrend(trend) {
    const points = trend || [];
    if (points.length < 2) {
      $("consumptionTrend").className = "water-empty-state";
      $("consumptionTrend").textContent = I18N.t("water.trend_unavailable");
      return;
    }
    const values = points.map((point) => Number(point.storage_mcft));
    if (values.some((value) => !Number.isFinite(value))) {
      $("consumptionTrend").className = "water-empty-state";
      $("consumptionTrend").textContent = I18N.t("water.trend_unavailable");
      return;
    }
    const min = Math.min.apply(null, values);
    const max = Math.max.apply(null, values);
    const span = max - min || 1;
    const coordinates = values.map((value, index) => {
      const x = 20 + index * 600 / (values.length - 1);
      const y = 185 - (value - min) * 150 / span;
      return `${x},${y}`;
    }).join(" ");
    const first = escapeHtml(points[0].date);
    const last = escapeHtml(points[points.length - 1].date);
    $("consumptionTrend").className = "water-chart-wrap";
    $("consumptionTrend").innerHTML =
      `<svg class="water-chart" viewBox="0 0 640 220" role="img" aria-label="${escapeHtml(I18N.t("water.trend_chart_aria"))}" preserveAspectRatio="none">` +
      `<polyline points="${coordinates}" fill="none" stroke="#12468f" stroke-width="4" vector-effect="non-scaling-stroke" />` +
      `<text x="20" y="214">${first}</text><text x="620" y="214" text-anchor="end">${last}</text></svg>`;
  }

  function renderDashboard() {
    if (!dashboardData) return;
    const { availability, predictions, alerts, consumption, recommendations, locations } = dashboardData;
    const measurements = availability.measurements || {};
    const level = String(measurements.availability_status || "").toLowerCase();
    $("availabilityStatus").innerHTML =
      `<span class="badge badge-${level === "red" ? "red" : level === "orange" ? "orange" : "green"}">` +
      `${escapeHtml(I18N.t("water.level." + level))}</span>`;
    $("reservoirLevel").textContent = displayMeasurement(measurements.reservoir_level_percent, "%");
    $("reservoirNote").textContent = I18N.tf("water.reservoir_storage_note", {
      storage: displayMeasurement(measurements.reservoir_storage_mcft, "mcft"),
      capacity: displayMeasurement(measurements.reservoir_capacity_mcft, "mcft"),
    });
    $("groundwaterLevel").textContent = displayMeasurement(measurements.groundwater_level_meters, "m");
    $("rainfallAmount").textContent = displayMeasurement(measurements.recent_rainfall_mm, "mm");
    $("rainfallNote").textContent = I18N.t("water.latest_historical_rainfall");
    $("consumptionAmount").textContent = displayMeasurement(measurements.daily_consumption_liters, "L/day");
    $("waterReportCount").textContent = String(availability.water_complaint_count);
    $("waterDataNotice").textContent = availability.message;
    $("waterDataNotice").hidden = false;
    const locale = I18N.lang === "ta" ? "ta-IN" : "en-IN";
    $("waterUpdated").textContent = availability.last_updated_at
      ? I18N.tf("water.historical_as_of", {
        date: new Date(`${availability.last_updated_at}T00:00:00`).toLocaleDateString(locale),
      })
      : I18N.tf("water.checked_at", {
        date: new Date(availability.checked_at).toLocaleString(locale),
      });

    $("predictionMessage").textContent = predictions.available
      ? I18N.t("water.forecast_available")
      : I18N.t("water.forecast_unavailable");
    renderForecast(predictions);
    const classification = alerts.classification;
    $("alertState").innerHTML = classification
      ? `<span class="water-alert-state"><span class="badge badge-${classification.level}">${escapeHtml(I18N.t("water.level." + classification.level))}</span>${escapeHtml(I18N.tf("water.historical_alert", { date: classification.as_of }))}</span>`
      : I18N.t("water.alert_unavailable");
    renderLocalityAlerts(alerts);

    renderStorageTrend(availability.trend);
    $("recommendationNote").textContent = I18N.t("water.recommendations_note");
    $("recommendationList").innerHTML = recommendations.item_codes
      .map((key) => `<li>${escapeHtml(I18N.t(key))}</li>`).join("");

    const source = availability.source || {};
    $("waterSourceNote").innerHTML =
      `${escapeHtml(I18N.tf("water.source_note", { source: source.name || "Dataset", license: source.license || "" }))} ` +
      (source.url ? `<a href="${escapeHtml(source.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(I18N.t("water.view_source"))}</a>` : "");

    const reservoirNames = {
      POONDI: "Poondi",
      CHOLAVARAM: "Cholavaram",
      REDHILLS: "Red Hills",
      CHEMBARAMBAKKAM: "Chembarambakkam",
    };
    $("reservoirBreakdown").innerHTML = Object.entries(measurements.reservoirs || {}).map(([key, item]) =>
      `<div><strong>${escapeHtml(reservoirNames[key] || key)}</strong>` +
      `<span>${escapeHtml(displayMeasurement(item.storage_mcft, "mcft"))}</span>` +
      `<span class="small muted">${escapeHtml(I18N.tf("water.reservoir_rainfall", { rainfall: displayMeasurement(item.rainfall_mm, "mm") }))}</span></div>`
    ).join("");

    localities = (locations.localities || []).map((item) => item.locality).filter(Boolean);
    ["waterLocality", "waterLocalityFilter"].forEach((id) => {
      const select = $(id);
      const previous = select.value;
      const prompt = I18N.t(id === "waterLocality" ? "water.select_locality" : "water.all_areas");
      select.innerHTML = `<option value="">${escapeHtml(prompt)}</option>` +
        localities.map((name) => `<option value="${escapeHtml(name)}">${escapeHtml(name)}</option>`).join("");
      if (localities.includes(previous)) select.value = previous;
    });
  }

  function renderReportSuccess() {
    if (!lastComplaintCode) return;
    const success = $("waterReportSuccess");
    success.textContent = I18N.tf("water.report_success", { code: lastComplaintCode });
    const trackLink = document.createElement("a");
    trackLink.href = `track.html?code=${encodeURIComponent(lastComplaintCode)}`;
    trackLink.textContent = I18N.t("water.track_report");
    success.append(" ", trackLink);
    success.hidden = false;
  }

  function initializeMap() {
    waterMap = L.map("waterMap").setView([12.916, 80.221], 12);
    L.tileLayer((API.base || "") + "/api/tiles/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    }).addTo(waterMap);
    mapLayer = L.layerGroup().addTo(waterMap);
  }

  function renderLocalityAlerts(payload) {
    const host = $("localityAlerts");
    if (!payload.alerts.length) {
      host.textContent = I18N.t("water.no_reports");
      return;
    }
    host.innerHTML = `<strong>${escapeHtml(I18N.t("water.reports_by_locality"))}</strong><ul>` +
      payload.alerts.map((item) =>
        `<li>${escapeHtml(I18N.tf("water.locality_report_count", {
          locality: item.locality,
          count: item.active_report_count,
        }))}</li>`
      ).join("") + "</ul>";
  }

  function renderMap(reports) {
    mapLayer.clearLayers();
    const points = [];
    reports.forEach((report) => {
      const marker = L.circleMarker([report.latitude, report.longitude], {
        radius: 8, color: "#fff", weight: 2, fillColor: "#12468f", fillOpacity: 0.9,
      });
      marker.bindPopup(
        `<strong>${escapeHtml(report.complaint_code)}</strong><br>` +
        `${escapeHtml(report.locality || "Locality not provided")}<br>` +
        `${escapeHtml(report.status)} · ${escapeHtml(report.severity)}<br>` +
        `<a href="track.html?code=${encodeURIComponent(report.complaint_code)}">${escapeHtml(I18N.t("water.track_report"))}</a>`
      );
      marker.addTo(mapLayer);
      points.push([report.latitude, report.longitude]);
    });
    if (points.length) waterMap.fitBounds(L.latLngBounds(points).pad(0.2), { maxZoom: 15 });
    $("waterMapStatus").textContent = reports.length
      ? I18N.tf("water.map_count", { count: reports.length })
      : I18N.t("water.no_map_reports");
    requestAnimationFrame(() => waterMap.invalidateSize());
  }

  async function loadMap() {
    try {
      const data = await API.waterReports($("waterLocalityFilter").value || "");
      renderMap(data.reports);
    } catch (error) {
      $("waterMapStatus").textContent = error.message || I18N.t("water.map_error");
    }
  }

  async function loadDashboard() {
    const outcomes = await Promise.allSettled([
      API.waterAvailability(),
      API.waterPredictions(),
      API.waterAlerts(),
      API.waterConsumption(),
      API.waterRecommendations(),
      API.localities(),
    ]);
    const failed = outcomes.find((item) => item.status === "rejected");
    if (failed) throw failed.reason;

    const [availability, predictions, alerts, consumption, recommendations, locations] =
      outcomes.map((item) => item.value);
    dashboardData = { availability, predictions, alerts, consumption, recommendations, locations };
    renderDashboard();
    $("waterLoadStatus").hidden = true;
    await loadMap();
  }

  async function useGps() {
    if (!navigator.geolocation) {
      setGpsStatus("water.gps_unsupported", null, true);
      return;
    }
    setGpsStatus("water.gps_loading", null, false);
    navigator.geolocation.getCurrentPosition(async (position) => {
      const { latitude, longitude } = position.coords;
      $("waterLatitude").value = latitude.toFixed(6);
      $("waterLongitude").value = longitude.toFixed(6);
      try {
        const address = await API.reverseGeocode(latitude, longitude);
        const match = localities.find((name) => name.toLowerCase() === String(address.locality || "").toLowerCase());
        if (match) $("waterLocality").value = match;
        setGpsStatus(address.locality ? "water.gps_set_locality" : "water.gps_select_locality",
          address.locality ? { locality: address.locality } : null, false);
      } catch (error) {
        setGpsStatus("water.gps_select_locality", null, false);
      }
    }, (error) => {
      const key = error.code === 1 ? "water.gps_denied" : "water.gps_error";
      setGpsStatus(key, null, true);
    }, { enableHighAccuracy: true, timeout: 12000, maximumAge: 60000 });
  }

  async function submitReport(event) {
    event.preventDefault();
    const button = $("waterSubmitButton");
    const file = $("waterPhoto").files[0];
    if (file && !["image/jpeg", "image/png", "image/webp", "image/gif"].includes(file.type)) {
      setStatus("waterSubmitStatus", I18N.t("water.photo_type_error"), true);
      return;
    }
    button.disabled = true;
    setStatus("waterSubmitStatus", I18N.t("water.submitting"), false);
    try {
      let imageUrl = null;
      if (file) {
        const formData = new FormData();
        formData.append("file", file);
        const uploaded = await API.uploadImage(formData);
        imageUrl = uploaded.image_url;
      }
      const locality = $("waterLocality").value;
      const issueLabel = $("waterIssueType").selectedOptions[0].textContent;
      const description = `${issueLabel}: ${$("waterDescription").value.trim()}`;
      const payload = {
        name: $("waterReporterName").value.trim(),
        mobile: $("waterReporterMobile").value.trim(),
        category: "Water",
        description,
        severity: "Medium",
        latitude: Number($("waterLatitude").value),
        longitude: Number($("waterLongitude").value),
        locality,
        district: "Chennai",
        image_url: imageUrl,
      };
      const result = await API.createComplaint(payload);
      const complaint = result.complaint;
      lastComplaintCode = complaint.complaint_code;
      renderReportSuccess();
      $("waterReportForm").reset();
      setStatus("waterSubmitStatus", "", false);
      await loadDashboard();
    } catch (error) {
      setStatus("waterSubmitStatus", error.message || I18N.t("water.submit_error"), true);
    } finally {
      button.disabled = false;
    }
  }

  function enableVoiceInput() {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) return;
    const button = $("waterVoiceButton");
    button.hidden = false;
    button.addEventListener("click", () => {
      const recognition = new SpeechRecognition();
      recognition.lang = I18N.lang === "ta" ? "ta-IN" : "en-IN";
      recognition.onresult = (event) => {
        const transcript = event.results[0][0].transcript;
        $("waterDescription").value =
          ($("waterDescription").value.trim() + " " + transcript).trim().slice(0, 1000);
      };
      recognition.onerror = () => setStatus("waterSubmitStatus", I18N.t("water.voice_error"), true);
      recognition.start();
    });
  }

  function init() {
    initializeMap();
    $("waterGpsButton").addEventListener("click", useGps);
    $("waterReportForm").addEventListener("submit", submitReport);
    $("waterLocalityFilter").addEventListener("change", loadMap);
    document.addEventListener("ns:rerender", () => {
      renderDashboard();
      renderReportSuccess();
      if (gpsStatus) setStatus("waterGpsStatus", I18N.tf(gpsStatus.key, gpsStatus.params || {}), gpsStatus.isError);
      loadMap();
    });
    enableVoiceInput();
    loadDashboard().catch((error) => {
      $("waterLoadStatus").hidden = true;
      $("waterError").textContent = error.message || I18N.t("water.load_error");
      $("waterError").hidden = false;
      $("waterMapStatus").textContent = I18N.t("water.map_error");
    });
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
