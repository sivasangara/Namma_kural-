/* Namma Kural — public civic transparency scorecard (feature 3).

   This page only formats what the server already computed. It receives grouped
   counts, never complaint records, and the two pieces of arithmetic it does
   itself — the "share of period" column and the denominator note under a rate —
   are stated in the calculation table on the page, from figures the server
   published. Nothing here decides whether a figure is good or bad: a rate is
   shown with the count it came from and with the limits of the data beside it.

   A missing figure stays "Not available". Zero is only ever shown when the
   server counted a group and found none, which is a different fact. */
(function () {
  const $ = (id) => document.getElementById(id);

  let data = null; // last TransparencyOut, kept for re-rendering on language change

  function notice(text, type) {
    const el = $("tpNotice");
    if (!text) {
      el.hidden = true;
      el.innerHTML = "";
      return;
    }
    el.hidden = false;
    el.innerHTML =
      `<div class="alert alert-${type}" role="${type === "error" ? "alert" : "status"}">${NS.esc(text)}</div>`;
  }

  const NA = () => `<span class="muted">${NS.esc(I18N.t("common.not_available"))}</span>`;
  const isMissing = (v) => v === null || v === undefined;

  function count(v) {
    return isMissing(v) ? NA() : NS.esc(String(v));
  }

  function percent(v) {
    return isMissing(v)
      ? NA()
      : NS.esc(I18N.tf("tp.percent_value", { value: v }));
  }

  function hours(v) {
    return isMissing(v) ? NA() : NS.esc(I18N.tf("tp.hours_value", { value: v }));
  }

  /* The stored instant is UTC; NS.fmtDateTime renders the same instant in the
     viewer's own zone. Both are shown, because "last updated" only means
     something when a reader can place it on their own clock. */
  function utcText(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    if (isNaN(d)) return "";
    const p = (n) => String(n).padStart(2, "0");
    return `${d.getUTCFullYear()}-${p(d.getUTCMonth() + 1)}-${p(d.getUTCDate())} ` +
      `${p(d.getUTCHours())}:${p(d.getUTCMinutes())}`;
  }

  function kv(target, pairs) {
    $(target).innerHTML = pairs
      .map(([k, v]) => `<div class="k">${NS.esc(I18N.t(k))}</div><div class="v">${v}</div>`)
      .join("");
  }

  function stat(labelKey, value, accent) {
    return `<div class="stat ${accent}"><div class="label">${NS.esc(I18N.t(labelKey))}</div>` +
      `<div class="value">${isMissing(value) ? "&mdash;" : NS.esc(String(value))}</div></div>`;
  }

  function monthLabel(key) {
    const parts = String(key || "").split("-").map(Number);
    if (parts.length !== 2 || !parts[0] || !parts[1]) return NS.esc(String(key || ""));
    const label = new Date(parts[0], parts[1] - 1, 1).toLocaleDateString(
      I18N.lang === "ta" ? "ta-IN" : "en-IN",
      { month: "long", year: "numeric" }
    );
    return `${NS.esc(label)} <span class="small muted">${NS.esc(key)}</span>`;
  }

  /* --- period ------------------------------------------------------------ */

  function renderPeriod() {
    const p = data.period || {};
    kv("tpPeriod", [
      ["tp.field_window", isMissing(p.window_days)
        ? NA() : NS.esc(I18N.tf("tp.window_value", { days: p.window_days }))],
      ["tp.field_from", NS.esc(utcText(p.start)) + " UTC"],
      ["tp.field_to", NS.esc(utcText(p.end)) + " UTC"],
      ["tp.field_from_local", NS.esc(NS.fmtDateTime(p.start))],
      ["tp.field_to_local", NS.esc(NS.fmtDateTime(p.end))],
      ["tp.field_generated", NS.esc(NS.fmtDateTime(data.generated_at))],
    ]);
    $("tpSample").hidden = !data.is_sample_data;
  }

  function renderCards() {
    const t = data.totals || {};
    $("tpCards").innerHTML = [
      stat("tp.card_total", t.complaints, ""),
      stat("tp.card_open", t.open, "accent-orange"),
      stat("tp.card_resolved", t.resolved, "accent-green"),
      stat("tp.card_high", t.high_severity, "accent-red"),
    ].join("");
  }

  /* --- key figures -------------------------------------------------------- */

  function renderRates() {
    const t = data.totals || {};
    const d = data.deadlines || {};
    const f = data.feedback || {};
    /* A rate always carries the counts it came from underneath it, so a reader
       who distrusts the percentage can check it against the numbers. */
    const base = (num, den) =>
      `<div class="small muted">${NS.esc(I18N.tf("tp.rate_base", { num: num, den: den }))}</div>`;
    const inTimeBase = (d.resolved_in_time || 0) + (d.resolved_late || 0);
    const rows = [
      ["tp.rate_resolution", isMissing(t.resolution_rate_percent)
        ? NA()
        : percent(t.resolution_rate_percent) +
          base(t.resolved, t.complaints) +
          (t.measurable_resolutions < t.resolved
            ? `<div class="small muted">${NS.esc(I18N.tf("tp.rate_measurable_note", {
                measurable: t.measurable_resolutions, resolved: t.resolved,
              }))}</div>`
            : "")],
      ["tp.rate_median", hours(t.median_resolution_hours) +
        `<div class="small muted">${NS.esc(I18N.tf("tp.rate_median_note", {
          count: t.measurable_resolutions,
        }))}</div>`],
      ["tp.rate_in_time", isMissing(d.in_time_percent)
        ? NA()
        : percent(d.in_time_percent) + base(d.resolved_in_time, inTimeBase)],
      ["tp.rate_feedback", isMissing(f.complete_percent)
        ? NA()
        : percent(f.complete_percent) + base(f.complete, f.responses)],
      ["tp.rate_reopened", count(t.reopened)],
      ["tp.rate_sample", count(t.sample_records)],
    ];
    if (!isMissing(t.complaints) && t.complaints === 0) {
      rows.unshift(["tp.rate_note_empty", `<span class="muted">${
        NS.esc(I18N.t("tp.empty_period"))}</span>`]);
    }
    kv("tpRates", rows);
  }

  /* --- grouped counts ---------------------------------------------------- */

  /* The share column is 100 * group / totals.complaints and the bar is the same
     percent drawn to width; both are arithmetic on published figures, and the
     calculation table on this page says so. */
  function shareTable(target, obj, labelOf) {
    const total = (data.totals && data.totals.complaints) || 0;
    const entries = Object.keys(obj || {})
      .map((k) => [k, Number(obj[k]) || 0])
      .sort((a, b) => b[1] - a[1] || String(a[0]).localeCompare(String(b[0])));
    $(target).innerHTML = entries
      .map(([k, v]) => {
        const pct = total ? Math.round((v / total) * 1000) / 10 : null;
        const width = pct === null ? 0 : Math.max(0, Math.min(100, pct));
        return `<tr><td>${NS.esc(labelOf(k))}</td><td>${count(v)}</td>` +
          `<td><div class="tp-share">` +
          `<span class="num">${pct === null ? NA() : NS.esc(I18N.tf("tp.percent_value", { value: pct }))}</span>` +
          `<span class="tp-bar" aria-hidden="true"><span style="width:${width}%"></span></span>` +
          `</div></td></tr>`;
      })
      .join("");
  }

  function renderGroups() {
    shareTable("tpStatusRows", data.status_counts,
      (k) => I18N.tOr("status." + String(k).replace(/\s+/g, ""), k));
    shareTable("tpCategoryRows", data.category_counts,
      (k) => I18N.tOr("cat." + k, k));
    shareTable("tpSeverityRows", data.severity_counts, (k) => I18N.tOr("sev." + k, k));
  }

  /* --- departments, areas, months ---------------------------------------- */

  function renderDept() {
    const hidden = !(data.sections || {}).departments;
    $("tpDeptHidden").hidden = !hidden;
    $("tpDeptWrap").hidden = hidden;
    if (hidden) return;
    const list = data.department_performance || [];
    $("tpDeptEmpty").hidden = list.length > 0;
    $("tpDeptRows").innerHTML = list
      .map((r) => `<tr>
        <td>${r.department ? NS.esc(r.department)
          : `<span class="muted">${NS.esc(I18N.t("tp.unassigned"))}</span>`}</td>
        <td>${count(r.assigned)}</td>
        <td>${count(r.open)}</td>
        <td>${count(r.resolved)}</td>
        <td>${r.overdue_now ? `<span class="warn-text">${count(r.overdue_now)}</span>` : count(r.overdue_now)}</td>
        <td>${count(r.resolved_in_time)}</td>
        <td>${hours(r.median_resolution_hours)}</td>
      </tr>`)
      .join("");
  }

  function renderArea() {
    const s = data.sections || {};
    const hidden = !s.areas;
    $("tpAreaHidden").hidden = !hidden;
    $("tpAreaWrap").hidden = hidden;
    if (hidden) {
      $("tpAreaTruncated").hidden = true;
      return;
    }
    const list = data.area_performance || [];
    $("tpAreaEmpty").hidden = list.length > 0;
    $("tpAreaRows").innerHTML = list
      .map((r) => `<tr>
        <td>${r.area ? NS.esc(r.area)
          : `<span class="muted">${NS.esc(I18N.t("tp.no_area"))}</span>`}</td>
        <td>${count(r.reports)}</td>
        <td>${count(r.resolved)}</td>
        <td>${count(r.open)}</td>
        <td>${r.overdue_now ? `<span class="warn-text">${count(r.overdue_now)}</span>` : count(r.overdue_now)}</td>
      </tr>`)
      .join("");
    const total = Number(s.areas_total) || 0;
    const shown = Number(s.areas_shown) || 0;
    const truncated = total > shown;
    $("tpAreaTruncated").hidden = !truncated;
    if (truncated) {
      $("tpAreaTruncated").textContent = I18N.tf("tp.area_truncated", {
        shown: shown, total: total,
      });
    }
  }

  function renderTrend() {
    const hidden = !(data.sections || {}).trends;
    $("tpTrendHidden").hidden = !hidden;
    $("tpTrendWrap").hidden = hidden;
    if (hidden) return;
    const list = data.monthly_trend || [];
    $("tpTrendRows").innerHTML = list
      .map((m) => `<tr>
        <td>${monthLabel(m.month)}</td>
        <td>${count(m.received)}</td>
        <td>${count(m.resolved)}</td>
      </tr>`)
      .join("");
  }

  /* --- targets, verdicts, limits ----------------------------------------- */

  function renderDeadlines() {
    const d = data.deadlines || {};
    kv("tpDeadlines", [
      ["tp.dl_with", count(d.with_target)],
      ["tp.dl_without", d.without_target
        ? `<span class="warn-text">${count(d.without_target)}</span>` : count(d.without_target)],
      ["tp.dl_in_time", count(d.resolved_in_time)],
      ["tp.dl_late", count(d.resolved_late)],
      ["tp.dl_no_target_resolved", count(d.resolved_without_target)],
      ["tp.dl_overdue", count(d.overdue_now)],
      ["tp.dl_ahead", count(d.due_ahead)],
      ["tp.dl_events", count(d.escalation_events)],
      ["tp.dl_escalated", count(d.complaints_escalated)],
      ["tp.dl_max_level", isMissing(d.highest_level)
        ? NA() : NS.esc(I18N.tf("dl.level_value", { level: d.highest_level }))],
    ]);
  }

  function renderFeedback() {
    const f = data.feedback || {};
    kv("tpFeedback", [
      ["tp.fb_evidence", count(f.evidence_records)],
      ["tp.fb_responses", count(f.responses)],
      ["tp.fb_complete", count(f.complete)],
      ["tp.fb_remains", count(f.remains)],
      ["tp.fb_reviews", count(f.review_requests)],
      ["tp.fb_reviews_open", count(f.reviews_open)],
      ["tp.fb_reviews_accepted", count(f.reviews_accepted)],
      ["tp.fb_reviews_rejected", count(f.reviews_rejected)],
      ["tp.fb_reopened", count(f.reopened)],
    ]);
  }

  function renderLimitations() {
    const list = data.limitations || [];
    $("tpLimitations").innerHTML = list
      .map((code) => `<li>${NS.esc(I18N.tOr("tp.lim." + code, code))}</li>`)
      .join("");
  }

  /* One translated heading per figure group, then the server's own formula and
     the field it applies to. The field path is code, so it is shown verbatim in
     every language rather than half-translated into something imprecise. */
  function renderCalc() {
    const defs = data.definitions || {};
    $("tpCalcRows").innerHTML = Object.keys(defs)
      .map((path) => {
        const group = String(path).split(".")[0];
        return `<tr>
          <td><div class="tp-metric">${NS.esc(I18N.tOr("tp.calc." + group, group))}</div>
            <div class="tp-formula small">${NS.esc(path)}</div></td>
          <td><code class="tp-formula">${NS.esc(String(defs[path]))}</code></td>
        </tr>`;
      })
      .join("");
  }

  function render() {
    if (!data) return;
    $("tpUnpublished").hidden = !!data.published;
    $("tpBody").hidden = !data.published;
    if (!data.published) return;
    renderPeriod();
    renderCards();
    renderRates();
    renderGroups();
    renderDept();
    renderArea();
    renderTrend();
    renderDeadlines();
    renderFeedback();
    renderLimitations();
    renderCalc();
  }

  async function load() {
    notice(null);
    try {
      data = await API.transparency();
      render();
      return true;
    } catch (e) {
      notice(e.message || I18N.t("state.something_wrong"), "error");
      return false;
    }
  }

  function boot() {
    $("tpRefresh").addEventListener("click", load);
    /* The static prose is swapped by I18N.apply(); everything drawn from the
       payload is redrawn here, in the new language, from the data already
       loaded — so switching language never re-queries the server. */
    document.addEventListener("ns:rerender", render);
    load();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
