/* Assigned complaint work queue for approved volunteers. */
(function () {
  const $ = (id) => document.getElementById(id);

  function render(rows) {
    $("assignedBody").innerHTML = rows.map((c) => `<tr>
      <td><strong>${NS.esc(c.complaint_code)}</strong>${c.is_demo ? ` <span class="tag-demo">${NS.esc(I18N.t("common.demo"))}</span>` : ""}</td>
      <td>${NS.esc(NS.fmtDate(c.created_at))}</td>
      <td>${NS.esc(I18N.tOr("cat." + c.category, c.category))}</td>
      <td>${NS.esc(c.description || c.ai_detected_issue || "—")}</td>
      <td>${NS.esc(c.locality || c.address || "—")}</td>
      <td>${NS.statusBadge(c.status)}</td>
      <td><a class="btn btn-sm btn-primary" href="repair-verification.html?code=${encodeURIComponent(c.complaint_code)}">${NS.esc(I18N.t("vol.open_repair"))}</a></td>
    </tr>`).join("");
    $("assignedEmpty").classList.toggle("hidden", rows.length > 0);
  }

  function renderPerformance(me) {
    const level = Math.max(1, Math.min(5, Number(me.performance_level) || 1));
    $("performanceSummary").innerHTML =
      `<span class="badge st-${level === 5 ? "Resolved" : "InProgress"}">${NS.esc(I18N.tf("vol.performance_level", { level }))}</span> ` +
      `${NS.esc(I18N.tf("vol.performance_progress", {
        count: me.completed_complaints || 0,
        required: 20,
      }))}`;
    const badge = $("postingConsideration");
    const eligible = level === 5 && me.government_posting_consideration;
    badge.classList.toggle("hidden", !eligible);
    badge.innerHTML = eligible
      ? `<span class="badge st-Resolved">${NS.esc(I18N.t("vol.posting_consideration_badge"))}</span>
         <p class="small">${NS.esc(I18N.t("vol.posting_consideration_text"))}</p>`
      : "";
  }

  async function load() {
    const button = $("refreshAssigned");
    const notice = $("assignedNotice");
    button.disabled = true;
    notice.innerHTML = `<p class="small muted">${NS.esc(I18N.t("state.loading"))}</p>`;
    try {
      const [rows, me] = await Promise.all([API.volunteerComplaints(), API.volunteerMe()]);
      render(rows);
      renderPerformance(me);
      notice.innerHTML = "";
    } catch (e) {
      notice.innerHTML = `<div class="alert alert-error" role="alert">${NS.esc(e.message || I18N.t("state.error.text"))}</div>`;
    } finally {
      button.disabled = false;
    }
  }

  function init() {
    $("refreshAssigned").addEventListener("click", load);
    load();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
