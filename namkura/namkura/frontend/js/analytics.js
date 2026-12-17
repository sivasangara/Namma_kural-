/* Namma Kural — Authority analytics (Chart.js). All data from /api/analytics. */
(function () {
  const $ = (id) => document.getElementById(id);
  const charts = {};
  const BLUE = "#12468f", GREEN = "#12805c", RED = "#c0392b", ORANGE = "#d9822b";

  function destroy(id) { if (charts[id]) { charts[id].destroy(); delete charts[id]; } }

  function bar(id, labels, data, color) {
    destroy(id);
    charts[id] = new Chart($(id), {
      type: "bar",
      data: { labels, datasets: [{ data, backgroundColor: color, borderRadius: 6 }] },
      options: { responsive: true, plugins: { legend: { display: false } }, scales: { y: { beginAtZero: true, ticks: { precision: 0 } } } },
    });
  }
  function doughnut(id, labels, data, colors) {
    destroy(id);
    charts[id] = new Chart($(id), {
      type: "doughnut",
      data: { labels, datasets: [{ data, backgroundColor: colors }] },
      options: { responsive: true, plugins: { legend: { position: "bottom" } } },
    });
  }
  function line(id, labels, data) {
    destroy(id);
    charts[id] = new Chart($(id), {
      type: "line",
      data: { labels, datasets: [{ data, borderColor: BLUE, backgroundColor: "rgba(18,70,143,.12)", fill: true, tension: .3, pointRadius: 3 }] },
      options: { responsive: true, plugins: { legend: { display: false } }, scales: { y: { beginAtZero: true, ticks: { precision: 0 } } } },
    });
  }

  function render(a) {
    $("avgRes").textContent =
      a.avg_resolution_hours != null ? a.avg_resolution_hours + " " + I18N.t("an.hours") : "—";
    $("anNote").innerHTML = `<span class="tag-demo">${NS.esc(I18N.t("dash.proto"))}</span> <span class="small muted">${NS.esc(I18N.tOr("an.note." + a.note, I18N.t("an.note.computed")))}</span>`;

    const catL = Object.keys(a.by_category), catV = catL.map((k) => a.by_category[k]);
    bar("chartCategory", catL.map((k) => I18N.tOr("cat." + k, k)), catV, BLUE);

    const sevOrder = ["High", "Medium", "Low"].filter((s) => a.by_severity[s] != null);
    doughnut("chartSeverity", sevOrder.map((s) => I18N.t("sev." + s)), sevOrder.map((s) => a.by_severity[s]), [RED, ORANGE, GREEN]);

    const stL = Object.keys(a.by_status);
    bar("chartStatus", stL.map((k) => I18N.tOr("status." + k.replace(/\s+/g, ""), k)), stL.map((k) => a.by_status[k]), GREEN);

    const locEntries = Object.entries(a.by_locality).sort((x, y) => y[1] - x[1]).slice(0, 10);
    bar("chartLocality", locEntries.map((e) => e[0]), locEntries.map((e) => e[1]), ORANGE);

    line("chartTime", a.over_time.map((p) => p.date), a.over_time.map((p) => p.count));

    // Hotspots
    $("hotspots").innerHTML = a.hotspots.length
      ? a.hotspots.map((h) => `<div class="card card-flat">
          <strong>${NS.esc(h.locality)}</strong> · ${NS.esc(I18N.tOr("cat." + h.top_category, h.top_category))}
          <div class="small muted">${h.count} ${NS.esc(I18N.t("an.clustered"))} · ${NS.esc(I18N.tOr("an.msg." + h.message, h.message))}</div>
          <div class="small">${NS.esc(I18N.t("an.severity_mix"))} ${Object.entries(h.severity_mix).map(([k, v]) => (I18N.tOr("sev." + k, k)) + ": " + v).join(", ")}</div>
        </div>`).join("")
      : `<p class="muted">${NS.esc(I18N.t("an.no_hotspots"))}</p>`;

    // Recurring
    $("recurring").innerHTML = a.recurring.length
      ? a.recurring.map((r) => `<div class="card card-flat">
          <div style="display:flex;justify-content:space-between;gap:8px">
            <strong>${NS.esc(I18N.tOr("cat." + r.category, r.category))} — ${NS.esc(r.locality)}</strong>
            <span class="badge ${r.trend === "Increasing" ? "sev-High" : r.trend === "Decreasing" ? "sev-Low" : "sev-Medium"}">${NS.esc(I18N.tOr("an.trend." + r.trend, r.trend))}</span>
          </div>
          <div class="small muted">${NS.esc(I18N.t("an.recurring_detected"))} · ${r.count} ${NS.esc(I18N.t("an.total"))}</div>
          <div class="small">${NS.esc(I18N.t("an.by_month"))} ${Object.entries(r.by_month).map(([m, v]) => m + ": " + v).join(" · ")}</div>
        </div>`).join("")
      : `<p class="muted">${NS.esc(I18N.t("an.no_recurring"))}</p>`;

    // Hotspot map
    if (window.NSMap && a.hotspots.length) {
      if (!window.__hsMap) window.__hsMap = NSMap.markerMap("hotspotMap", { fit: true });
      window.__hsMap.render(
        a.hotspots.map((h) => ({ latitude: h.latitude, longitude: h.longitude, severity: h.count > 3 ? "High" : "Medium", complaint_code: h.locality })),
        null
      );
      $("hotspotMapWrap").classList.remove("hidden");
    }
  }

  async function load() {
    try { render(await API.analytics()); }
    catch (e) { $("anNote").innerHTML = `<div class="alert alert-error">${NS.esc(e.message)}</div>`; }
  }

  function init() { load(); document.addEventListener("ns:rerender", load); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
