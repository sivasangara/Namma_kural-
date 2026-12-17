/* Namma Kural — citizen dashboard ("My Dashboard").

   Everything here comes from /api/complaints/mine, which the backend filters by
   the signed-in account, so this page cannot show another person's complaint
   even if the browser asks for it. Counts are computed from the rows actually
   returned; nothing is estimated. */
(function () {
  const $ = (id) => document.getElementById(id);
  const STATUSES = ["Reported", "Verified", "Assigned", "In Progress", "Resolved", "Rejected"];

  let rows = [];
  let filters = { status: "", q: "", sort: "recent" };

  function greeting() {
    const a = Auth.account();
    if (!a) {
      $("myHello").textContent = I18N.t("err.login_required");
      return;
    }
    $("myHello").textContent = I18N.tf("my.hello", { name: a.display_name });
    $("staffLink").classList.toggle("hidden", !Auth.isStaff());
  }

  function counts(list) {
    const c = { total: list.length, open: 0, progress: 0, resolved: 0, high: 0 };
    list.forEach((x) => {
      if (x.status === "Resolved") c.resolved += 1;
      else if (x.status === "In Progress") { c.progress += 1; c.open += 1; }
      else if (x.status !== "Rejected") c.open += 1;
      if (x.severity === "High" && x.status !== "Resolved" && x.status !== "Rejected") c.high += 1;
    });
    return c;
  }

  function renderCards() {
    const c = counts(rows);
    const cards = [
      ["my.total", c.total, ""],
      ["my.open", c.open, ""],
      ["my.progress", c.progress, "accent-orange"],
      ["my.resolved", c.resolved, "accent-green"],
    ];
    $("myCards").innerHTML = cards
      .map(([k, v, cls]) =>
        `<div class="card stat ${cls}"><div class="label">${NS.esc(I18N.t(k))}</div><div class="value">${v}</div></div>`)
      .join("");
  }

  function feedbackCounts(list) {
    return list.reduce((counts, complaint) => {
      if (complaint.feedback_verdict === "complete") counts.confirmed += 1;
      if (complaint.verification_state === "awaiting_feedback") counts.due += 1;
      if (complaint.feedback_verdict === "remains") counts.remains += 1;
      return counts;
    }, { confirmed: 0, due: 0, remains: 0 });
  }

  function renderFeedbackSummary() {
    const c = feedbackCounts(rows);
    const cards = [
      ["my.feedback_confirmed", c.confirmed, "accent-green"],
      ["my.feedback_due", c.due, "accent-orange"],
      ["my.feedback_remains", c.remains, "accent-red"],
    ];
    $("myFeedbackSummary").innerHTML = cards
      .map(([key, count, cls]) =>
        `<div class="card stat ${cls}"><div class="label">${NS.esc(I18N.t(key))}</div><div class="value">${count}</div></div>`)
      .join("");
  }

  function feedbackCell(complaint) {
    let labelKey = complaint.status === "Rejected"
      ? "my.feedback_not_available"
      : "my.feedback_waiting";
    let tone = "badge-info";
    if (complaint.feedback_verdict === "complete") {
      labelKey = "my.feedback_confirmed";
      tone = "badge-green";
    } else if (complaint.feedback_verdict === "remains") {
      labelKey = "my.feedback_remains";
      tone = "sev-High";
    } else if (complaint.verification_state === "awaiting_feedback") {
      labelKey = "my.feedback_due";
      tone = "sev-Medium";
    } else if (complaint.verification_state === "awaiting_evidence") {
      labelKey = "my.feedback_waiting_evidence";
    }

    const note = complaint.feedback_verdict === "remains" && complaint.feedback_note
      ? `<div class="small muted" style="margin-top:5px">${NS.esc(complaint.feedback_note)}</div>`
      : "";
    const feedbackLink = complaint.verification_state === "awaiting_feedback" ||
      complaint.feedback_verdict === "remains" ||
      complaint.feedback_verdict === "complete";
    const link = feedbackLink
      ? `<a class="btn btn-outline btn-sm" style="margin-top:6px" href="repair-verification.html?code=${encodeURIComponent(complaint.complaint_code)}">${NS.esc(I18N.t(complaint.verification_state === "awaiting_feedback" ? "my.feedback_action" : "my.feedback_history"))}</a>`
      : "";
    return `<span class="badge ${tone}">${NS.esc(I18N.t(labelKey))}</span>${note}${link}`;
  }

  function visible() {
    let list = rows.filter((x) => {
      if (filters.status && x.status !== filters.status) return false;
      if (filters.q) {
        const q = filters.q.toLowerCase();
        const hay = `${x.complaint_code} ${x.description || ""} ${x.ai_detected_issue || ""} ${x.locality || ""}`.toLowerCase();
        if (hay.indexOf(q) === -1) return false;
      }
      return true;
    });
    list = list.slice().sort((a, b) => {
      const d = new Date(a.created_at) - new Date(b.created_at);
      return filters.sort === "oldest" ? d : -d;
    });
    return list;
  }

  function renderTable() {
    const list = visible();
    $("tbody").innerHTML = list.map((x) => `<tr>
        <td><strong>${NS.esc(x.complaint_code)}</strong>${x.is_demo ? ` <span class="tag-demo">${NS.esc(I18N.t("common.demo"))}</span>` : ""}</td>
        <td>${NS.esc(NS.fmtDate(x.created_at))}</td>
        <td>${NS.esc(I18N.tOr("cat." + x.category, x.category))}</td>
        <td>${NS.esc(x.ai_detected_issue ? NS.issueLabel(x.ai_detected_issue) : (x.description || "—"))}</td>
        <td>${NS.esc(x.locality || "—")}</td>
        <td>${NS.sevBadge(x.severity)}</td>
        <td>${NS.statusBadge(x.status)}</td>
        <td>${feedbackCell(x)}</td>
        <td><a class="btn btn-outline btn-sm" href="track.html?id=${encodeURIComponent(x.complaint_code)}">${NS.esc(I18N.t("act.view"))}</a></td>
      </tr>`).join("");
    $("emptyRow").classList.toggle("hidden", list.length > 0);
  }

  function note() {
    if (!rows.length) {
      $("myNote").innerHTML =
        `${NS.esc(I18N.t("my.no_records"))} <a href="report.html">${NS.esc(I18N.t("my.no_records_cta"))}</a>`;
      return;
    }
    const demo = rows.filter((x) => x.is_demo).length;
    $("myNote").textContent = demo
      ? I18N.tf("my.demo_note", { count: demo })
      : I18N.t("my.history_note");
  }

  function buildStatusFilter() {
    const el = $("fStatus");
    const keep = el.value;
    el.innerHTML = `<option value="">${NS.esc(I18N.t("filter.all"))}</option>` +
      STATUSES.map((s) =>
        `<option value="${NS.esc(s)}">${NS.esc(I18N.tOr("status." + s.replace(/\s+/g, ""), s))}</option>`)
        .join("");
    el.value = keep;
  }

  async function load() {
    $("myState").innerHTML = "";
    try {
      rows = await API.myComplaints();
    } catch (e) {
      $("myState").innerHTML =
        `<div class="alert alert-error" role="alert">${NS.esc(e.message || I18N.t("state.something_wrong"))}</div>`;
      rows = [];
    }
    buildStatusFilter();
    renderCards();
    renderFeedbackSummary();
    renderTable();
    note();
  }

  function init() {
    greeting();
    $("fStatus").addEventListener("change", (e) => { filters.status = e.target.value; renderTable(); });
    $("fSort").addEventListener("change", (e) => { filters.sort = e.target.value; renderTable(); });
    $("fSearch").addEventListener("input", (e) => { filters.q = e.target.value.trim(); renderTable(); });
    document.addEventListener("ns:rerender", () => {
      greeting();
      buildStatusFilter();
      renderCards();
      renderFeedbackSummary();
      renderTable();
      note();
    });
    if (!rows.length) load();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
