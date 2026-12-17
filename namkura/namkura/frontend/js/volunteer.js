/* Namma Kural — volunteer console + citizen application.

   The page shows or hides itself from the role the SERVER gave the account
   (Auth.role() comes from the signed-in account's own /api/auth/me record), but
   hiding is comfort only: every call below is re-checked by the backend, and an
   application never changes a role.

   No status is produced here. Accepted / On scene / Cleared are the results of
   the volunteer pressing that button and the server writing the row — and the
   outcome note has to be the volunteer's own words. */
(function () {
  const $ = (id) => document.getElementById(id);
  const POLL_MS = 30000;

  const state = { me: null, pos: null, tasks: [], incidents: [], poller: null, busy: false };

  function kindLabel(kind) {
    return I18N.tOr("rapid.kind." + kind, kind);
  }

  function errText(e) {
    return e && e.message ? e.message : I18N.t("state.something_wrong");
  }

  function notice(html) {
    $("volNotice").innerHTML = html;
  }

  function stopPolling() {
    if (state.poller) { clearInterval(state.poller); state.poller = null; }
  }

  function startPolling() {
    stopPolling();
    state.poller = setInterval(() => {
      if (document.hidden || !state.me || !state.me.on_duty) return;
      loadIncidents();
      loadTasks();
    }, POLL_MS);
  }

  /* ----------------------------- citizen side ----------------------------- */
  const APP_STATUS = {
    pending: { cls: "alert-info", key: "vol.app_pending" },
    approved: { cls: "alert-success", key: "vol.app_approved" },
    rejected: { cls: "alert-error", key: "vol.app_rejected" },
  };

  function renderApplication(app) {
    const box = $("applyState");
    if (!app) {
      box.innerHTML = `<div class="alert alert-info">${NS.esc(I18N.t("vol.no_application"))}</div>`;
      $("withdrawInfo").classList.add("hidden");
      return;
    }
    const meta = APP_STATUS[app.status] || { cls: "alert-info", key: null };
    const lines = [
      `<div class="k">${NS.esc(I18N.t("common.status"))}</div>`,
      `<div class="v">${NS.esc(I18N.t(meta.key) || app.status)}</div>`,
      `<div class="k">${NS.esc(I18N.t("common.date"))}</div><div class="v">${NS.esc(NS.fmtDateTime(app.created_at))}</div>`,
      `<div class="k">${NS.esc(I18N.t("vol.service_area"))}</div><div class="v">${NS.esc(app.service_area || I18N.t("common.not_available"))}</div>`,
    ];
    if (app.review_note) {
      lines.push(`<div class="k">${NS.esc(I18N.t("vol.review_note"))}</div><div class="v">${NS.esc(app.review_note)}</div>`);
    }
    box.innerHTML =
      `<div class="alert ${meta.cls}">${NS.esc(I18N.t(meta.key) || app.status)}</div>` +
      `<div class="kv">${lines.join("")}</div>`;
    $("withdrawInfo").classList.remove("hidden");
    if (app.status !== "pending") $("applyBtn").disabled = true;
  }

  async function loadApplication() {
    try {
      renderApplication(await API.myVolunteerApplication());
    } catch (e) {
      if (e.code === "no_application") renderApplication(null);
      else notice(`<div class="alert alert-error">${NS.esc(errText(e))}</div>`);
    }
  }

  async function submitApplication() {
    const full_name = $("apName").value.trim();
    if (full_name.length < 2) {
      NS.toast(I18N.t("vol.need_name"), "error");
      return;
    }
    const payload = {
      full_name,
      mobile: $("apMobile").value.trim() || null,
      email: $("apEmail").value.trim() || null,
      service_area: $("apArea").value.trim() || null,
      reason: $("apReason").value.trim() || null,
    };
    const ok = await NS.confirm({
      title: I18N.t("vol.apply_btn"),
      message: I18N.t("vol.apply_confirm"),
    });
    if (!ok) return;
    setBusy(true);
    try {
      const app = await API.applyVolunteer(payload);
      notice(`<div class="alert alert-success">${NS.esc(I18N.t("vol.applied_toast"))}</div>`);
      await loadApplication();
      renderApplication(app);
    } catch (e) {
      NS.toast(errText(e), "error", 6000);
    } finally {
      setBusy(false);
    }
  }

  function setBusy(on) {
    state.busy = on;
    $("applyBtn").disabled = on;
  }

  /* ---------------------------- volunteer side ---------------------------- */
  async function fetchGps() {
    const pos = await GPS.getPosition();
    state.pos = { latitude: pos.latitude, longitude: pos.longitude, accuracy: pos.accuracy };
    return state.pos;
  }

  function renderMe(me) {
    state.me = me;
    $("onDuty").checked = !!me.on_duty;
    $("radius").value = String(Math.min(8, Math.max(1, Math.round(me.radius_km || 3))));
    $("dutyBadge").innerHTML = me.on_duty
      ? `<span class="badge st-OnScene">${NS.esc(I18N.t("vol.on_duty_now"))}</span>`
      : `<span class="badge st-Reported">${NS.esc(I18N.t("vol.off_duty"))}</span>`;

    $("verifLine").innerHTML = me.identity_verified
      ? `<span class="badge st-Resolved">✔ ${NS.esc(I18N.t("vol.identity_verified"))}</span>`
      : `<span class="badge st-Reported">${NS.esc(I18N.t("vol.identity_pending"))}</span>`;

    const bits = [];
    bits.push(I18N.tf("vol.task_counts", { open: me.open_tasks, done: me.completed_tasks }));
    bits.push(me.location_at
      ? I18N.tf("vol.last_shared", { at: NS.fmtDateTime(me.location_at) })
      : I18N.t("vol.location_not_shared"));
    $("locState").textContent = bits.join(" · ");
    $("shareLoc").checked = !!(me.latitude != null && me.location_at);
  }

  async function saveDuty() {
    const on_duty = $("onDuty").checked;
    const share_location = $("shareLoc").checked;
    const payload = {
      on_duty,
      share_location,
      radius_km: parseFloat($("radius").value),
    };
    if (share_location) {
      /* Coordinates are only attached when the volunteer knowingly opted in on
         this very action — the backend ignores any position it did not consent
         to, so a stale browser value cannot be pushed silently. */
      try {
        const pos = await fetchGps();
        payload.latitude = pos.latitude;
        payload.longitude = pos.longitude;
      } catch (err) {
        NS.toast(I18N.t("vol.gps_needed"), "error", 6000);
        return;
      }
    }
    $("dutyState").innerHTML = `<span class="small muted">${NS.esc(I18N.t("common.saving"))}</span>`;
    try {
      const me = await API.volunteerDuty(payload);
      renderMe(me);
      $("dutyState").innerHTML = `<div class="alert alert-success">${NS.esc(I18N.t("vol.duty_saved"))}</div>`;
      if (me.on_duty) { await loadIncidents(); startPolling(); } else stopPolling();
      if (Voice && Voice.isActive()) Voice.announce("vol.duty_saved");
    } catch (e) {
      $("dutyState").innerHTML = `<div class="alert alert-error">${NS.esc(errText(e))}</div>`;
    }
  }

  function incidentCard(r, isTask) {
    const actions = [];
    if (isTask) {
      if (r.status === "Acknowledged" || r.status === "Escalated") {
        actions.push(`<button class="btn btn-outline btn-sm" type="button" data-arrived="${NS.esc(r.response_code)}">${NS.esc(I18N.t("vol.btn_arrived"))}</button>`);
        if (r.complaint_code) {
          actions.push(`<a class="btn btn-primary btn-sm" href="repair-verification.html?code=${encodeURIComponent(r.complaint_code)}">${NS.esc(I18N.t("vol.open_repair"))}</a>`);
        } else {
          actions.push(`<button class="btn btn-primary btn-sm" type="button" data-clear="${NS.esc(r.response_code)}">${NS.esc(I18N.t("vol.btn_cleared"))}</button>`);
        }
      } else if (r.status === "On Scene") {
        if (r.complaint_code) {
          actions.push(`<a class="btn btn-primary btn-sm" href="repair-verification.html?code=${encodeURIComponent(r.complaint_code)}">${NS.esc(I18N.t("vol.open_repair"))}</a>`);
        } else {
          actions.push(`<button class="btn btn-primary btn-sm" type="button" data-clear="${NS.esc(r.response_code)}">${NS.esc(I18N.t("vol.btn_cleared"))}</button>`);
        }
      }
    } else if (r.status === "Reported" || r.status === "Escalated") {
      actions.push(`<button class="btn btn-primary btn-sm" type="button" data-accept="${NS.esc(r.response_code)}">${NS.esc(I18N.t("vol.btn_accept"))}</button>`);
    }
    const rows = [
      `<div class="k">${NS.esc(I18N.t("resp.kind_label"))}</div><div class="v">${NS.esc(kindLabel(r.kind))}</div>`,
      `<div class="k">${NS.esc(I18N.t("tbl.problem"))}</div><div class="v">${NS.esc(r.description)}</div>`,
      `<div class="k">${NS.esc(I18N.t("form.location"))}</div><div class="v">${NS.esc(r.locality || r.address || `${r.latitude}, ${r.longitude}`)}</div>`,
      `<div class="k">${NS.esc(I18N.t("common.status"))}</div><div class="v">${NS.statusBadge(r.status)}</div>`,
      `<div class="k">${NS.esc(I18N.t("common.created"))}</div><div class="v">${NS.esc(NS.fmtDateTime(r.created_at))}</div>`,
    ];
    if (r.distance_km != null) {
      rows.push(`<div class="k">${NS.esc(I18N.t("resp.straight_line"))}</div><div class="v">${NS.esc(I18N.tf("resp.straight_line_value", { km: r.distance_km }))}</div>`);
    }
    return `
      <div class="list-row">
        <div>
          <strong>${NS.esc(r.response_code)}</strong>
          <div class="kv" style="margin-top:6px">${rows.join("")}</div>
        </div>
        <div class="right">
          ${actions.join(" ")}
        </div>
      </div>`;
  }

  function emptyBox(el, titleKey, textKey) {
    el.innerHTML = `<div class="state-box"><div class="state-title">${NS.esc(I18N.t(titleKey))}</div>
      <p>${NS.esc(I18N.t(textKey))}</p></div>`;
  }

  async function loadTasks() {
    const el = $("taskList");
    try {
      state.tasks = await API.volunteerTasks();
    } catch (e) {
      el.innerHTML = `<div class="alert alert-error">${NS.esc(errText(e))}</div>`;
      return;
    }
    const active = state.tasks.filter((r) => r.status !== "Cleared" && r.status !== "Cancelled");
    if (!active.length) {
      emptyBox(el, "vol.tasks_empty_title", "vol.tasks_empty_text");
    } else {
      el.innerHTML = active.map((r) => incidentCard(r, true)).join("");
    }
    wire(el);
  }

  async function loadIncidents() {
    const el = $("incidentList");
    const params = {};
    const wantsNear = $("nearRadius").value === "near";
    if (wantsNear) {
      if (state.pos && state.pos.latitude != null) {
        params.latitude = state.pos.latitude;
        params.longitude = state.pos.longitude;
        params.radius_km = parseFloat($("radius").value) || 3;
      } else {
        el.innerHTML = `<div class="alert alert-warn">${NS.esc(I18N.t("vol.need_position"))}</div>`;
        return;
      }
    } else if (state.pos && state.pos.latitude != null) {
      /* Distance is still shown for sorting when the volunteer is willing to
         share, but the whole list stays visible — matching is never hidden. */
      params.latitude = state.pos.latitude;
      params.longitude = state.pos.longitude;
      params.radius_km = 50;
    }
    try {
      state.incidents = await API.volunteerIncidents(params);
    } catch (e) {
      el.innerHTML = `<div class="alert alert-error">${NS.esc(errText(e))}</div>`;
      return;
    }
    if (!state.incidents.length) {
      emptyBox(el, "vol.open_empty_title", "vol.open_empty_text");
    } else {
      el.innerHTML = state.incidents.map((r) => incidentCard(r, false)).join("") +
        `<p class="small muted">${NS.esc(I18N.t("vol.distance_caveat"))}</p>`;
    }
    wire(el);
  }

  function wire(el) {
    el.querySelectorAll("[data-accept]").forEach((b) =>
      b.addEventListener("click", () => act(b.dataset.accept, "accept")));
    el.querySelectorAll("[data-arrived]").forEach((b) =>
      b.addEventListener("click", () => act(b.dataset.arrived, "arrived")));
    el.querySelectorAll("[data-clear]").forEach((b) =>
      b.addEventListener("click", () => act(b.dataset.clear, "clear")));
  }

  /* The clear step needs the volunteer's own sentence about what happened, so
     it is collected before the call instead of being invented afterwards. */
  function askNote(kind, code) {
    return new Promise((resolve) => {
      const backdrop = document.createElement("div");
      backdrop.className = "modal-backdrop open";
      const title = I18N.t(kind === "clear" ? "vol.note_title_clear" : "vol.note_title_arrived");
      const hint = I18N.t(kind === "clear" ? "vol.note_hint_clear" : "vol.note_hint_arrived");
      backdrop.innerHTML = `<div class="modal" role="dialog" aria-modal="true" aria-labelledby="vNoteTitle" style="max-width:480px">
        <div class="modal-head"><h3 id="vNoteTitle" style="margin:0;font-size:1.05rem">${NS.esc(title)}</h3>
          <button class="modal-close" type="button" data-x aria-label="${NS.esc(I18N.t("common.close"))}">&times;</button></div>
        <div class="modal-body"><p class="small muted">${NS.esc(code)} — ${NS.esc(hint)}</p>
          <textarea id="vNote" rows="3" maxlength="500" style="width:100%"></textarea></div>
        <div class="modal-body" style="padding-top:0;display:flex;gap:10px;justify-content:flex-end">
          <button class="btn btn-ghost" type="button" data-cancel>${NS.esc(I18N.t("common.cancel"))}</button>
          <button class="btn btn-primary" type="button" data-ok>${NS.esc(I18N.t("vol.record"))}</button>
        </div></div>`;
      document.body.appendChild(backdrop);
      const note = backdrop.querySelector("#vNote");
      const prev = document.activeElement;
      function close(value) {
        document.removeEventListener("keydown", onKey, true);
        backdrop.remove();
        if (prev && prev.focus) prev.focus();
        resolve(value);
      }
      function onKey(e) {
        if (e.key === "Escape") { e.preventDefault(); close(null); }
      }
      backdrop.addEventListener("click", (e) => { if (e.target === backdrop) close(null); });
      backdrop.querySelector("[data-x]").addEventListener("click", () => close(null));
      backdrop.querySelector("[data-cancel]").addEventListener("click", () => close(null));
      backdrop.querySelector("[data-ok]").addEventListener("click", () => close(note.value.trim()));
      document.addEventListener("keydown", onKey, true);
      note.focus();
    });
  }

  async function act(code, kind) {
    if (kind === "clear") {
      const note = await askNote("clear", code);
      if (note == null) return;
      if (note.length < 5) { NS.toast(I18N.t("vol.need_outcome"), "error"); return; }
      const ok = await NS.confirm({
        title: I18N.t("vol.btn_cleared"),
        message: I18N.tf("vol.clear_confirm", { code }),
        confirmText: I18N.t("vol.btn_cleared"),
      });
      if (!ok) return;
      try {
        await API.clearRapidReport(code, note);
        NS.toast(I18N.t("vol.cleared_toast"), "success");
        await Promise.all([loadTasks(), loadIncidents()]);
      } catch (e) {
        NS.toast(errText(e), "error", 6000);
      }
      return;
    }

    if (kind === "arrived") {
      const ok = await NS.confirm({
        title: I18N.t("vol.btn_arrived"),
        message: I18N.tf("vol.arrived_confirm", { code }),
        confirmText: I18N.t("vol.btn_arrived"),
      });
      if (!ok) return;
      try {
        const r = await API.arrivedRapidReport(code, null);
        NS.toast(I18N.tf("vol.arrived_toast", { code: r.response_code }), "success");
        await Promise.all([loadTasks(), loadIncidents()]);
      } catch (e) {
        NS.toast(errText(e), "error", 6000);
      }
      return;
    }

    /* Accepting a task is a consequential action, so it is confirmed first and
       the duty state is checked locally only to warn — the server decides. */
    if (!state.me || !state.me.on_duty) {
      NS.toast(I18N.t("vol.go_on_duty_first"), "error", 6000);
      return;
    }
    const ok = await NS.confirm({
      title: I18N.t("vol.btn_accept"),
      message: I18N.tf("vol.accept_confirm", { code }),
      confirmText: I18N.t("vol.btn_accept"),
    });
    if (!ok) return;
    try {
      const r = await API.acknowledgeRapidReport(code, null);
      NS.toast(I18N.tf("vol.accepted_toast", { code: r.response_code }), "success");
      await Promise.all([loadTasks(), loadIncidents()]);
    } catch (e) {
      NS.toast(errText(e), "error", 6000);
    }
  }

  /* ------------------------------- routing ------------------------------- */
  function layout() {
    const role = Auth.role();
    $("applySection").classList.toggle("hidden", role !== "citizen");
    $("staffNote").classList.toggle("hidden", !(Auth.isStaff() && role !== "volunteer"));
    $("consoleSection").classList.toggle("hidden", role !== "volunteer");
    return role;
  }

  async function loadConsole() {
    try {
      const me = await API.volunteerMe();
      renderMe(me);
      if ($("shareLoc").checked && !state.pos) {
        try { await fetchGps(); } catch (e) { /* opted in earlier; no fresh fix */ }
      }
      await Promise.all([loadTasks(), loadIncidents()]);
      if (me.on_duty) startPolling();
    } catch (e) {
      notice(`<div class="alert alert-error">${NS.esc(errText(e))}</div>`);
    }
  }

  function init() {
    const role = layout();
    $("applyBtn").addEventListener("click", submitApplication);
    $("withdrawInfo").addEventListener("click", loadApplication);
    $("saveDuty").addEventListener("click", saveDuty);
    $("reloadTasks").addEventListener("click", loadTasks);
    $("reloadIncidents").addEventListener("click", loadIncidents);
    $("nearRadius").addEventListener("change", loadIncidents);
    $("shareLoc").addEventListener("change", async (e) => {
      if (!e.target.checked) { state.pos = null; return; }
      /* Asking for a position is a deliberate act, so the browser prompt fires
         only now — never on page load. */
      try {
        await fetchGps();
        NS.toast(I18N.t("vol.position_ready"), "success");
      } catch (err) {
        e.target.checked = false;
        NS.toast(I18N.t("vol.gps_needed"), "error", 6000);
      }
    });
    document.addEventListener("ns:rerender", () => {
      if (role === "volunteer") loadConsole();
      else if (role === "citizen") loadApplication();
    });
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden && role === "volunteer" && state.me && state.me.on_duty) {
        loadIncidents();
        loadTasks();
      }
    });

    if (role === "volunteer") loadConsole();
    else if (role === "citizen") loadApplication();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
