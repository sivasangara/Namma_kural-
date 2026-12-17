/* Namma Kural — deadlines and escalations (feature 2).

   This page reads; it never decides. Every date, state and level comes from
   columns the server-side scheduler maintains, so closing the browser cannot
   stop an escalation and a slow machine cannot make one look overdue. The only
   arithmetic here is formatting the `remaining_seconds` the server sent. */
(function () {
  const $ = (id) => document.getElementById(id);
  const PAGE_SIZE = 25;

  const CATEGORIES = ["Road", "Garbage", "Water", "Drainage", "Street Light",
                      "Tree", "Public Safety", "Other"];
  const SEVERITIES = ["High", "Medium", "Low"];

  let overview = null;   // last DeadlineOverviewOut
  let offset = 0;        // what was asked for, kept apart from the server's totals
  let rules = [];        // last list of DeadlineRuleOut
  let depts = [];        // last list of DepartmentOut
  let editing = null;    // rule id being edited, null when adding a new one

  function notice(text, type) {
    $("dlNotice").innerHTML =
      `<div class="alert alert-${type}" role="${type === "error" ? "alert" : "status"}">${NS.esc(text)}</div>`;
  }

  /* --- durations ------------------------------------------------------- */

  /* Singular and plural forms are separate keys because English needs them and
     Tamil uses the same word either way; each language decides per unit. */
  const UNITS = [
    { s: "dl.unit_day", p: "dl.unit_days", secs: 86400 },
    { s: "dl.unit_hour", p: "dl.unit_hours", secs: 3600 },
    { s: "dl.unit_minute", p: "dl.unit_minutes", secs: 60 },
  ];

  /* Two units at most, so a table row stays readable: "3 days 12 hours". */
  function duration(totalSeconds) {
    let left = Math.abs(Math.trunc(Number(totalSeconds) || 0));
    if (left < 60) return NS.esc(I18N.t("dl.under_minute"));
    const parts = [];
    for (const u of UNITS) {
      const n = Math.floor(left / u.secs);
      left -= n * u.secs;
      if (n) parts.push(`${n} ${NS.esc(I18N.t(n === 1 ? u.s : u.p))}`);
      if (parts.length === 2) break;
    }
    return parts.join(" ");
  }

  function leftCell(item) {
    if (item.remaining_seconds === null || item.remaining_seconds === undefined) {
      return `<span class="muted">${NS.esc(I18N.t("common.not_available"))}</span>`;
    }
    const d = duration(item.remaining_seconds);
    if (item.state === "overdue") {
      return `<span class="warn-text">${NS.esc(I18N.t("dl.overdue_by"))} ${d}</span>`;
    }
    if (item.state === "met" || item.state === "closed") {
      return `<span class="muted">${NS.esc(I18N.t("dl.finished"))}</span>`;
    }
    return `${NS.esc(I18N.t("dl.due_in"))} ${d}`;
  }

  function stateBadge(state) {
    const cls = {
      overdue: "badge-red",
      approaching: "badge-orange",
      met: "badge-green",
    }[state] || "badge-grey";
    return `<span class="badge ${cls}">${NS.esc(I18N.tOr("dl.state." + state, state))}</span>`;
  }

  function anyCell() {
    return `<span class="muted">${NS.esc(I18N.t("dl.rule_any"))}</span>`;
  }

  /* --- counters -------------------------------------------------------- */

  function stat(labelKey, value, accent) {
    return `<div class="stat ${accent}"><div class="label">${NS.esc(I18N.t(labelKey))}</div>` +
      `<div class="value">${Number(value) || 0}</div></div>`;
  }

  function renderCards() {
    $("dlCards").innerHTML = [
      stat("dl.card_tracked", overview.tracked, ""),
      stat("dl.card_approaching", overview.approaching, "accent-orange"),
      stat("dl.card_overdue", overview.overdue, "accent-red"),
      stat("dl.card_met", overview.met, "accent-green"),
    ].join("");
    $("dlNoDeadline").textContent = overview.no_deadline
      ? I18N.tf("dl.no_deadline_count", { count: overview.no_deadline })
      : I18N.t("dl.no_deadline_none");
  }

  function renderScheduler() {
    const s = overview.scheduler || {};
    const flag = (on, onKey, offKey) =>
      NS.esc(I18N.t(on ? onKey : offKey));
    const rows = [
      ["dl.field_enabled", s.enabled
        ? flag(true, "dl.status_enabled", "dl.status_disabled")
        : `<span class="warn-text">${flag(false, "dl.status_enabled", "dl.status_disabled")}</span>`],
      ["dl.field_running", flag(s.running, "dl.status_running", "dl.status_stopped")],
      ["dl.field_interval", s.interval_seconds
        ? duration(s.interval_seconds)
        : NS.esc(I18N.t("common.not_available"))],
      ["dl.field_last_run", s.last_run_at
        ? NS.esc(NS.fmtDateTime(s.last_run_at))
        : NS.esc(I18N.t("dl.never_run"))],
      // The scheduler's own summary line is stored text; it is shown as written.
      ["dl.field_last_result", s.last_result
        ? NS.esc(String(s.last_result))
        : NS.esc(I18N.t("dl.never_run"))],
      ["dl.field_runs", String(Number(s.runs) || 0)],
    ];
    $("dlScheduler").innerHTML = rows
      .map(([k, v]) => `<div class="k">${NS.esc(I18N.t(k))}</div><div class="v">${v}</div>`)
      .join("");
  }

  /* --- complaint list -------------------------------------------------- */

  function renderRows() {
    const items = overview.items || [];
    $("dlRows").innerHTML = items
      .map((it) => `<tr>
        <td><a href="repair-verification.html?code=${encodeURIComponent(it.complaint_code)}">
            <strong>${NS.esc(it.complaint_code)}</strong></a>
          ${it.is_demo ? ` <span class="tag-demo">${NS.esc(I18N.t("common.demo"))}</span>` : ""}
          <div class="small muted">${NS.esc(I18N.tOr("cat." + it.category, it.category))} ·
            ${NS.sevBadge(it.severity)} · ${NS.statusBadge(it.status)}</div></td>
        <td>${NS.esc(it.department_name || I18N.t("dl.not_assigned"))}
          <div class="small muted">${NS.esc(it.officer_name || I18N.t("dl.not_assigned"))}</div></td>
        <td>${NS.esc(NS.fmtDateTime(it.created_at))}</td>
        <td>${it.due_at ? NS.esc(NS.fmtDateTime(it.due_at))
            : `<span class="muted">${NS.esc(I18N.t("common.not_available"))}</span>`}</td>
        <td>${leftCell(it)}</td>
        <td>${stateBadge(it.state)}</td>
        <td>${NS.esc(I18N.tf("dl.level_value", { level: it.escalation_level }))}</td>
      </tr>`)
      .join("");

    const to = offset + items.length;
    $("dlEmpty").classList.toggle("hidden", items.length > 0);
    $("dlCount").textContent = I18N.tf("dl.total_count", { total: overview.tracked });
    $("dlPageInfo").textContent = items.length
      ? I18N.tf("dl.showing", { from: offset + 1, to: to, total: overview.tracked })
      : "";
    $("dlPrev").disabled = offset <= 0;
    $("dlNext").disabled = to >= overview.tracked;
  }

  function renderEscalations() {
    const list = overview.recent_escalations || [];
    if (!list.length) {
      $("dlEscalations").innerHTML =
        `<div class="state-box"><div class="state-title">${NS.esc(I18N.t("dl.esc_empty_title"))}</div>
         <p class="small">${NS.esc(I18N.t("dl.esc_empty"))}</p></div>`;
      return;
    }
    $("dlEscalations").innerHTML = list
      .map((e) => `<div class="list-item list-compact">
        <div class="row1">
          <strong>${NS.esc(e.complaint_code || "")}</strong>
          <span class="badge badge-orange">${NS.esc(I18N.tf("dl.level_value", { level: e.level }))}</span>
        </div>
        <div class="small">${NS.esc(I18N.tOr("dl.reason." + e.reason, e.reason))}</div>
        <div class="small muted">${NS.esc(NS.fmtDateTime(e.created_at))}
          ${e.recipient_label
            ? " · " + NS.esc(e.recipient_label) +
              (e.recipient_role
                ? " (" + NS.esc(I18N.tOr("role." + e.recipient_role, e.recipient_role)) + ")"
                : "")
            : ""}</div>
      </div>`)
      .join("");
  }

  /* --- service targets ------------------------------------------------- */

  function deptName(id) {
    const d = depts.find((x) => x.id === id);
    return d ? NS.esc(d.name) : NS.esc(I18N.t("common.not_available"));
  }

  function ruleActionButtons(r) {
    if (!Auth.isAdmin()) {
      return `<span class="small muted">${NS.esc(I18N.t("dl.rules_readonly"))}</span>`;
    }
    return `<div class="btn-group">
        <button class="btn btn-ghost btn-sm" type="button" data-edit="${r.id}">${
          NS.esc(I18N.t("common.edit"))}</button>
        <button class="btn btn-ghost btn-sm" type="button" data-retire="${r.id}">${
          NS.esc(I18N.t(r.active ? "dl.retire" : "dl.reactivate"))}</button>
      </div>`;
  }

  function renderRules() {
    $("dlRuleRows").innerHTML = rules
      .map((r) => `<tr class="${r.active ? "" : "is-retired"}">
        <td>${r.category ? NS.esc(I18N.tOr("cat." + r.category, r.category)) : anyCell()}</td>
        <td>${r.severity ? NS.esc(I18N.tOr("sev." + r.severity, r.severity)) : anyCell()}</td>
        <td>${r.department_id ? deptName(r.department_id) : anyCell()}</td>
        <td>${NS.esc(I18N.tf("dl.hours_value", { hours: r.deadline_hours }))}</td>
        <td>${NS.esc(I18N.tf("dl.hours_value", { hours: r.escalation_interval_hours }))}</td>
        <td>${NS.esc(I18N.tf("dl.level_value", { level: r.max_level }))}</td>
        <td>${NS.esc(I18N.t(r.active ? "common.yes" : "common.no"))}</td>
        <td>${ruleActionButtons(r)}</td>
      </tr>`)
      .join("");
    $("dlRuleRows").querySelectorAll("[data-edit]").forEach((b) =>
      b.addEventListener("click", () => openForm(Number(b.dataset.edit)))
    );
    $("dlRuleRows").querySelectorAll("[data-retire]").forEach((b) =>
      b.addEventListener("click", () => toggleActive(Number(b.dataset.retire)))
    );
    $("dlRulesEmpty").classList.toggle("hidden", rules.length > 0);
  }

  function setOptions(el, options, withAllLabel) {
    const anyLabel = I18N.t(withAllLabel ? "common.all" : "dl.rule_any");
    el.innerHTML =
      `<option value="">${NS.esc(anyLabel)}</option>` +
      options.map((o) => `<option value="${NS.esc(o.value)}">${NS.esc(o.label)}</option>`).join("");
  }

  function categoryOptions() {
    return CATEGORIES.map((c) => ({ value: c, label: I18N.tOr("cat." + c, c) }));
  }

  function severityOptions() {
    return SEVERITIES.map((s) => ({ value: s, label: I18N.tOr("sev." + s, s) }));
  }

  function departmentOptions() {
    return depts.map((d) => ({ value: String(d.id), label: d.name }));
  }

  /* Option labels are built in JS, so switching language rebuilds them; the
     current choice (and every number already typed) is kept. */
  function renderFormOptions() {
    const keep = [$("dlfCategory").value, $("dlfSeverity").value, $("dlfDept").value];
    setOptions($("dlfCategory"), categoryOptions(), false);
    setOptions($("dlfSeverity"), severityOptions(), false);
    setOptions($("dlfDept"), departmentOptions(), false);
    $("dlfCategory").value = keep[0];
    $("dlfSeverity").value = keep[1];
    $("dlfDept").value = keep[2];
  }

  function openForm(id) {
    editing = id || null;
    const r = id ? rules.find((x) => x.id === id) : null;
    renderFormOptions();
    $("dlfCategory").value = r && r.category ? r.category : "";
    $("dlfSeverity").value = r && r.severity ? r.severity : "";
    $("dlfDept").value = r && r.department_id ? String(r.department_id) : "";
    $("dlfHours").value = r ? r.deadline_hours : 72;
    $("dlfInterval").value = r ? r.escalation_interval_hours : 24;
    $("dlfMax").value = r ? r.max_level : 2;
    $("dlfActive").checked = r ? !!r.active : true;
    $("dlRuleFormTitle").setAttribute("data-i18n", r ? "dl.edit_rule" : "dl.add_rule");
    $("dlRuleFormTitle").textContent = I18N.t(r ? "dl.edit_rule" : "dl.add_rule");
    $("dlRuleForm").classList.remove("hidden");
    $("dlfHours").focus();
  }

  function closeForm() {
    editing = null;
    $("dlRuleForm").classList.add("hidden");
  }

  /* A retired rule is sent back exactly as stored, with only `active` flipped,
     so retiring one never rewrites its hours by accident. */
  function rulePayload(r, active) {
    return {
      category: r.category || null,
      severity: r.severity || null,
      department_id: r.department_id || null,
      deadline_hours: r.deadline_hours,
      escalation_interval_hours: r.escalation_interval_hours,
      max_level: r.max_level,
      active: active,
    };
  }

  function formPayload(active) {
    return {
      category: $("dlfCategory").value || null,
      severity: $("dlfSeverity").value || null,
      department_id: $("dlfDept").value ? Number($("dlfDept").value) : null,
      deadline_hours: Number($("dlfHours").value),
      escalation_interval_hours: Number($("dlfInterval").value),
      max_level: Number($("dlfMax").value),
      active: active,
    };
  }

  async function saveForm() {
    const hours = Number($("dlfHours").value);
    if (!(hours >= 1)) {
      notice(I18N.t("dl.need_hours"), "warn");
      $("dlfHours").focus();
      return;
    }
    const payload = formPayload($("dlfActive").checked);
    const ok = await NS.confirm({
      title: I18N.t("dl.confirm_title"),
      message: I18N.t(editing ? "dl.confirm_edit" : "dl.confirm_add"),
    });
    if (!ok) return;
    try {
      const wasEditing = !!editing;
      if (wasEditing) await API.updateDeadlineRule(editing, payload);
      else await API.createDeadlineRule(payload);
      closeForm();
      notice(I18N.t(wasEditing ? "dl.rule_saved" : "dl.rule_added"), "success");
      await loadRules();
      await load();
    } catch (e) {
      notice(e.message, "error");
    }
  }

  async function toggleActive(id) {
    const r = rules.find((x) => x.id === id);
    if (!r) return;
    const ok = await NS.confirm({
      title: I18N.t("dl.confirm_title"),
      message: I18N.t(r.active ? "dl.confirm_retire" : "dl.confirm_reactivate"),
    });
    if (!ok) return;
    try {
      await API.updateDeadlineRule(id, rulePayload(r, !r.active));
      notice(I18N.t(r.active ? "dl.rule_retired" : "dl.rule_reactivated"), "success");
      await loadRules();
      await load();
    } catch (e) {
      notice(e.message, "error");
    }
  }

  /* --- loading --------------------------------------------------------- */

  function params() {
    const p = { limit: PAGE_SIZE, offset: offset };
    if ($("dlState").value) p.state = $("dlState").value;
    if ($("dlCategory").value) p.category = $("dlCategory").value;
    if ($("dlDept").value) p.department_id = $("dlDept").value;
    return p;
  }

  async function load() {
    try {
      overview = await API.deadlineOverview(params());
      renderCards();
      renderScheduler();
      renderRows();
      renderEscalations();
      renderRules();
      return true;
    } catch (e) {
      notice(e.message, "error");
      return false;
    }
  }

  async function loadRules() {
    try {
      rules = await API.deadlineRules();
      renderRules();
      return true;
    } catch (e) {
      notice(e.message, "error");
      return false;
    }
  }

  async function loadDepartments() {
    try {
      depts = await API.listDepartments();
    } catch (e) {
      // An empty list only removes a filter choice; nothing else on the page
      // depends on departments, and the figures stay the server's own.
      depts = [];
    }
    setOptions($("dlDept"), departmentOptions(), true);
  }

  async function runSweep() {
    const ok = await NS.confirm({
      title: I18N.t("dl.confirm_title"),
      message: I18N.t("dl.confirm_sweep"),
    });
    if (!ok) return;
    try {
      const out = await API.runDeadlineSweep();
      const c = out.counters || {};
      notice(I18N.tf("dl.sweep_result", {
        checked: Number(c.checked) || 0,
        overdue: Number(c.overdue) || 0,
        escalated: Number(c.escalated) || 0,
      }), "success");
      await load();
    } catch (e) {
      notice(e.message, "error");
    }
  }

  async function boot() {
    setOptions($("dlCategory"), categoryOptions(), true);
    if (Auth.isAdmin()) {
      $("dlSweep").classList.remove("hidden");
      $("dlAddRule").classList.remove("hidden");
    }
    ["dlState", "dlCategory", "dlDept"].forEach((id) =>
      $(id).addEventListener("change", () => {
        offset = 0;
        load();
      })
    );
    $("dlRefresh").addEventListener("click", () => { loadRules(); load(); });
    $("dlSweep").addEventListener("click", runSweep);
    $("dlAddRule").addEventListener("click", () => openForm(null));
    $("dlRuleSave").addEventListener("click", saveForm);
    $("dlRuleCancel").addEventListener("click", closeForm);
    $("dlPrev").addEventListener("click", () => {
      offset = Math.max(0, offset - PAGE_SIZE);
      load();
    });
    $("dlNext").addEventListener("click", () => {
      offset += PAGE_SIZE;
      load();
    });
    await loadDepartments();
    await loadRules();
    await load();
    document.addEventListener("ns:rerender", () => {
      /* Option labels are built in JS, so they are rebuilt in the new language
         while the chosen filter stays chosen. */
      const keepCategory = $("dlCategory").value;
      const keepDept = $("dlDept").value;
      setOptions($("dlCategory"), categoryOptions(), true);
      setOptions($("dlDept"), departmentOptions(), true);
      $("dlCategory").value = keepCategory;
      $("dlDept").value = keepDept;
      if (!$("dlRuleForm").classList.contains("hidden")) {
        renderFormOptions();
      }
      if (overview) {
        renderCards();
        renderScheduler();
        renderRows();
        renderEscalations();
        renderRules();
      }
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
