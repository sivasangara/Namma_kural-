/* NammaSolution — complaint tracking page. */
(function () {
  const $ = (id) => document.getElementById(id);

  const STAGES = [
    { key: "Reported", i18n: "tl.submitted", icon: "✅" },
    { key: "Verified", i18n: "tl.loc", icon: "✅" },
    { key: "Assigned", i18n: "tl.assigned", icon: "🔵" },
    { key: "In Progress", i18n: "tl.progress", icon: "🔵" },
    { key: "Resolved", i18n: "tl.resolved", icon: "⬜" },
  ];
  const ORDER = ["Reported", "Verified", "Assigned", "In Progress", "Resolved"];

  function renderTimeline(c) {
    const rejected = c.status === "Rejected";
    const updates = {};
    (c.status_history || []).forEach((s) => { updates[s.status] = s; });
    const currentIdx = ORDER.indexOf(c.status);

    let html = `<ul class="timeline">`;
    // AI + submission always first
    html += stage("tl.submitted", "✅", updates["Reported"] || { created_at: c.created_at }, true);
    if (c.ai_detected_issue) {
      html += `<li class="done"><span class="node">✅</span>
        <div class="t-title">${I18N.t("tl.ai")}</div>
        <div class="t-meta">${NS.esc(c.ai_detected_issue)} · ${I18N.t("cat." + c.category) || c.category}${c.ai_confidence ? " · " + Math.round(c.ai_confidence) + "%" : ""}</div></li>`;
    }
    html += `<li class="done"><span class="node">✅</span>
      <div class="t-title">${I18N.t("tl.loc")}</div>
      <div class="t-meta">${NS.esc(c.address || c.locality || "")} · ${c.latitude.toFixed(5)}, ${c.longitude.toFixed(5)}</div></li>`;

    STAGES.slice(2).forEach((s, i) => {
      const idx = ORDER.indexOf(s.key);
      const u = updates[s.key];
      let cls = "";
      if (rejected) cls = "";
      else if (u || idx < currentIdx) cls = "done";
      else if (idx === currentIdx) cls = "current";
      const icon = cls === "done" ? "✅" : cls === "current" ? "🔵" : "⬜";
      const when = u ? NS.fmtDateTime(u.created_at) : "";
      const remark = u && u.remarks ? `<div class="t-remark">${NS.esc(u.remarks)}</div>` : "";
      html += `<li class="${cls}"><span class="node">${icon}</span>
        <div class="t-title">${I18N.t(s.i18n)}</div>
        <div class="t-meta">${when}</div>${remark}</li>`;
    });

    if (rejected) {
      const rj = updates["Rejected"];
      html += `<li class="current"><span class="node">✖</span>
        <div class="t-title">Rejected</div>
        <div class="t-meta">${rj ? NS.fmtDateTime(rj.created_at) : ""}</div>
        ${rj && rj.remarks ? `<div class="t-remark">${NS.esc(rj.remarks)}</div>` : ""}</li>`;
    }
    html += `</ul>`;
    return html;
  }

  function stage(i18n, icon, u, done) {
    return `<li class="${done ? "done" : ""}"><span class="node">${icon}</span>
      <div class="t-title">${I18N.t(i18n)}</div>
      <div class="t-meta">${u && u.created_at ? NS.fmtDateTime(u.created_at) : ""}</div></li>`;
  }

  function render(c) {
    $("result").classList.remove("hidden");
    $("resultCard").innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:12px;flex-wrap:wrap">
        <div>
          <div class="muted small">${I18N.t("success.id")}</div>
          <div style="font-size:1.5rem;font-weight:800;color:var(--blue-800)">${NS.esc(c.complaint_code)}</div>
        </div>
        <div style="text-align:right">
          ${c.is_demo ? '<span class="tag-demo">' + I18N.t("common.demo") + "</span><br/>" : ""}
          ${NS.statusBadge(c.status)} ${NS.sevBadge(c.severity)}
        </div>
      </div>
      <div class="kv" style="margin:16px 0">
        <div class="k">${I18N.t("tbl.problem")}</div><div class="v">${NS.esc(c.ai_detected_issue || c.description || c.category)}</div>
        <div class="k">${I18N.t("form.category")}</div><div class="v">${I18N.t("cat." + c.category) || c.category}</div>
        <div class="k">${I18N.t("form.location")}</div><div class="v">${NS.esc(c.address || c.locality || "")}</div>
        <div class="k">${I18N.t("tbl.auth")}</div><div class="v">${NS.esc(c.suggested_authority || "—")}</div>
        <div class="k">${I18N.t("tbl.date")}</div><div class="v">${NS.fmtDateTime(c.created_at)}</div>
      </div>
      <div id="trackMap" class="map-box"></div>
      <h3 style="margin-top:20px">Status Timeline</h3>
      ${renderTimeline(c)}`;
    const mm = NSMap.markerMap("trackMap", { fit: false });
    mm.render([{ latitude: c.latitude, longitude: c.longitude, severity: c.severity, complaint_code: c.complaint_code }]);
    mm.leaflet.setView([c.latitude, c.longitude], 16);
  }

  async function track(code) {
    if (!code) return;
    $("errBox").classList.add("hidden");
    $("result").classList.add("hidden");
    $("loading").classList.remove("hidden");
    try {
      const c = await API.getComplaint(code.trim());
      render(c);
    } catch (e) {
      $("errBox").classList.remove("hidden");
      $("errBox").innerHTML = `<div class="alert alert-error">${I18N.t("track.notfound")}</div>`;
    } finally {
      $("loading").classList.add("hidden");
    }
  }

  function init() {
    $("trackForm").addEventListener("submit", (e) => {
      e.preventDefault();
      track($("codeInput").value);
    });
    const params = new URLSearchParams(location.search);
    const code = params.get("code");
    if (code) { $("codeInput").value = code; track(code); }
    document.addEventListener("ns:rerender", () => {
      const v = $("codeInput").value;
      if (v && !$("result").classList.contains("hidden")) track(v);
    });
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
