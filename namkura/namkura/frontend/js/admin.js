/* Namma Kural — Admin: department routing, locality reference, account roles, audit trail.
   Every mutation asks for confirmation first and reports the server's real outcome. */
(function () {
  const $ = (id) => document.getElementById(id);
  const CATS = ["Road", "Garbage", "Water", "Drainage", "Street Light", "Tree", "Public Safety", "Other"];
  const ROLE_ORDER = ["citizen", "volunteer", "gov_staff", "project_manager", "admin"];

  const catLabel = (c) => I18N.tOr("cat." + c, c);
  const roleLabel = (r) => I18N.tOr("role." + r, r);

  function catOptions(sel) {
    return CATS.map(
      (c) => `<option value="${NS.esc(c)}" ${c === sel ? "selected" : ""}>${NS.esc(catLabel(c))}</option>`
    ).join("");
  }

  function roleOptions(sel) {
    return ROLE_ORDER.map(
      (r) => `<option value="${r}" ${r === sel ? "selected" : ""}>${NS.esc(roleLabel(r))}</option>`
    ).join("");
  }

  function rowMessage(tbody, colspan, text, cls) {
    tbody.innerHTML = `<tr><td colspan="${colspan}" class="${cls || "small muted"}">${NS.esc(text)}</td></tr>`;
  }

  async function withState(tbody, colspan, emptyKey, load) {
    rowMessage(tbody, colspan, I18N.t("state.loading"));
    try {
      const rows = await load();
      if (!rows.length) rowMessage(tbody, colspan, I18N.t(emptyKey), "small muted");
      return rows;
    } catch (e) {
      rowMessage(tbody, colspan, e.message || I18N.t("state.error.text"), "small");
      return null;
    }
  }

  /* ------------------------------ departments ------------------------------ */
  async function loadDepartments() {
    const body = $("deptBody");
    const rows = await withState(body, 5, "state.empty.title", () => API.listDepartments());
    if (!rows || !rows.length) return;
    body.innerHTML = rows
      .map(
        (d) => `<tr>
          <td>${NS.esc(d.name)}</td>
          <td>${NS.esc(catLabel(d.category))}</td>
          <td class="small">${NS.esc(d.description || I18N.t("common.not_available"))}</td>
          <td>${d.active ? NS.esc(I18N.t("admin.enabled")) : NS.esc(I18N.t("admin.disabled"))}</td>
          <td><div class="row-actions">
            <button class="btn btn-sm btn-outline" data-edit="${d.id}">${NS.esc(I18N.t("common.edit"))}</button>
            <button class="btn btn-sm btn-ghost" data-del="${d.id}">${NS.esc(I18N.t("common.delete"))}</button>
          </div></td></tr>`
      )
      .join("");
    body.querySelectorAll("[data-edit]").forEach((b) =>
      b.addEventListener("click", () => editDept(rows.find((r) => r.id == b.dataset.edit)))
    );
    body.querySelectorAll("[data-del]").forEach((b) =>
      b.addEventListener("click", () => removeDept(rows.find((r) => r.id == b.dataset.del)))
    );
  }

  async function removeDept(d) {
    if (!d) return;
    const ok = await NS.confirm({
      message: I18N.tf("admin.delete_department", { name: d.name }),
      title: I18N.t("common.delete"),
      confirmText: I18N.t("common.delete"),
      danger: true,
    });
    if (!ok) return;
    try {
      await API.deleteDepartment(d.id);
      NS.toast(I18N.t("admin.deleted"), "success");
      loadDepartments();
    } catch (e) {
      NS.toast(e.message || I18N.t("state.something_wrong"), "error", 6000);
    }
  }

  function deptFormHtml(d) {
    return `
      <input type="hidden" id="d_id" value="${d.id || ""}"/>
      <div class="field"><label for="d_name">${NS.esc(I18N.t("admin.field.name"))}</label>
        <input type="text" id="d_name" value="${NS.esc(d.name)}"/></div>
      <div class="field"><label for="d_cat">${NS.esc(I18N.t("admin.field.category"))}</label>
        <select id="d_cat">${catOptions(d.category)}</select></div>
      <div class="field"><label for="d_desc">${NS.esc(I18N.t("admin.field.description"))}</label>
        <textarea id="d_desc">${NS.esc(d.description || "")}</textarea></div>
      <label class="checkbox-row"><input type="checkbox" id="d_active" ${d.active ? "checked" : ""}/> ${NS.esc(
        I18N.t("admin.field.active")
      )}</label>
      <div class="form-actions">
        <button class="btn btn-primary" id="d_save">${NS.esc(I18N.t("common.save"))}</button>
        <button class="btn btn-ghost" id="d_cancel">${NS.esc(I18N.t("common.cancel"))}</button>
      </div>`;
  }

  function editDept(d) {
    d = d || { name: "", category: "Road", description: "", active: true };
    $("deptForm").innerHTML = deptFormHtml(d);
    $("d_save").onclick = async () => {
      const btn = $("d_save");
      btn.disabled = true;
      try {
        await API.upsertDepartment($("d_id").value || null, {
          name: $("d_name").value.trim(),
          category: $("d_cat").value,
          description: $("d_desc").value.trim(),
          active: $("d_active").checked,
        });
        $("deptForm").innerHTML = "";
        NS.toast(I18N.t("admin.saved"), "success");
        loadDepartments();
      } catch (e) {
        btn.disabled = false;
        NS.toast(e.message || I18N.t("state.something_wrong"), "error", 6000);
      }
    };
    $("d_cancel").onclick = () => ($("deptForm").innerHTML = "");
  }

  /* ------------------------------- locations ------------------------------- */
  async function loadLocations() {
    const body = $("locBody");
    const rows = await withState(body, 6, "state.empty.title", () => API.listLocations());
    if (!rows || !rows.length) return;
    body.innerHTML = rows
      .map(
        (l) => `<tr>
          <td>${NS.esc(l.locality)}</td>
          <td>${NS.esc(l.taluk || I18N.t("common.not_available"))}</td>
          <td>${NS.esc(l.zone || I18N.t("common.not_available"))}</td>
          <td>${NS.esc(l.ward || I18N.t("common.not_available"))}</td>
          <td class="small">${l.latitude.toFixed(4)}, ${l.longitude.toFixed(4)}</td>
          <td><div class="row-actions">
            <button class="btn btn-sm btn-outline" data-edit="${l.id}">${NS.esc(I18N.t("common.edit"))}</button>
            <button class="btn btn-sm btn-ghost" data-del="${l.id}">${NS.esc(I18N.t("common.delete"))}</button>
          </div></td></tr>`
      )
      .join("");
    body.querySelectorAll("[data-edit]").forEach((b) =>
      b.addEventListener("click", () => editLoc(rows.find((r) => r.id == b.dataset.edit)))
    );
    body.querySelectorAll("[data-del]").forEach((b) =>
      b.addEventListener("click", () => removeLoc(rows.find((r) => r.id == b.dataset.del)))
    );
  }

  async function removeLoc(l) {
    if (!l) return;
    const ok = await NS.confirm({
      message: I18N.tf("admin.delete_locality", { name: l.locality }),
      title: I18N.t("common.delete"),
      confirmText: I18N.t("common.delete"),
      danger: true,
    });
    if (!ok) return;
    try {
      await API.deleteLocation(l.id);
      NS.toast(I18N.t("admin.deleted"), "success");
      loadLocations();
    } catch (e) {
      NS.toast(e.message || I18N.t("state.something_wrong"), "error", 6000);
    }
  }

  function locFormHtml(l) {
    return `
      <input type="hidden" id="l_id" value="${l.id || ""}"/>
      <div class="form-row">
        <div class="field"><label for="l_locality">${NS.esc(I18N.t("admin.field.locality"))}</label>
          <input type="text" id="l_locality" value="${NS.esc(l.locality)}"/></div>
        <div class="field"><label for="l_ward">${NS.esc(I18N.t("admin.field.ward"))}</label>
          <input type="text" id="l_ward" value="${NS.esc(l.ward || "")}"/></div>
      </div>
      <div class="form-row">
        <div class="field"><label for="l_taluk">${NS.esc(I18N.t("admin.field.taluk"))}</label>
          <input type="text" id="l_taluk" value="${NS.esc(l.taluk || "")}"/></div>
        <div class="field"><label for="l_zone">${NS.esc(I18N.t("admin.field.zone"))}</label>
          <input type="text" id="l_zone" value="${NS.esc(l.zone || "")}"/></div>
      </div>
      <div class="form-row">
        <div class="field"><label for="l_lat">${NS.esc(I18N.t("admin.field.latitude"))}</label>
          <input type="number" step="0.00001" id="l_lat" value="${l.latitude}"/></div>
        <div class="field"><label for="l_lon">${NS.esc(I18N.t("admin.field.longitude"))}</label>
          <input type="number" step="0.00001" id="l_lon" value="${l.longitude}"/></div>
      </div>
      <div class="form-actions">
        <button class="btn btn-primary" id="l_save">${NS.esc(I18N.t("common.save"))}</button>
        <button class="btn btn-ghost" id="l_cancel">${NS.esc(I18N.t("common.cancel"))}</button>
      </div>`;
  }

  function editLoc(l) {
    l = l || {
      locality: "", taluk: "Sholinganallur", zone: "Zone XV - Sholinganallur",
      ward: "", latitude: 12.916, longitude: 80.221,
    };
    $("locForm").innerHTML = locFormHtml(l);
    $("l_save").onclick = async () => {
      const btn = $("l_save");
      const lat = parseFloat($("l_lat").value);
      const lon = parseFloat($("l_lon").value);
      if (!Number.isFinite(lat) || !Number.isFinite(lon)) {
        NS.toast(I18N.t("form.invalid_coordinates"), "error", 6000);
        return;
      }
      btn.disabled = true;
      try {
        await API.upsertLocation($("l_id").value || null, {
          locality: $("l_locality").value.trim(),
          taluk: $("l_taluk").value.trim(),
          district: "Chennai",
          zone: $("l_zone").value.trim(),
          ward: $("l_ward").value.trim() || null,
          latitude: lat,
          longitude: lon,
        });
        $("locForm").innerHTML = "";
        NS.toast(I18N.t("admin.saved"), "success");
        loadLocations();
      } catch (e) {
        btn.disabled = false;
        NS.toast(e.message || I18N.t("state.something_wrong"), "error", 6000);
      }
    };
    $("l_cancel").onclick = () => ($("locForm").innerHTML = "");
  }

  /* ------------------------------ account roles ----------------------------- */
  async function loadAccounts() {
    const body = $("accountBody");
    const me = (window.Auth && Auth.account()) || {};
    let res;
    rowMessage(body, 6, I18N.t("state.loading"));
    try {
      res = await API.listAccounts();
    } catch (e) {
      rowMessage(body, 6, e.message || I18N.t("state.error.text"), "small");
      return;
    }
    const rows = (res && res.accounts) || [];
    if (!rows.length) {
      rowMessage(body, 6, I18N.t("admin.no_accounts"), "small muted");
      return;
    }
    body.innerHTML = rows
      .map((a) => {
        const isSelf = a.id === me.id;
        return `<tr>
          <td>${NS.esc(a.display_name || I18N.t("common.not_available"))}${
          isSelf ? ` <span class="pill">${NS.esc(I18N.t("account.you"))}</span>` : ""
        }</td>
          <td>${
            isSelf
              ? NS.esc(roleLabel(a.role))
              : `<select data-role-for="${a.id}" aria-label="${NS.esc(I18N.t("admin.th.role"))}">${roleOptions(a.role)}</select>`
          }</td>
          <td class="small">${NS.esc(a.email || I18N.t("common.not_available"))}</td>
          <td class="small">${NS.esc(a.mobile || I18N.t("common.not_available"))}</td>
          <td class="small">${NS.esc(NS.fmtDate(a.created_at))}</td>
          <td><div class="row-actions">
            ${
              isSelf
                ? `<button class="btn btn-sm btn-ghost" disabled>${NS.esc(I18N.t("admin.save_role"))}</button>`
                : `<button class="btn btn-sm btn-outline" data-role="${a.id}">${NS.esc(I18N.t("admin.save_role"))}</button>`
            }
            ${
              isSelf
                ? ""
                : `<button class="btn btn-sm ${a.is_active ? "btn-ghost" : "btn-outline"}" data-active="${a.id}" data-next="${
                    a.is_active ? "false" : "true"
                  }">${NS.esc(I18N.t(a.is_active ? "admin.disable" : "admin.enable"))}</button>`
            }
          </div></td></tr>`;
      })
      .join("");

    body.querySelectorAll("[data-role]").forEach((b) =>
      b.addEventListener("click", async () => {
        const id = Number(b.dataset.role);
        const account = rows.find((r) => r.id === id);
        const select = body.querySelector(`[data-role-for="${id}"]`);
        const next = select && select.value;
        if (!account || !next || next === account.role) {
          NS.toast(I18N.t("err.nothing_to_update"), "info");
          return;
        }
        const ok = await NS.confirm({
          message: I18N.tf("admin.confirm_role", { name: account.display_name, role: roleLabel(next) }),
        });
        if (!ok) return;
        b.disabled = true;
        API.updateAccount(id, { role: next })
          .then(() => {
            NS.toast(I18N.t("admin.role_changed"), "success");
            return loadAccounts();
          })
          .catch((e) => {
            b.disabled = false;
            NS.toast(e.message || I18N.t("state.something_wrong"), "error", 6000);
          });
      })
    );
    body.querySelectorAll("[data-active]").forEach((b) =>
      b.addEventListener("click", async () => {
        const id = Number(b.dataset.active);
        const next = b.dataset.next === "true";
        const account = rows.find((r) => r.id === id);
        if (!account) return;
        const text = next
          ? I18N.tf("admin.confirm_enable", { name: account.display_name })
          : I18N.tf("admin.confirm_disable", { name: account.display_name });
        const ok = await NS.confirm({ message: text, danger: !next });
        if (!ok) return;
        b.disabled = true;
        API.updateAccount(id, { is_active: next })
          .then(() => {
            NS.toast(I18N.t("admin.saved"), "success");
            return loadAccounts();
          })
          .catch((e) => {
            b.disabled = false;
            NS.toast(e.message || I18N.t("state.something_wrong"), "error", 6000);
          });
      })
    );
  }

  /* -------------------------------- audit log ------------------------------- */
  async function loadAudit() {
    const body = $("auditBody");
    let res;
    rowMessage(body, 4, I18N.t("state.loading"));
    try {
      res = await API.auditLogs({ limit: 50 });
    } catch (e) {
      rowMessage(body, 4, e.message || I18N.t("state.error.text"), "small");
      return;
    }
    const events = (res && res.events) || [];
    if (!events.length) {
      rowMessage(body, 4, I18N.t("admin.no_audit"), "small muted");
      return;
    }
    body.innerHTML = events
      .map(
        (ev) => `<tr>
          <td class="small">${NS.esc(NS.fmtDateTime(ev.created_at))}</td>
          <td class="small">${NS.esc(ev.actor_label || I18N.t("common.not_available"))}${
          ev.role ? ` · ${NS.esc(roleLabel(ev.role))}` : ""
        }</td>
          <td class="small mono">${NS.esc(ev.action)}</td>
          <td class="small">${NS.esc(ev.entity_type || "—")}${
          ev.entity_id ? ` #${NS.esc(String(ev.entity_id))}` : ""
        }</td></tr>`
      )
      .join("");
  }

  /* -------------------------- volunteer applications ------------------------- */
  /* The role change happens on the server, in this one call, and only for an
     account that is still a citizen. Nothing here assumes approval succeeded —
     the row is re-read from the API afterwards. */
  async function loadApplications() {
    const body = $("appBody");
    const rows = await withState(body, 7, "admin.no_applications",
      () => API.adminVolunteerApplications($("appStatus").value));
    if (!rows || !rows.length) return;
    const appLabel = (s) => I18N.tOr("adm.app." + s, s);
    body.innerHTML = rows.map((a) => `<tr>
        <td>${NS.esc(a.full_name)}${a.account_id ? ` <span class="small muted">#${NS.esc(String(a.account_id))}</span>` : ""}</td>
        <td class="small">${NS.esc(a.service_area || I18N.t("common.not_available"))}</td>
        <td class="small">${NS.esc(a.mobile || a.email || I18N.t("common.not_available"))}</td>
        <td class="small">${NS.esc(a.reason || I18N.t("common.not_available"))}</td>
        <td><span class="badge ${a.status === "approved" ? "st-Resolved" : a.status === "rejected" ? "st-Rejected" : "st-InProgress"}">${NS.esc(appLabel(a.status))}</span>
          ${a.review_note ? `<div class="small muted">${NS.esc(a.review_note)}</div>` : ""}</td>
        <td class="small">${NS.esc(NS.fmtDate(a.created_at))}</td>
        <td>${a.status === "pending" ? `<div class="row-actions">
            <input type="text" maxlength="500" data-note-for="${a.id}"
              aria-label="${NS.esc(I18N.t("adm.review_note"))}"
              placeholder="${NS.esc(I18N.t("adm.review_note_ph"))}" />
            <button class="btn btn-sm btn-outline" data-approve="${a.id}">${NS.esc(I18N.t("adm.approve"))}</button>
            <button class="btn btn-sm btn-ghost" data-reject="${a.id}">${NS.esc(I18N.t("adm.reject"))}</button>
          </div>` : `<span class="small muted">${NS.esc(NS.fmtDateTime(a.reviewed_at || a.created_at))}</span>`}</td></tr>`).join("");

    const noteFor = (id) => {
      const el = body.querySelector(`[data-note-for="${id}"]`);
      return el ? el.value.trim() || null : null;
    };
    body.querySelectorAll("[data-approve]").forEach((b) =>
      b.addEventListener("click", async () => {
        const id = Number(b.dataset.approve);
        const row = rows.find((r) => r.id === id);
        const ok = await NS.confirm({
          message: I18N.tf("adm.confirm_approve", { name: row ? row.full_name : id }),
          title: I18N.t("adm.approve"),
          confirmText: I18N.t("adm.approve"),
        });
        if (!ok) return;
        b.disabled = true;
        try {
          await API.reviewVolunteerApplication(id, "approve", noteFor(id));
          NS.toast(I18N.t("adm.approved_toast"), "success");
        } catch (e) {
          NS.toast(e.message || I18N.t("state.something_wrong"), "error", 6000);
        }
        loadApplications();
        loadRoster();
      }));
    body.querySelectorAll("[data-reject]").forEach((b) =>
      b.addEventListener("click", async () => {
        const id = Number(b.dataset.reject);
        const row = rows.find((r) => r.id === id);
        const ok = await NS.confirm({
          message: I18N.tf("adm.confirm_reject", { name: row ? row.full_name : id }),
          title: I18N.t("adm.reject"),
          confirmText: I18N.t("adm.reject"),
          danger: true,
        });
        if (!ok) return;
        b.disabled = true;
        try {
          await API.reviewVolunteerApplication(id, "reject", noteFor(id));
          NS.toast(I18N.t("adm.rejected_toast"), "success");
        } catch (e) {
          NS.toast(e.message || I18N.t("state.something_wrong"), "error", 6000);
        }
        loadApplications();
      }));
  }

  /* ------------------------------ volunteer roster ---------------------------- */
  async function loadRoster() {
    const body = $("rosterBody");
    const rows = await withState(body, 6, "admin.no_volunteers", () => API.adminVolunteers());
    if (!rows || !rows.length) return;
    body.innerHTML = rows.map((v) => `<tr>
        <td>${NS.esc(v.display_name || I18N.t("common.not_available"))} <span class="small muted">#${NS.esc(String(v.account_id))}</span></td>
        <td class="small">${NS.esc(v.service_area || I18N.t("common.not_available"))}</td>
        <td class="small">${v.on_duty
          ? `<span class="badge st-OnScene">${NS.esc(I18N.t("adm.on_duty_now"))}</span> <span class="muted">${NS.esc(NS.fmtDateTime(v.duty_since))}</span>`
          : NS.esc(I18N.t("adm.off_duty"))}</td>
        <td class="small">${NS.esc(I18N.tf("vol.task_counts", { open: v.open_tasks, done: v.completed_tasks }))}</td>
        <td class="small">${v.identity_verified
          ? `✔ ${NS.esc(I18N.t("vol.identity_verified"))}`
          : NS.esc(I18N.t("adm.not_checked"))}</td>
        <td>${v.identity_verified ? `<span class="small muted">${NS.esc(I18N.t("adm.verified_already"))}</span>`
          : `<div class="row-actions">
              <input type="text" maxlength="500" data-vnote="${v.account_id}"
                aria-label="${NS.esc(I18N.t("adm.verify_note"))}"
                placeholder="${NS.esc(I18N.t("adm.verify_note_ph"))}" />
              <button class="btn btn-sm btn-outline" data-verify="${v.account_id}">${NS.esc(I18N.t("adm.mark_verified"))}</button>
            </div>`}</td></tr>`).join("");

    body.querySelectorAll("[data-verify]").forEach((b) =>
      b.addEventListener("click", async () => {
        const id = Number(b.dataset.verify);
        const noteEl = body.querySelector(`[data-vnote="${id}"]`);
        const note = noteEl ? noteEl.value.trim() || null : null;
        const ok = await NS.confirm({
          message: I18N.t("adm.confirm_verify"),
          title: I18N.t("adm.mark_verified"),
          confirmText: I18N.t("adm.mark_verified"),
        });
        if (!ok) return;
        b.disabled = true;
        try {
          await API.verifyVolunteer(id, note);
          NS.toast(I18N.t("adm.verified_toast"), "success");
        } catch (e) {
          NS.toast(e.message || I18N.t("state.something_wrong"), "error", 6000);
        }
        loadRoster();
      }));
  }

  /* ------------------------- transparency publication ------------------------ */
  /* This card holds four switches and one number. It cannot enter a figure, so
     there is nothing on the admin page that could be used to make the public
     scorecard say something the data does not support. */
  let publication = null;

  function setNotice(text, type) {
    $("tpSetNotice").innerHTML = text
      ? `<div class="alert alert-${type}" role="${type === "error" ? "alert" : "status"}">${NS.esc(text)}</div>`
      : "";
  }

  const pick = (p) => ({
    published: !!p.published,
    window_days: Number(p.window_days),
    show_departments: !!p.show_departments,
    show_areas: !!p.show_areas,
    show_trends: !!p.show_trends,
  });

  function formValues() {
    const days = Math.trunc(Number($("tpWindow").value));
    if (!Number.isFinite(days) || days < 7 || days > 730) return null;
    return {
      published: $("tpPublished").checked,
      window_days: days,
      show_departments: $("tpDepts").checked,
      show_areas: $("tpAreas").checked,
      show_trends: $("tpTrends").checked,
    };
  }

  function paintPublication() {
    $("tpPublished").checked = !!publication.published;
    $("tpDepts").checked = !!publication.show_departments;
    $("tpAreas").checked = !!publication.show_areas;
    $("tpTrends").checked = !!publication.show_trends;
    $("tpWindow").value = String(publication.window_days);
    $("tpSetUpdated").innerHTML = [
      ["admin.tp_updated", publication.updated_at
        ? NS.esc(NS.fmtDateTime(publication.updated_at))
        : NS.esc(I18N.t("admin.tp_never"))],
      ["admin.tp_state", NS.esc(I18N.t(publication.published ? "admin.tp_is_published" : "admin.tp_is_closed"))],
    ]
      .map(([k, v]) => `<div class="k">${NS.esc(I18N.t(k))}</div><div class="v">${v}</div>`)
      .join("");
  }

  async function loadPublication() {
    try {
      publication = await API.transparencySettings();
      paintPublication();
      return true;
    } catch (e) {
      setNotice(e.message || I18N.t("state.something_wrong"), "error");
      return false;
    }
  }

  async function savePublication() {
    setNotice("");
    const values = formValues();
    if (!values) {
      setNotice(I18N.t("admin.tp_need_window"), "error");
      return;
    }
    if (publication && JSON.stringify(values) === JSON.stringify(pick(publication))) {
      // Say so instead of writing the same values back and calling it a change.
      setNotice(I18N.t("admin.tp_no_change"), "info");
      return;
    }
    const ok = await NS.confirm({
      title: I18N.t("admin.tp_save_title"),
      message: I18N.tf("admin.tp_confirm", {
        days: values.window_days,
        state: I18N.t(values.published ? "admin.tp_is_published" : "admin.tp_is_closed"),
        depts: I18N.t(values.show_departments ? "common.yes" : "common.no"),
        areas: I18N.t(values.show_areas ? "common.yes" : "common.no"),
        trends: I18N.t(values.show_trends ? "common.yes" : "common.no"),
      }),
      confirmText: I18N.t("common.save"),
    });
    if (!ok) return;
    const btn = $("tpSave");
    btn.disabled = true;
    try {
      publication = await API.saveTransparencySettings(values);
      paintPublication();
      setNotice(I18N.t("admin.tp_saved"), "success");
    } catch (e) {
      setNotice(e.message || I18N.t("state.something_wrong"), "error");
    } finally {
      btn.disabled = false;
    }
  }

  function init() {
    $("addDept").addEventListener("click", () => editDept(null));
    $("addLoc").addEventListener("click", () => editLoc(null));
    $("appStatus").addEventListener("change", loadApplications);
    $("reloadRoster").addEventListener("click", loadRoster);
    $("tpSave").addEventListener("click", savePublication);
    document.addEventListener("ns:rerender", () => {
      loadDepartments();
      loadLocations();
      loadAccounts();
      loadApplications();
      loadRoster();
      loadAudit();
      if (publication) paintPublication();
    });
    loadPublication();
    loadDepartments();
    loadLocations();
    loadAccounts();
    loadApplications();
    loadRoster();
    loadAudit();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
