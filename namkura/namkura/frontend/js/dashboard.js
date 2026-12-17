/* Namma Kural — Authority dashboard (reads real records from the DB). */
(function () {
  const $ = (id) => document.getElementById(id);
  const STATUSES = ["Reported", "Verified", "Assigned", "In Progress", "Resolved", "Rejected"];
  let all = [];
  let localityOptions = [];
  let filters = { status: "", severity: "", category: "", locality: "", q: "" };

  function statCards(a) {
    const t = a.totals;
    const cards = [
      ["dash.total", t.total, ""],
      ["dash.pending", t.pending, ""],
      ["dash.progress", t.in_progress, "accent-orange"],
      ["dash.resolved", t.resolved, "accent-green"],
      ["dash.high", t.high_priority, "accent-red"],
      ["dash.today", t.today, ""],
    ];
    $("cards").innerHTML = cards
      .map(
        ([k, v, cls]) =>
          `<div class="card stat ${cls}"><div class="label">${I18N.t(k)}</div><div class="value">${v}</div></div>`
      )
      .join("");
    $("protoNote").innerHTML = `<span class="tag-demo">${NS.esc(I18N.t("dash.proto"))}</span>
      <span class="small muted"> ${NS.esc(I18N.tOr("an.note." + a.note, I18N.t("an.note.computed")))} (${NS.esc(I18N.tf("dash.demo_count", { count: t.demo_records }))}).</span>`;
  }

  function renderTable() {
    const rows = all.filter((c) => {
      if (filters.status && c.status !== filters.status) return false;
      if (filters.severity && c.severity !== filters.severity) return false;
      if (filters.category && c.category !== filters.category) return false;
      if (filters.locality && c.locality !== filters.locality) return false;
      if (filters.q) {
        const q = filters.q.toLowerCase();
        const hay = `${c.complaint_code} ${c.description || ""} ${c.locality || ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    }).sort((a, b) =>
      Number(Boolean(b.citizen_reported_unsolved)) - Number(Boolean(a.citizen_reported_unsolved)) ||
      Number(b.priority_vote_count || 0) - Number(a.priority_vote_count || 0)
    );

    $("tbody").innerHTML = rows
      .map(
        (c) => `<tr${c.citizen_reported_unsolved ? ' class="citizen-report-pending"' : ""}>
          <td><strong>${NS.esc(c.complaint_code)}</strong>${c.is_demo ? ` <span class="tag-demo">${NS.esc(I18N.t("common.demo"))}</span>` : ""}
            ${c.citizen_reported_unsolved ? `<span class="citizen-report-badge">${NS.esc(I18N.t("dash.citizen_unsolved"))}</span>` : ""}</td>
          <td>${NS.esc(NS.fmtDate(c.created_at))}</td>
          <td>${I18N.tOr("cat." + c.category, c.category)}</td>
          <td>${NS.esc(c.ai_detected_issue ? NS.issueLabel(c.ai_detected_issue) : c.description || "")}</td>
          <td>${NS.esc(c.locality || "—")}${c.priority_vote_count ? `<div class="small priority-count">${NS.esc(I18N.tf("dash.priority_votes", { count: c.priority_vote_count }))}</div>` : ""}</td>
          <td>${NS.sevBadge(c.severity)}</td>
          <td>${NS.statusBadge(c.status)}</td>
          <td class="small">${NS.esc(NS.authorityLabel(c.suggested_authority))}</td>
          <td><div class="row-actions">
            <button class="btn btn-sm btn-outline" data-act="view" data-code="${c.complaint_code}">${I18N.t("act.view")}</button>
            <a class="btn btn-sm btn-primary" href="repair-verification.html?code=${encodeURIComponent(c.complaint_code)}">${NS.esc(I18N.t("dash.repair_evidence"))}</a>
          </div></td>
        </tr>`
      )
      .join("");

    $("tbody").querySelectorAll("button[data-act=view]").forEach((b) =>
      b.addEventListener("click", () => openDetail(b.dataset.code))
    );
    $("emptyRow").classList.toggle("hidden", rows.length > 0);
  }

  function renderPriorityQueue() {
    const severityRank = { High: 0, Medium: 1, Low: 2 };
    const rows = all
      .filter((c) =>
        !c.is_demo &&
        c.status !== "Resolved" &&
        c.status !== "Rejected" &&
        Number(c.priority_vote_count || 0) > 0
      )
      .sort((a, b) =>
        Number(b.priority_vote_count || 0) - Number(a.priority_vote_count || 0) ||
        severityRank[a.severity] - severityRank[b.severity] ||
        new Date(a.created_at) - new Date(b.created_at)
      );

    $("priorityQueue").classList.toggle("hidden", rows.length === 0);
    $("priorityBody").innerHTML = rows.map((c) => `
      <div class="list-row">
        <div>
          <div class="row1">
            <strong>${NS.esc(c.complaint_code)}</strong>
            <span class="badge badge-blue">${NS.esc(I18N.tf("priority.vote_count", {
              count: Number(c.priority_vote_count || 0),
            }))}</span>
          </div>
          <p style="margin:6px 0">${NS.esc(c.ai_detected_issue ? NS.issueLabel(c.ai_detected_issue) : c.description || "")}</p>
          <p class="small muted">${NS.esc(c.locality || "—")} · ${NS.esc(I18N.tOr("cat." + c.category, c.category))}</p>
        </div>
        <div class="right">
          ${NS.statusBadge(c.status)}
          <button class="btn btn-sm btn-outline" type="button"
            data-priority-code="${NS.esc(c.complaint_code)}">${NS.esc(I18N.t("act.view"))}</button>
        </div>
      </div>`).join("");

    $("priorityBody").querySelectorAll("[data-priority-code]").forEach((button) =>
      button.addEventListener("click", () => openDetail(button.dataset.priorityCode))
    );
  }

  async function openDetail(code) {
    let c;
    try {
      c = await API.getComplaintAdmin(code);
    } catch (e) {
      NS.toast(e.message || I18N.t("state.error.text"), "error", 6000);
      return;
    }
    let volunteerOptions = "";
    let volunteerLookupError = "";
    if (Auth.isAdmin()) {
      try {
        const roster = await API.adminVolunteers();
        const verified = roster.filter((v) => v.is_active && v.identity_verified);
        volunteerOptions = verified.map((v) =>
          `<option value="${NS.esc(String(v.account_id))}" ${Number(v.account_id) === Number(c.assigned_account_id) ? "selected" : ""}>${NS.esc(v.display_name)} (#${NS.esc(String(v.account_id))})</option>`
        ).join("");
      } catch (e) {
        volunteerLookupError = e.message || I18N.t("state.error.text");
      }
    }
    $("modalBody").innerHTML = `
      <div class="grid grid-2" style="gap:20px">
        <div>
          ${c.image_url ? `<img src="${API.base}${c.image_url}" alt="${NS.esc(I18N.t("dash.label.photo"))}" style="border-radius:12px;border:1px solid var(--border)"/>` : `<div class="upload-zone">${NS.esc(I18N.t("dash.label.nophoto"))}</div>`}
          <div id="detailMap" class="map-box" style="margin-top:12px;height:220px"></div>
        </div>
        <div>
          <div style="display:flex;gap:8px;align-items:center;margin-bottom:8px;flex-wrap:wrap">
            ${NS.statusBadge(c.status)} ${NS.sevBadge(c.severity)}
            ${c.is_demo ? `<span class="tag-demo">${NS.esc(I18N.t("common.demo"))}</span>` : ""}
              ${c.citizen_reported_unsolved ? `<span class="citizen-report-badge">${NS.esc(I18N.t("dash.citizen_unsolved"))}</span>` : ""}
            ${c.ai_mode === "prototype" ? `<span class="tag-proto">${NS.esc(I18N.t("ai.proto"))}</span>` : ""}
          </div>
          ${c.citizen_reported_unsolved ? `<div class="alert alert-error citizen-report-alert"><strong>${NS.esc(I18N.t("dash.citizen_unsolved"))}</strong>${c.unsolved_feedback_note ? `<p>${NS.esc(I18N.t("dash.unsolved_note"))}: ${NS.esc(c.unsolved_feedback_note)}</p>` : ""}</div>` : ""}
          <div class="kv">
            <div class="k">${NS.esc(I18N.t("dash.label.id"))}</div><div class="v">${NS.esc(c.complaint_code)}</div>
            <div class="k">${NS.esc(I18N.t("dash.label.ai"))}</div><div class="v">${NS.esc(c.ai_detected_issue ? NS.issueLabel(c.ai_detected_issue) : "—")}${c.ai_confidence ? " (" + Math.round(c.ai_confidence) + "%)" : ""}</div>
            <div class="k">${NS.esc(I18N.t("ai.category"))}</div><div class="v">${NS.esc(I18N.tOr("cat." + c.category, c.category))}</div>
            <div class="k">${NS.esc(I18N.t("dash.label.description"))}</div><div class="v">${NS.esc(c.description || "—")}</div>
            <div class="k">${NS.esc(I18N.t("dash.label.gps"))}</div><div class="v">${c.latitude.toFixed(5)}, ${c.longitude.toFixed(5)}${c.gps_accuracy ? " (±" + Math.round(c.gps_accuracy) + "m)" : ""}</div>
            <div class="k">${NS.esc(I18N.t("dash.label.address"))}</div><div class="v">${NS.esc(c.address || "—")}</div>
            <div class="k">${NS.esc(I18N.t("dash.label.locality_taluk"))}</div><div class="v">${NS.esc(c.locality || "—")} / ${NS.esc(c.taluk || "—")}</div>
            <div class="k">${NS.esc(I18N.t("dash.label.zone_ward"))}</div><div class="v">${NS.esc(c.zone || "—")} / ${NS.esc(c.ward || "—")}</div>
            <div class="k">${NS.esc(I18N.t("dash.label.authority"))}</div><div class="v">${NS.esc(c.suggested_authority ? NS.authorityLabel(c.suggested_authority) : "—")}</div>
            <div class="k">${NS.esc(I18N.t("dash.label.citizen"))}</div><div class="v">${NS.esc(c.citizen_name || "—")} · ${NS.esc(c.citizen_mobile || "—")}</div>
          </div>
          <div class="field" style="margin-top:14px">
            <label>${NS.esc(I18N.t("act.status"))}</label>
            <select id="statusSel">${STATUSES.map((s) => `<option value="${NS.esc(s)}" ${s === c.status ? "selected" : ""}>${NS.esc(I18N.tOr("status." + s.replace(/\s+/g, ""), s))}</option>`).join("")}</select>
          </div>
          ${Auth.isAdmin() ? `<div class="field">
            <label for="volunteerSel">${NS.esc(I18N.t("dash.assign_volunteer"))}</label>
            <p class="small muted">${NS.esc(I18N.t("dash.assign_volunteer_hint"))}</p>
            ${volunteerLookupError ? `<div class="alert alert-error" role="alert">${NS.esc(volunteerLookupError)}</div>` : ""}
            <select id="volunteerSel">
              <option value="">${NS.esc(volunteerOptions ? I18N.t("dash.assign_volunteer_ph") : I18N.t("dash.no_verified_volunteers"))}</option>
              ${volunteerOptions}
            </select>
            <button class="btn btn-outline btn-sm" id="assignVolunteer" type="button" ${volunteerOptions ? "" : "disabled"}>${NS.esc(I18N.t("dash.assign_volunteer"))}</button>
          </div>` : ""}
          <div class="alert alert-info small">
            ${NS.esc(I18N.t("dash.repair_hint"))}
            <a class="btn btn-sm btn-primary" style="margin-left:8px" href="repair-verification.html?code=${encodeURIComponent(c.complaint_code)}">${NS.esc(I18N.t("dash.repair_evidence"))}</a>
          </div>
          <div class="field">
            <label>${NS.esc(I18N.t("act.remark"))} <span class="small muted">(${NS.esc(I18N.t("dash.reject_hint"))})</span></label>
            <textarea id="remarkBox" placeholder="${NS.esc(I18N.t("dash.remark_ph"))}"></textarea>
          </div>
          <button class="btn btn-primary" id="saveStatus">${NS.esc(I18N.t("common.save"))}</button>
        </div>
      </div>
      <h3 style="margin-top:20px">${NS.esc(I18N.t("dash.label.history"))}</h3>
      <ul class="timeline">
        ${(c.status_history || []).map((s) => `<li class="done"><span class="node">•</span>
          <div class="t-title">${NS.esc(I18N.tOr("status." + String(s.status).replace(/\s+/g, ""), s.status))} <span class="t-meta">· ${NS.esc(s.updated_by || "")}</span></div>
          <div class="t-meta">${NS.esc(NS.fmtDateTime(s.created_at))}</div>
          ${s.remarks ? `<div class="t-remark">${NS.esc(NS.remarkLabel(s.remarks))}</div>` : ""}</li>`).join("")}
      </ul>`;
    $("modalTitle").textContent = c.complaint_code;
    $("modal").classList.add("open");

    const mm = NSMap.markerMap("detailMap", { fit: false });
    mm.render([{ latitude: c.latitude, longitude: c.longitude, severity: c.severity, complaint_code: c.complaint_code }]);
    mm.leaflet.setView([c.latitude, c.longitude], 16);

    $("saveStatus").onclick = async () => {
      const status = $("statusSel").value;
      const remarks = $("remarkBox").value.trim();
      if (status === "Resolved") {
        location.href = `repair-verification.html?code=${encodeURIComponent(c.complaint_code)}`;
        return;
      }
      if (status === "Rejected" && !remarks) {
        NS.toast(I18N.t("dash.reject_hint"), "error");
        return;
      }
      const ok = await NS.confirm({
        message: I18N.tf("dash.confirm_status", { code: c.complaint_code, status: I18N.tOr("status." + status.replace(/\s+/g, ""), status) }),
      });
      if (!ok) return;
      const btn = $("saveStatus");
      const label = btn.textContent;
      btn.disabled = true;
      btn.textContent = I18N.t("dash.saving");
      const me = (window.Auth && Auth.account()) || {};
      try {
        await API.updateStatus(c.complaint_code, {
          status,
          remarks: remarks || null,
          updated_by: me.display_name || I18N.t("dash.label.authority"),
        });
        $("modal").classList.remove("open");
        NS.toast(I18N.t("dash.saved"), "success");
        load();
      } catch (e) {
        btn.disabled = false;
        btn.textContent = label;
        NS.toast(e.message || I18N.t("state.something_wrong"), "error", 6000);
      }
    };
    const assignButton = $("assignVolunteer");
    if (assignButton) {
      assignButton.onclick = async () => {
        const accountId = Number($("volunteerSel").value);
        if (!accountId) {
          NS.toast(I18N.t("dash.assign_volunteer_ph"), "error");
          return;
        }
        const ok = await NS.confirm({
          message: I18N.tf("dash.confirm_volunteer_assignment", { code: c.complaint_code }),
          title: I18N.t("dash.assign_volunteer"),
          confirmText: I18N.t("dash.assign_volunteer"),
        });
        if (!ok) return;
        assignButton.disabled = true;
        try {
          await API.repairAssign(c.complaint_code, {
            account_id: accountId,
            remarks: "Assigned to volunteer through the authority dashboard.",
          });
          NS.toast(I18N.t("dash.volunteer_assigned"), "success");
          await load();
          await openDetail(c.complaint_code);
        } catch (e) {
          assignButton.disabled = false;
          NS.toast(e.message || I18N.t("state.something_wrong"), "error", 6000);
        }
      };
    }
  }

  const CATS = ["Road", "Garbage", "Water", "Drainage", "Street Light", "Tree", "Public Safety", "Other"];
  const SEVS = ["High", "Medium", "Low"];
  function selectOptions(values, labelFn) {
    return `<option value="">${NS.esc(I18N.t("filter.all"))}</option>` +
      values.map((v) => `<option value="${NS.esc(v)}">${NS.esc(labelFn(v))}</option>`).join("");
  }

  /* Rebuilding a select keeps the citizen-facing choice: the same filter value
     must stay selected after a language switch or a status update. */
  function buildFilters(localities) {
    const defs = [
      ["fStatus", STATUSES, (v) => I18N.tOr("status." + v.replace(/\s+/g, ""), v)],
      ["fSeverity", SEVS, (v) => I18N.tOr("sev." + v, v)],
      ["fCategory", CATS, (v) => I18N.tOr("cat." + v, v)],
      ["fLocality", localities, (v) => v],
    ];
    defs.forEach(([id, values, labelFn]) => {
      const el = $(id);
      const keep = el.value;
      el.innerHTML = selectOptions(values, labelFn);
      el.value = keep;
      if (el.value !== keep) el.value = "";
    });
  }

  async function load() {
    try {
      const [admin, an] = await Promise.all([API.adminComplaints(), API.analytics()]);
      all = admin;
      statCards(an);
      localityOptions = [...new Set(admin.map((c) => c.locality).filter(Boolean))].sort();
      buildFilters(localityOptions);
      renderPriorityQueue();
      renderTable();
    } catch (e) {
      $("cards").innerHTML = `<div class="alert alert-error">${NS.esc(e.message || I18N.t("state.error.text"))}</div>`;
    }
  }

  /* ------------------------ urgent community reports ------------------------ */
  /* The authority queue is read from /api/admin/rapid-reports. Every cell shows
     what a real account recorded: `response_made` is true only when somebody
     accepted, and an escalated row is the server's own statement that the
     target passed with nobody having taken it. Nothing here promises that
     anyone was sent. */
  let urgent = [];
  let urgentTimer = null;

  function mmss(total) {
    const s = Math.max(0, Math.round(total));
    return String(Math.floor(s / 60)).padStart(2, "0") + ":" + String(s % 60).padStart(2, "0");
  }

  function targetCell(r) {
    if (r.response_made) {
      return `<span class="badge st-Resolved">${NS.esc(I18N.t("dash.urg_taken"))}</span>` +
        (r.acknowledged_at ? `<div class="small muted">${NS.esc(NS.fmtDateTime(r.acknowledged_at))}</div>` : "");
    }
    if (r.status === "Escalated") {
      return `<span class="badge st-Rejected">${NS.esc(I18N.t("dash.urg_missed"))}</span>`;
    }
    if (r.status === "Reported") {
      const left = r.seconds_remaining;
      return left > 0
        ? `<span class="badge st-InProgress">${NS.esc(I18N.tf("dash.urg_left", { time: mmss(left) }))}</span>`
        : `<span class="badge st-Rejected">${NS.esc(I18N.t("dash.urg_overdue"))}</span>`;
    }
    return `<span class="small muted">${NS.esc(I18N.t("common.not_available"))}</span>`;
  }

  function renderUrgent() {
    const body = $("urgBody");
    if (!urgent.length) {
      body.innerHTML = "";
      $("urgEmpty").classList.remove("hidden");
      return;
    }
    $("urgEmpty").classList.add("hidden");
    body.innerHTML = urgent.map((r) => `<tr>
        <td><strong>${NS.esc(r.response_code)}</strong>${r.is_demo ? ` <span class="tag-demo">${NS.esc(I18N.t("common.demo"))}</span>` : ""}</td>
        <td>${NS.esc(NS.fmtDateTime(r.created_at))}</td>
        <td>${NS.esc(I18N.tOr("rapid.kind." + r.kind, r.kind))}</td>
        <td class="small">${NS.esc((r.description || "").slice(0, 90))}</td>
        <td>${NS.esc(r.locality || r.address || "—")}</td>
        <td>${NS.statusBadge(r.status)}</td>
        <td>${targetCell(r)}</td>
        <td class="small">${NS.esc(r.assigned_name || I18N.t("common.not_available"))}${
          r.distance_km != null ? `<div class="small muted">${NS.esc(I18N.tf("resp.straight_line_value", { km: r.distance_km }))}</div>` : ""}</td>
        <td class="small">${NS.esc(r.reporter_name || "—")}${r.reporter_mobile ? `<div class="small muted">${NS.esc(r.reporter_mobile)}</div>` : ""}</td>
        <td><div class="row-actions">
          <button class="btn btn-sm btn-outline" data-urg="${NS.esc(r.response_code)}">${NS.esc(I18N.t("act.view"))}</button>
        </div></td></tr>`).join("");
    body.querySelectorAll("[data-urg]").forEach((b) =>
      b.addEventListener("click", () => openUrgent(b.dataset.urg)));
  }

  async function loadUrgent() {
    try {
      urgent = await API.adminRapidReports({ scope: $("urgScope").value });
    } catch (e) {
      $("urgBody").innerHTML = `<tr><td colspan="10" class="small">${NS.esc(e.message || I18N.t("state.error.text"))}</td></tr>`;
      return;
    }
    renderUrgent();
    /* Keep the countdown honest without hammering the API. */
    if (urgentTimer) clearInterval(urgentTimer);
    if (urgent.some((r) => r.status === "Reported")) {
      urgentTimer = setInterval(() => {
        urgent = urgent.map((r) => r.status === "Reported" && r.seconds_remaining != null
          ? Object.assign({}, r, { seconds_remaining: r.seconds_remaining - 20 })
          : r);
        renderUrgent();
      }, 20000);
    }
  }

  function openUrgent(code) {
    const r = urgent.find((x) => x.response_code === code);
    if (!r) return;
    const closed = r.status === "Cleared" || r.status === "Cancelled";
    $("modalTitle").textContent = r.response_code;
    $("modalBody").innerHTML = `
      <div class="grid grid-2" style="gap:20px">
        <div>
          <div style="display:flex;gap:8px;align-items:center;margin-bottom:8px;flex-wrap:wrap">
            ${NS.statusBadge(r.status)}
            ${r.is_demo ? `<span class="tag-demo">${NS.esc(I18N.t("common.demo"))}</span>` : ""}
          </div>
          <div class="kv">
            <div class="k">${NS.esc(I18N.t("resp.kind_label"))}</div><div class="v">${NS.esc(I18N.tOr("rapid.kind." + r.kind, r.kind))}</div>
            <div class="k">${NS.esc(I18N.t("dash.label.description"))}</div><div class="v">${NS.esc(r.description)}</div>
            <div class="k">${NS.esc(I18N.t("dash.label.gps"))}</div><div class="v">${Number(r.latitude).toFixed(5)}, ${Number(r.longitude).toFixed(5)}</div>
            <div class="k">${NS.esc(I18N.t("dash.label.locality_taluk"))}</div><div class="v">${NS.esc(r.locality || "—")} / ${NS.esc(r.taluk || "—")}</div>
            <div class="k">${NS.esc(I18N.t("dash.label.zone_ward"))}</div><div class="v">${NS.esc(r.zone || "—")} / ${NS.esc(r.ward || "—")}</div>
            <div class="k">${NS.esc(I18N.t("dash.label.citizen"))}</div><div class="v">${NS.esc(r.reporter_name || "—")} · ${NS.esc(r.reporter_mobile || "—")} ${NS.esc(r.reporter_email || "")}</div>
            <div class="k">${NS.esc(I18N.t("dash.urg_th.responder"))}</div><div class="v">${NS.esc(r.assigned_name || I18N.t("common.not_available"))}</div>
            <div class="k">${NS.esc(I18N.t("dash.urg_th.witnesses"))}</div><div class="v">${NS.esc(I18N.tf("resp.witnesses_value", { count: r.volunteers_notified }))}</div>
          </div>
          <p class="small muted">${NS.esc(I18N.t("dash.urg_privacy"))}</p>
        </div>
        <div>
          <div id="urgDetailMap" class="map-box" style="height:220px"></div>
          ${closed ? "" : `<div class="field" style="margin-top:14px">
            <label for="urgNote">${NS.esc(I18N.t("dash.urg_escalate"))}</label>
            <textarea id="urgNote" maxlength="500" placeholder="${NS.esc(I18N.t("dash.urg_note_ph"))}"></textarea>
            <button class="btn btn-outline" id="urgEscalateBtn" type="button">${NS.esc(I18N.t("dash.urg_escalate"))}</button>
            <p class="small muted">${NS.esc(I18N.t("dash.urg_escalate_hint"))}</p>
          </div>`}
        </div>
      </div>
      <h3 style="margin-top:20px">${NS.esc(I18N.t("dash.label.history"))}</h3>
      <ul class="timeline">
        ${(r.events || []).map((e) => `<li class="done"><span class="node">•</span>
          <div class="t-title">${NS.esc(I18N.tOr("status." + String(e.status).replace(/\s+/g, ""), e.status))}
            <span class="t-meta">· ${NS.esc(e.actor_label || "—")}${e.actor_role ? " (" + NS.esc(I18N.tOr("role." + e.actor_role, e.actor_role)) + ")" : ""}</span></div>
          <div class="t-meta">${NS.esc(NS.fmtDateTime(e.created_at))}</div>
          ${e.note ? `<div class="t-remark">${NS.esc(e.note)}</div>` : ""}</li>`).join("")}
      </ul>`;
    $("modal").classList.add("open");

    const mm = NSMap.markerMap("urgDetailMap", { fit: false });
    /* No severity is passed: a rapid report has no severity field, so the pin
       keeps the neutral colour instead of borrowing the red "High" marker. */
    mm.render([{ latitude: r.latitude, longitude: r.longitude, complaint_code: r.response_code }]);
    mm.leaflet.setView([r.latitude, r.longitude], 15);

    const btn = $("urgEscalateBtn");
    if (btn) btn.onclick = async () => {
      const ok = await NS.confirm({
        message: I18N.tf("dash.urg_escalate_confirm", { code: r.response_code }),
        title: I18N.t("dash.urg_escalate"),
        confirmText: I18N.t("dash.urg_escalate"),
        danger: true,
      });
      if (!ok) return;
      btn.disabled = true;
      try {
        await API.escalateRapidReport(r.response_code, $("urgNote").value.trim() || null);
        NS.toast(I18N.t("dash.urg_escalated_toast"), "success");
        $("modal").classList.remove("open");
        loadUrgent();
      } catch (e) {
        btn.disabled = false;
        NS.toast(e.message || I18N.t("state.something_wrong"), "error", 6000);
      }
    };
  }

  function init() {
    ["status", "severity", "category", "locality"].forEach((k) => {
      const el = $("f" + k[0].toUpperCase() + k.slice(1));
      el.addEventListener("change", (e) => { filters[k] = e.target.value; renderTable(); });
    });
    $("fSearch").addEventListener("input", (e) => { filters.q = e.target.value; renderTable(); });
    $("modalClose").addEventListener("click", () => $("modal").classList.remove("open"));
    $("modal").addEventListener("click", (e) => { if (e.target.id === "modal") $("modal").classList.remove("open"); });
    $("urgScope").addEventListener("change", loadUrgent);
    document.addEventListener("ns:rerender", () => {
      buildFilters(localityOptions);
      renderPriorityQueue();
      renderTable();
      loadUrgent();
    });
    load();
    loadUrgent();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
