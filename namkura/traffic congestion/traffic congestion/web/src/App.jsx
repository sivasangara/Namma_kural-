import React, { useCallback, useEffect, useMemo, useState } from "react";
import ChennaiMap from "./components/ChennaiMap";
import ForecastChart from "./components/ForecastChart";
import RouteCards from "./components/RouteCards";
import { createTranslator, formatHourLabel } from "./i18n";

const API_BASE =
  import.meta.env.VITE_API_BASE || (import.meta.env.PROD ? "/api/traffic" : "/api");

function getInitialLang() {
  if (typeof window !== "undefined" && window.I18N?.lang) return window.I18N.lang;
  const saved = localStorage.getItem("ns_lang") || localStorage.getItem("ctp_lang");
  return saved === "ta" || saved === "en" ? saved : "en";
}

function getInitialTheme() {
  const saved = localStorage.getItem("ctp_theme");
  if (saved === "dark" || saved === "light") return saved;
  if (typeof window !== "undefined" && window.matchMedia) {
    return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }
  return "light";
}

export default function App() {
  const [lang, setLang] = useState(getInitialLang);
  const [theme, setTheme] = useState(getInitialTheme);

  const [places, setPlaces] = useState([]);
  const [boundaryGeojson, setBoundaryGeojson] = useState(null);
  const [corridorsGeojson, setCorridorsGeojson] = useState(null);

  const [originId, setOriginId] = useState("tambaram");
  const [destinationId, setDestinationId] = useState("egmore");
  const [departureHour, setDepartureHour] = useState(9);
  const [isWeekend, setIsWeekend] = useState(false);
  const [isRaining, setIsRaining] = useState(false);
  const [isFestival, setIsFestival] = useState(false);

  const [segmentPredictions, setSegmentPredictions] = useState([]);
  const [routeData, setRouteData] = useState(null);
  const [forecastData, setForecastData] = useState(null);
  const [loadingRoute, setLoadingRoute] = useState(false);
  const [errorMsg, setErrorMsg] = useState("");

  const t = useMemo(() => createTranslator(lang), [lang]);

  useEffect(() => {
    localStorage.setItem("ctp_lang", lang);
  }, [lang]);

  useEffect(() => {
    localStorage.setItem("ctp_theme", theme);
  }, [theme]);

  useEffect(() => {
    const syncLanguage = (event) => {
      if (event.detail?.lang === "en" || event.detail?.lang === "ta") {
        setLang(event.detail.lang);
      }
    };
    document.addEventListener("ns:langchange", syncLanguage);
    return () => document.removeEventListener("ns:langchange", syncLanguage);
  }, []);

  // Load places + Chennai District boundary + corridor geometries once
  useEffect(() => {
    let active = true;
    fetch(`${API_BASE}/places`)
      .then((res) => {
        if (!res.ok) throw new Error("Failed to fetch places");
        return res.json();
      })
      .then((data) => {
        if (!active) return;
        setPlaces(data.places || []);
        setBoundaryGeojson(data.boundary_geojson || null);
        setCorridorsGeojson(data.corridors_geojson || null);
      })
      .catch(() => {
        if (active) setErrorMsg("apiError");
      });
    return () => {
      active = false;
    };
  }, []);

  const rainIntensity = isRaining ? 12.0 : 0.0;

  // Fetch /predict + /route when trip or hour changes
  useEffect(() => {
    if (originId === destinationId) {
      setErrorMsg("sameOriginDestError");
      return;
    }
    setErrorMsg("");
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      setLoadingRoute(true);
      try {
        const [predRes, routeRes] = await Promise.all([
          fetch(`${API_BASE}/predict`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            signal: controller.signal,
            body: JSON.stringify({
              hour: departureHour,
              is_weekend: isWeekend,
              rain_intensity: rainIntensity,
              is_holiday_festival: isFestival,
              month: 12,
              horizon_hours: 1,
            }),
          }),
          fetch(`${API_BASE}/route`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            signal: controller.signal,
            body: JSON.stringify({
              origin_id: originId,
              destination_id: destinationId,
              departure_hour: departureHour,
              is_weekend: isWeekend,
              rain_intensity: rainIntensity,
              is_holiday_festival: isFestival,
              month: 12,
            }),
          }),
        ]);
        if (!predRes.ok || !routeRes.ok) throw new Error("API error");
        const predJson = await predRes.json();
        const routeJson = await routeRes.json();
        setSegmentPredictions(predJson.forecasts?.[0]?.segments || []);
        setRouteData(routeJson);
      } catch (err) {
        if (err.name !== "AbortError") {
          setErrorMsg("apiError");
        }
      } finally {
        setLoadingRoute(false);
      }
    }, 110);

    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [originId, destinationId, departureHour, isWeekend, rainIntensity, isFestival]);

  // Fetch 24h forecast when OD or day/weather/festival conditions change
  useEffect(() => {
    if (originId === destinationId) return;
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const res = await fetch(`${API_BASE}/forecast`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          signal: controller.signal,
          body: JSON.stringify({
            origin_id: originId,
            destination_id: destinationId,
            start_hour: 0,
            is_weekend: isWeekend,
            rain_intensity: rainIntensity,
            is_holiday_festival: isFestival,
            month: 12,
          }),
        });
        if (!res.ok) throw new Error("Forecast error");
        const json = await res.json();
        setForecastData(json);
      } catch (err) {
        if (err.name !== "AbortError") {
          setErrorMsg("apiError");
        }
      }
    }, 140);

    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [originId, destinationId, isWeekend, rainIntensity, isFestival]);

  const handleUseCurrentTime = useCallback(() => {
    const now = new Date();
    const h = now.getHours();
    const day = now.getDay();
    setDepartureHour(h);
    setIsWeekend(day === 0 || day === 6);
  }, []);

  const handleSwapPlaces = useCallback(() => {
    setOriginId(destinationId);
    setDestinationId(originId);
  }, [originId, destinationId]);

  const peakStatusKey = useMemo(() => {
    if (departureHour >= 8 && departureHour <= 11) return "peakMorning";
    if (departureHour >= 17 && departureHour <= 20) return "peakEvening";
    return "offPeak";
  }, [departureHour]);

  return (
    <div className="app-shell traffic-pulse" data-theme={theme} lang={lang}>
      <a href="#main-content" className="skip-link">
        {t("skipToMain")}
      </a>

      <header className="app-header">
        <div className="brand-block">
          <div className="brand-title-row">
            <span className="pulse-dot" aria-hidden="true" />
            <h1 className="app-title">{t("appTitle")}</h1>
            <span className="simulated-pill" title={t("simulatedNotice")}>
              {t("simulatedBadge")}
            </span>
          </div>
          <p className="app-subtitle">{t("appSubtitle")}</p>
        </div>

        <div className="header-actions">
          <button
            type="button"
            id="lang-toggle-btn"
            className="header-btn"
            onClick={() => {
              const nextLang = lang === "en" ? "ta" : "en";
              if (window.I18N?.setLang) window.I18N.setLang(nextLang);
              else setLang(nextLang);
            }}
            aria-label={t("languageAria")}
          >
            <span aria-hidden="true">🌐</span>
            <span>{t("languageToggle")}</span>
          </button>

          <button
            type="button"
            id="theme-toggle-btn"
            className="header-btn"
            onClick={() => setTheme((prev) => (prev === "dark" ? "light" : "dark"))}
            aria-label={theme === "dark" ? t("themeToggleToLight") : t("themeToggleToDark")}
          >
            <span aria-hidden="true">{theme === "dark" ? "☀️" : "🌙"}</span>
            <span>{theme === "dark" ? t("themeLight") : t("themeDark")}</span>
          </button>
        </div>
      </header>

      <div className="simulated-banner" role="note">
        <span aria-hidden="true">ℹ️</span>
        <span>{t("simulatedNotice")}</span>
      </div>

      <main id="main-content" className="main-layout">
        <aside className="controls-column">
          <section className="card controls-card" aria-labelledby="controls-heading">
            <h2 id="controls-heading" className="section-title">
              {t("controlsTitle")}
            </h2>

            <div className="od-grid">
              <div className="field-group">
                <label htmlFor="origin-select" className="field-label">
                  {t("originLabel")}
                </label>
                <select
                  id="origin-select"
                  className="select-input"
                  value={originId}
                  onChange={(e) => setOriginId(e.target.value)}
                >
                  {places.map((p) => (
                    <option key={p.id} value={p.id}>
                      {t(`places.${p.id}`)}
                    </option>
                  ))}
                </select>
              </div>

              <button
                type="button"
                id="swap-places-btn"
                className="swap-btn"
                onClick={handleSwapPlaces}
                aria-label={t("swapPlaces")}
                title={t("swapPlaces")}
              >
                ⇅
              </button>

              <div className="field-group">
                <label htmlFor="destination-select" className="field-label">
                  {t("destinationLabel")}
                </label>
                <select
                  id="destination-select"
                  className="select-input"
                  value={destinationId}
                  onChange={(e) => setDestinationId(e.target.value)}
                >
                  {places.map((p) => (
                    <option key={p.id} value={p.id}>
                      {t(`places.${p.id}`)}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="field-group">
              <div className="slider-header">
                <label htmlFor="departure-hour-slider" className="field-label">
                  {t("departureHourLabel")}:{" "}
                  <strong className="hour-readout">{formatHourLabel(departureHour, lang)}</strong>
                </label>
                <span className={`peak-chip ${peakStatusKey !== "offPeak" ? "peak-active" : ""}`}>
                  {t(peakStatusKey)}
                </span>
              </div>

              <input
                id="departure-hour-slider"
                type="range"
                min={0}
                max={23}
                step={1}
                value={departureHour}
                onChange={(e) => setDepartureHour(Number(e.target.value))}
                className="range-slider"
                aria-valuetext={formatHourLabel(departureHour, lang)}
              />

              <div className="slider-ticks" aria-hidden="true">
                <span>00:00</span>
                <span>06:00</span>
                <span>12:00</span>
                <span>18:00</span>
                <span>23:00</span>
              </div>

              <button
                type="button"
                id="use-current-time-btn"
                className="secondary-btn"
                onClick={handleUseCurrentTime}
              >
                ⏱ {t("useCurrentTime")}
              </button>
            </div>

            <div className="toggles-grid">
              <div className="field-group">
                <span className="field-label">{t("dayTypeLabel")}</span>
                <div className="segmented-control" role="group" aria-label={t("dayTypeLabel")}>
                  <button
                    type="button"
                    id="weekday-btn"
                    className={`seg-btn ${!isWeekend ? "active" : ""}`}
                    aria-pressed={!isWeekend}
                    onClick={() => setIsWeekend(false)}
                  >
                    {t("weekday")}
                  </button>
                  <button
                    type="button"
                    id="weekend-btn"
                    className={`seg-btn ${isWeekend ? "active" : ""}`}
                    aria-pressed={isWeekend}
                    onClick={() => setIsWeekend(true)}
                  >
                    {t("weekend")}
                  </button>
                </div>
              </div>

              <div className="field-group">
                <span className="field-label">{t("weatherLabel")}</span>
                <div className="segmented-control" role="group" aria-label={t("weatherLabel")}>
                  <button
                    type="button"
                    id="dry-weather-btn"
                    className={`seg-btn ${!isRaining ? "active" : ""}`}
                    aria-pressed={!isRaining}
                    onClick={() => setIsRaining(false)}
                  >
                    ☀️ {t("clearWeather")}
                  </button>
                  <button
                    type="button"
                    id="rain-toggle-btn"
                    className={`seg-btn ${isRaining ? "active" : ""}`}
                    aria-pressed={isRaining}
                    onClick={() => setIsRaining(true)}
                  >
                    🌧️ {t("monsoonRain")}
                  </button>
                </div>
              </div>

              <div className="field-group">
                <span className="field-label">{t("festivalToggleLabel")}</span>
                <div className="segmented-control" role="group" aria-label={t("festivalToggleLabel")}>
                  <button
                    type="button"
                    className={`seg-btn ${!isFestival ? "active" : ""}`}
                    aria-pressed={!isFestival}
                    onClick={() => setIsFestival(false)}
                  >
                    {t("normalDay")}
                  </button>
                  <button
                    type="button"
                    className={`seg-btn ${isFestival ? "active" : ""}`}
                    aria-pressed={isFestival}
                    onClick={() => setIsFestival(true)}
                  >
                    🎉 {t("festivalDay")}
                  </button>
                </div>
              </div>
            </div>

            {errorMsg && (
              <div className="error-box" role="alert">
                {t(errorMsg)}
              </div>
            )}
            {loadingRoute && (
              <div className="loading-line" aria-live="polite">
                {t("loadingRoutes")}
              </div>
            )}
          </section>

          <RouteCards routeData={routeData} lang={lang} t={t} />
        </aside>

        <section className="visuals-column">
          <div className="card map-card">
            <div className="card-header-row">
              <h2 className="section-title">{t("mapTitle")}</h2>
              <span className="muted-sub">{t("mapScopeNote")}</span>
            </div>
            <ChennaiMap
              theme={theme}
              lang={lang}
              t={t}
              boundaryGeojson={boundaryGeojson}
              corridorsGeojson={corridorsGeojson}
              segmentPredictions={segmentPredictions}
              routeData={routeData}
            />
          </div>

          <ForecastChart
            forecastData={forecastData}
            selectedHour={departureHour}
            onSelectHour={setDepartureHour}
            lang={lang}
            t={t}
          />
        </section>
      </main>
    </div>
  );
}
