/* Namma Kural — complaint tracking page. */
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
        <div class="t-meta">${NS.esc(NS.issueLabel(c.ai_detected_issue))} · ${I18N.tOr("cat." + c.category, c.category)}${c.ai_confidence ? " · " + Math.round(c.ai_confidence) + "%" : ""}</div></li>`;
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
      const remark = u && u.remarks ? `<div class="t-remark">${NS.esc(NS.remarkLabel(u.remarks))}</div>` : "";
      html += `<li class="${cls}"><span class="node">${icon}</span>
        <div class="t-title">${I18N.t(s.i18n)}</div>
        <div class="t-meta">${when}</div>${remark}</li>`;
    });

    if (rejected) {
      const rj = updates["Rejected"];
      html += `<li class="current"><span class="node">✖</span>
        <div class="t-title">${I18N.t("status.Rejected") || "Rejected"}</div>
        <div class="t-meta">${rj ? NS.fmtDateTime(rj.created_at) : ""}</div>
        ${rj && rj.remarks ? `<div class="t-remark">${NS.esc(NS.remarkLabel(rj.remarks))}</div>` : ""}</li>`;
    }
    html += `</ul>`;
    return html;
  }

  function stage(i18n, icon, u, done) {
    return `<li class="${done ? "done" : ""}"><span class="node">${icon}</span>
      <div class="t-title">${I18N.t(i18n)}</div>
      <div class="t-meta">${u && u.created_at ? NS.fmtDateTime(u.created_at) : ""}</div></li>`;
  }

  /* ------------------ messages recorded for this complaint ------------------
     The list answers "what has actually been sent to me about this complaint",
     which only the person entitled to those messages may see. The server decides
     that on every call, so this block simply stays empty whenever the answer is
     no — including for a visitor who is not signed in. */
  const EVENT_KEYS = {
    complaint_received: "track.ev.received",
    complaint_assigned: "track.ev.assigned",
    complaint_status_changed: "track.ev.status",
    deadline_approaching: "track.ev.deadline_soon",
    complaint_overdue: "track.ev.overdue",
    escalated_to_supervisor: "track.ev.escalated",
    repair_evidence_submitted: "track.ev.evidence",
    citizen_feedback: "track.ev.feedback",
    complaint_reopened: "track.ev.reopened",
    complaint_resolved_verified: "track.ev.resolved_verified",
  };
  const STATUS_KEYS = {
    queued: "track.st.queued",
    sent: "track.st.sent",
    failed: "track.st.failed",
    not_configured: "track.st.not_configured",
    skipped: "track.st.skipped",
  };
  const ERROR_KEYS = {
    smtp_not_configured: "track.err.smtp_not_configured",
    sms_not_configured: "track.err.sms_not_configured",
    no_recipient: "track.err.no_recipient",
    attempts_exhausted: "track.err.attempts_exhausted",
  };

  function renderNotifications(rows) {
    const box = document.getElementById("notifySection");
    if (!box) return;
    if (!rows) {
      box.innerHTML = "";
      return;
    }
    const head = `<h3 style="margin-top:20px">${NS.esc(I18N.t("track.notify_title"))}</h3>
      <p class="small muted">${NS.esc(I18N.t("track.notify_note"))}</p>`;
    if (!rows.length) {
      box.innerHTML = `${head}<div class="alert alert-info">${NS.esc(
        I18N.t("track.notify_none")
      )}</div>`;
      return;
    }
    box.innerHTML = `${head}
      <div class="table-wrap">
        <table>
          <thead><tr>
            <th>${NS.esc(I18N.t("track.notify_channel"))}</th>
            <th>${NS.esc(I18N.t("track.notify_event"))}</th>
            <th>${NS.esc(I18N.t("track.notify_status"))}</th>
            <th>${NS.esc(I18N.t("track.notify_to"))}</th>
            <th>${NS.esc(I18N.t("track.notify_when"))}</th>
          </tr></thead>
          <tbody>
            ${rows
              .map((n) => {
                const why = n.error_code
                  ? `<div class="small muted">${NS.esc(
                      I18N.t(ERROR_KEYS[n.error_code] || "state.something_wrong")
                    )}</div>`
                  : "";
                return `<tr>
                  <td>${NS.esc(I18N.tOr("track.channel." + n.channel, n.channel))}</td>
                  <td>${NS.esc(I18N.t(EVENT_KEYS[n.event] || "track.notify_event"))}${why}</td>
                  <td>${NS.esc(I18N.t(STATUS_KEYS[n.status] || "track.notify_status"))}</td>
                  <td>${NS.esc(n.recipient_hint || I18N.t("common.not_available"))}</td>
                  <td>${NS.esc(n.sent_at ? NS.fmtDateTime(n.sent_at) : NS.fmtDateTime(n.created_at))}</td>
                </tr>`;
              })
              .join("")}
          </tbody>
        </table>
      </div>`;
  }

  async function loadNotifications(code) {
    try {
      renderNotifications(await API.complaintNotifications(code));
    } catch (e) {
      // Not entitled, or the lookup failed: show nothing rather than a partial
      // or invented delivery story.
      renderNotifications(null);
    }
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
        <div class="k">${I18N.t("tbl.problem")}</div><div class="v">${NS.esc(c.ai_detected_issue ? NS.issueLabel(c.ai_detected_issue) : c.description || c.category)}</div>
        <div class="k">${I18N.t("form.category")}</div><div class="v">${I18N.tOr("cat." + c.category, c.category)}</div>
        <div class="k">${I18N.t("form.location")}</div><div class="v">${NS.esc(c.address || c.locality || "")}</div>
        <div class="k">${I18N.t("tbl.auth")}</div><div class="v">${NS.esc(c.suggested_authority ? NS.authorityLabel(c.suggested_authority) : "—")}</div>
        <div class="k">${I18N.t("tbl.date")}</div><div class="v">${NS.fmtDateTime(c.created_at)}</div>
      </div>
      <div id="trackMap" class="map-box"></div>
      <h3 style="margin-top:20px">${I18N.t("track.timeline")}</h3>
      ${renderTimeline(c)}
      <div id="notifySection"></div>`;
    const mm = NSMap.markerMap("trackMap", { fit: false });
    mm.render([{ latitude: c.latitude, longitude: c.longitude, severity: c.severity, complaint_code: c.complaint_code }]);
    mm.leaflet.setView([c.latitude, c.longitude], 16);
    loadNotifications(c.complaint_code);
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
      // Only a real "no such complaint" answer gets the not-found message;
      // anything else (offline, server error) must be reported as itself.
      const missing = e.status === 404 || e.code === "complaint_not_found";
      $("errBox").classList.remove("hidden");
      $("errBox").innerHTML = `<div class="alert alert-error">${
        NS.esc(missing ? I18N.t("track.not_found") : e.message || I18N.t("state.error.text"))
      }</div>`;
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
