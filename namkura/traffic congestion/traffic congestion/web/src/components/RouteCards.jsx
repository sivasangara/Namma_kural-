import React from "react";

function RouteCard({ title, route, isPrimary, diffMin, lang, t }) {
  if (!route) return null;
  const roads = lang === "ta" && route.main_roads_ta?.length ? route.main_roads_ta : route.main_roads;

  return (
    <article
      className={`route-card ${isPrimary ? "route-card-primary" : "route-card-alt"}`}
      aria-label={title}
    >
      <div className="route-card-head">
        <div className="route-title-wrap">
          <span className={`route-dot ${isPrimary ? "dot-fastest" : "dot-alt"}`} aria-hidden="true" />
          <h3 className="route-card-title">{title}</h3>
        </div>
        <span className={`congestion-badge badge-${route.avg_congestion}`}>
          {t(`congestion.${route.avg_congestion}`)}
        </span>
      </div>

      <div className="route-metrics-grid">
        <div className="metric-box">
          <span className="metric-label">{t("travelTime")}</span>
          <strong className="metric-value">
            {route.travel_time_min} <small>{t("minutesUnit")}</small>
          </strong>
          {!isPrimary && diffMin > 0 && (
            <span className="metric-delta">{t("slowerBy", { mins: diffMin.toFixed(1) })}</span>
          )}
        </div>
        <div className="metric-box">
          <span className="metric-label">{t("distance")}</span>
          <strong className="metric-value">
            {route.distance_km} <small>{t("kmUnit")}</small>
          </strong>
        </div>
        <div className="metric-box">
          <span className="metric-label">{t("avgSpeed")}</span>
          <strong className="metric-value">
            {route.avg_speed_kmh} <small>{t("kmhUnit")}</small>
          </strong>
        </div>
      </div>

      <div className="main-roads-row">
        <span className="metric-label">{t("mainRoads")}:</span>
        <div className="roads-chips">
          {(roads || []).map((road, i) => (
            <span key={`${road}-${i}`} className="road-chip">
              {road}
            </span>
          ))}
        </div>
      </div>
    </article>
  );
}

export default function RouteCards({ routeData, lang, t }) {
  if (!routeData) return null;
  const { fastest_route: fast, alternative_route: alt } = routeData;
  const diffMin = alt && fast ? Math.max(0, alt.travel_time_min - fast.travel_time_min) : 0;

  return (
    <section className="routes-section" aria-labelledby="routes-heading">
      <h2 id="routes-heading" className="section-title">
        {t("routesTitle")}
      </h2>
      <div className="routes-grid">
        <RouteCard
          title={t("fastestRouteTitle")}
          route={fast}
          isPrimary={true}
          diffMin={0}
          lang={lang}
          t={t}
        />
        <RouteCard
          title={t("alternativeRouteTitle")}
          route={alt}
          isPrimary={false}
          diffMin={diffMin}
          lang={lang}
          t={t}
        />
      </div>
    </section>
  );
}
