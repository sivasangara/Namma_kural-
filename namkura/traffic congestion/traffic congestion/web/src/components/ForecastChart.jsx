import React from "react";
import { formatHourLabel } from "../i18n";

export default function ForecastChart({
  forecastData,
  selectedHour,
  onSelectHour,
  lang,
  t,
}) {
  if (!forecastData || !Array.isArray(forecastData.hourly_forecast)) {
    return null;
  }

  // Sort chronologically by hour 0..23 for intuitive day view
  const items = [...forecastData.hourly_forecast].sort((a, b) => a.hour - b.hour);
  const maxMin = Math.max(...items.map((d) => d.travel_time_min), 10);
  const minMin = Math.min(...items.map((d) => d.travel_time_min), 0);
  const bestHour = forecastData.best_departure_hour;
  const worstHour = forecastData.worst_departure_hour;

  const width = 720;
  const height = 220;
  const padLeft = 42;
  const padRight = 16;
  const padTop = 28;
  const padBottom = 34;
  const plotW = width - padLeft - padRight;
  const plotH = height - padTop - padBottom;
  const barStep = plotW / items.length;
  const barW = Math.max(12, barStep - 6);

  const barColor = (item) => {
    if (item.hour === bestHour) return "var(--color-best)";
    if (item.avg_congestion === "heavy") return "var(--color-heavy)";
    if (item.avg_congestion === "moderate") return "var(--color-moderate)";
    return "var(--color-light)";
  };

  return (
    <section className="card forecast-card" aria-labelledby="forecast-heading">
      <div className="card-header-row">
        <div>
          <h2 id="forecast-heading" className="section-title">
            {t("forecastTitle")}
          </h2>
          <p className="muted-sub">{t("forecastSubtitle")}</p>
        </div>
        <div className="best-hour-pill" role="status">
          <span aria-hidden="true">★</span>{" "}
          <strong>{t("bestDepartureBadge")}:</strong>{" "}
          <span>{formatHourLabel(bestHour, lang)}</span>{" "}
          <span>({forecastData.best_travel_time_min} {t("minutesUnit")})</span>
        </div>
      </div>

      <p className="best-summary-text">
        {t("bestDepartureSummary", {
          bestHour: formatHourLabel(bestHour, lang),
          bestMin: forecastData.best_travel_time_min,
          worstHour: formatHourLabel(worstHour, lang),
          savedMin: forecastData.time_saved_min,
        })}
      </p>

      <div className="chart-scroll">
        <svg
          viewBox={`0 0 ${width} ${height}`}
          className="forecast-svg"
          role="img"
          aria-label={t("forecastTitle")}
        >
          {/* Y-axis gridlines */}
          {[0, 0.5, 1].map((frac) => {
            const val = Math.round((minMin * 0.7) + frac * (maxMin - minMin * 0.7));
            const y = padTop + plotH - frac * plotH;
            return (
              <g key={frac}>
                <line
                  x1={padLeft}
                  y1={y}
                  x2={width - padRight}
                  y2={y}
                  stroke="var(--border-subtle)"
                  strokeDasharray="3 3"
                />
                <text
                  x={padLeft - 6}
                  y={y + 4}
                  textAnchor="end"
                  fontSize="10"
                  fill="var(--text-muted)"
                >
                  {val}
                </text>
              </g>
            );
          })}

          {items.map((item, idx) => {
            const norm = item.travel_time_min / (maxMin * 1.08);
            const h = Math.max(8, norm * plotH);
            const x = padLeft + idx * barStep + (barStep - barW) / 2;
            const y = padTop + plotH - h;
            const isSelected = item.hour === selectedHour;
            const isBest = item.hour === bestHour;

            return (
              <g
                key={item.hour}
                className="chart-bar-group"
                tabIndex={0}
                role="button"
                aria-label={`${formatHourLabel(item.hour, lang)}: ${item.travel_time_min} ${t("minutesUnit")}`}
                aria-pressed={isSelected}
                onClick={() => onSelectHour(item.hour)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    onSelectHour(item.hour);
                  }
                }}
              >
                <title>
                  {`${formatHourLabel(item.hour, lang)} — ${item.travel_time_min} ${t("minutesUnit")} (${t(`congestion.${item.avg_congestion}`)})`}
                </title>
                <rect
                  x={x}
                  y={y}
                  width={barW}
                  height={h}
                  rx={4}
                  fill={barColor(item)}
                  opacity={isSelected ? 1 : 0.78}
                  stroke={isSelected ? "var(--text-primary)" : isBest ? "var(--color-best)" : "none"}
                  strokeWidth={isSelected ? 2 : isBest ? 1.5 : 0}
                />
                {isBest && (
                  <text
                    x={x + barW / 2}
                    y={y - 7}
                    textAnchor="middle"
                    fontSize="11"
                    fontWeight="700"
                    fill="var(--color-best)"
                  >
                    ★
                  </text>
                )}
                {isSelected && !isBest && (
                  <text
                    x={x + barW / 2}
                    y={y - 6}
                    textAnchor="middle"
                    fontSize="10"
                    fontWeight="700"
                    fill="var(--text-primary)"
                  >
                    ▼
                  </text>
                )}
                {item.hour % 3 === 0 && (
                  <text
                    x={x + barW / 2}
                    y={height - 12}
                    textAnchor="middle"
                    fontSize="10"
                    fontWeight={isSelected ? "700" : "500"}
                    fill={isSelected ? "var(--text-primary)" : "var(--text-muted)"}
                  >
                    {String(item.hour).padStart(2, "0")}
                  </text>
                )}
              </g>
            );
          })}
        </svg>
      </div>
    </section>
  );
}
