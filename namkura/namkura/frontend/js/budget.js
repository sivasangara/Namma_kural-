/* Namma Kural — public project budget page ("Where is our public money going?").

   Reading the rules this code has to honour:
   * Sanctioned / released / spent are three separate facts. Nothing here adds,
     subtracts or "recovers" them, because a gap is not evidence of anything.
   * A missing figure stays "Not available". It is never rendered as 0, and the
     summary counts only the rows that actually publish that figure.
   * Sample rows are labelled everywhere they appear, and can be hidden.
   * The management form is only shown to staff, but that is presentation: the
     API rejects a non-staff caller on its own. */
(function () {
  const $ = (id) => document.getElementById(id);

  const CATEGORIES = ["Road", "Drainage", "Water", "Street Light", "Garbage", "Public Safety", "Other"];
  const STATUSES = ["Planned", "Approved", "Ongoing", "Partially Completed", "Completed", "Stalled"];

  let rows = [];
  let filters = { q: "", category: "", status: "", locality: "", demo: "1", sort: "recent" };
  let editing = null; // the project currently loaded into the form, or null

  /* ---------- money ---------- */
  function locale() {
    return I18N.lang === "ta" ? "ta-IN" : "en-IN";
  }

  /* A real amount, or null for "this figure has not been published". */
  function amount(value) {
    if (value === null || value === undefined || value === "") return null;
    const n = Number(value);
    return Number.isFinite(n) ? n : null;
  }

  function fmtINR(value) {
    const n = amount(value);
    if (n === null) return null;
    try {
      return new Intl.NumberFormat(locale(), {
        style: "currency",
        currency: "INR",
        maximumFractionDigits: 0,
      }).format(n);
    } catch (e) {
      return "₹" + new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 }).format(n);
    }
  }

  /* Indian short form (lakh / crore) as a secondary reading of the SAME figure. */
  function fmtShort(value) {
    const n = amount(value);
    if (n === null) return null;
    if (n >= 10000000) return (n / 10000000).toFixed(2).replace(/\.00$/, "") + " " + I18N.t("budget.unit_crore");
    if (n >= 100000) return (n / 100000).toFixed(2).replace(/\.00$/, "") + " " + I18N.t("budget.unit_lakh");
    return null;
  }

  function moneyCell(labelKey, value) {
    const n = amount(value);
    const short = fmtShort(n);
    const shown = n === null
      ? `<span class="na" data-i18n="budget.not_available">${I18N.t("budget.not_available")}</span>`
      : `<strong>${NS.esc(fmtINR(n))}</strong>${short ? ` <span class="short">${NS.esc(short)}</span>` : ""}`;
    return `<div class="money-row"><span class="money-label">${NS.esc(I18N.t(labelKey))}</span><span class="money-value">${shown}</span></div>`;
  }

  function parseAmount(raw) {
    const s = String(raw || "").trim().replace(/[,\s₹]/g, "").replace(/^rs\.?/i, "");
    if (!s) return null;
    const n = Number(s);
    return Number.isFinite(n) ? n : NaN;
  }

  /* ---------- badges ---------- */
  function pstatusBadge(status) {
    const slug = String(status || "").replace(/\s+/g, "");
    return `<span class="badge st-${NS.esc(slug)}">${NS.esc(I18N.tOr("pstatus." + slug, status || "—"))}</span>`;
  }

  function provenanceBadges(p) {
    let out = "";
    if (p.is_demo) out += `<span class="tag-demo">${NS.esc(I18N.t("budget.label_sample"))}</span>`;
    if (!p.is_demo && p.is_verified) out += `<span class="tag-verified">${NS.esc(I18N.t("budget.label_verified"))}</span>`;
    if (!p.is_demo && !p.is_verified) out += `<span class="tag-proto">${NS.esc(I18N.t("budget.label_unverified"))}</span>`;
    return out;
  }

  /* ---------- list ---------- */
  function visible() {
    const q = filters.q.toLowerCase();
    let list = rows.filter((p) => {
      if (filters.demo === "0" && p.is_demo) return false;
      if (filters.category && p.category !== filters.category) return false;
      if (filters.status && p.status !== filters.status) return false;
      if (filters.locality && p.locality !== filters.locality) return false;
      if (q) {
        const hay = `${p.title} ${p.locality || ""} ${p.executing_agency || ""} ${p.reference_code || ""} ${p.description || ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    if (filters.sort === "amount") {
      list = list.slice().sort((a, b) => (amount(b.sanctioned_amount) || -1) - (amount(a.sanctioned_amount) || -1));
    } else if (filters.sort === "locality") {
      list = list.slice().sort((a, b) => String(a.locality || "").localeCompare(String(b.locality || "")));
    } else {
      list = list.slice().sort((a, b) => new Date(b.updated_at || 0) - new Date(a.updated_at || 0));
    }
    return list;
  }

  function card(p) {
    const pct = amount(p.completion_percent);
    const source = p.source_url
      ? `<a href="${NS.esc(p.source_url)}" target="_blank" rel="noopener noreferrer">${NS.esc(p.source_label || I18N.t("budget.f_source"))}</a>`
      : `<span>${NS.esc(p.source_label || "—")}</span>`;
    const staff = (Auth.isStaff() && !p.is_demo) || Auth.isAdmin()
      ? `<div class="row-actions">
           <button class="btn btn-sm btn-outline" data-act="edit" data-id="${p.id}">${NS.esc(I18N.t("budget.edit"))}</button>
         </div>`
      : "";
    return `<article class="card budget-card${p.is_demo ? " is-sample" : ""}">
      <header class="bc-head">
        <div>
          <h3>${NS.esc(p.title)}</h3>
          <div class="bc-badges">${pstatusBadge(p.status)} ${provenanceBadges(p)}</div>
        </div>
        ${p.reference_code ? `<div class="mono small muted">${NS.esc(p.reference_code)}</div>` : ""}
      </header>
      ${p.description ? `<p class="small">${NS.esc(p.description)}</p>` : ""}
      <div class="bc-meta">
        <span><span class="k">${NS.esc(I18N.t("budget.f_category"))}</span> ${NS.esc(I18N.tOr("cat." + p.category, p.category))}</span>
        <span><span class="k">${NS.esc(I18N.t("budget.f_locality"))}</span> ${NS.esc(p.locality || "—")}</span>
        <span><span class="k">${NS.esc(I18N.t("budget.f_agency"))}</span> ${NS.esc(p.executing_agency || I18N.t("budget.not_available"))}</span>
        <span><span class="k">${NS.esc(I18N.t("budget.f_contractor"))}</span> ${NS.esc(p.contractor || I18N.t("budget.not_available"))}</span>
        <span><span class="k">${NS.esc(I18N.t("budget.f_fy"))}</span> ${NS.esc(p.financial_year || "—")}</span>
        <span><span class="k">${NS.esc(I18N.t("budget.f_completion"))}</span> ${pct === null ? NS.esc(I18N.t("budget.not_available")) : Math.round(pct) + "%"}</span>
      </div>
      <div class="bc-money">
        ${moneyCell("budget.f_sanctioned", p.sanctioned_amount)}
        ${moneyCell("budget.f_released", p.released_amount)}
        ${moneyCell("budget.f_spent", p.spent_amount)}
      </div>
      <footer class="bc-foot">
        <div class="small muted"><span class="k">${NS.esc(I18N.t("budget.f_source"))}</span> ${source}</div>
        <div class="small muted">${NS.esc(I18N.t("budget.f_updated"))}: ${NS.esc(NS.fmtDate(p.updated_at))}</div>
        ${staff}
      </footer>
    </article>`;
  }

  /* Only rows that publish the figure contribute to a total, and the count of
     contributing rows is shown next to it — a total over three of ten projects
     must not read like a total over ten. */
  function summarise(list) {
    const parts = ["sanctioned_amount", "released_amount", "spent_amount"].map((key) => {
      const vals = list.map((p) => amount(p[key])).filter((v) => v !== null);
      return {
        key,
        total: vals.length ? vals.reduce((a, b) => a + b, 0) : null,
        n: vals.length,
      };
    });
    const labels = {
      sanctioned_amount: "budget.f_sanctioned",
      released_amount: "budget.f_released",
      spent_amount: "budget.f_spent",
    };
    const text = parts
      .map((p) =>
        p.total === null
          ? `${I18N.t(labels[p.key])}: ${I18N.t("budget.not_available")}`
          : `${I18N.t(labels[p.key])}: ${fmtINR(p.total)} (${I18N.tf("budget.sum_of", { count: p.n })})`
      )
      .join(" · ");
    $("budgetSummary").innerHTML =
      `<strong>${NS.esc(I18N.tf("budget.showing", { count: list.length }))}</strong> · ${NS.esc(text)}` +
      `<br/><span class="muted">${NS.esc(I18N.t("budget.sum_note"))}</span>`;
  }

  function render() {
    const list = visible();
    $("budgetList").innerHTML = list.map(card).join("");
    $("budgetEmpty").classList.toggle("hidden", list.length > 0);
    summarise(list);
    $("budgetList").querySelectorAll("button[data-act=edit]").forEach((b) =>
      b.addEventListener("click", () => startEdit(Number(b.dataset.id)))
    );
  }

  /* ---------- filters ---------- */
  function optionList(values, labelFn) {
    return `<option value="">${NS.esc(I18N.t("filter.all"))}</option>` +
      values.map((v) => `<option value="${NS.esc(v)}">${NS.esc(labelFn(v))}</option>`).join("");
  }

  function buildFilters() {
    const localities = [...new Set(rows.map((r) => r.locality).filter(Boolean))].sort();
    const defs = [
      ["fCategory", CATEGORIES, (v) => I18N.tOr("cat." + v, v)],
      ["fStatus", STATUSES, (v) => I18N.tOr("pstatus." + v.replace(/\s+/g, ""), v)],
      ["fLocality", localities, (v) => v],
    ];
    defs.forEach(([id, values, labelFn]) => {
      const el = $(id);
      const keep = el.value;
      el.innerHTML = optionList(values, labelFn);
      el.value = keep;
    });
    // The form's own selects need the same bilingual labels.
    $("pCategory").innerHTML = CATEGORIES
      .map((v) => `<option value="${NS.esc(v)}">${NS.esc(I18N.tOr("cat." + v, v))}</option>`)
      .join("");
    $("pStatus").innerHTML = STATUSES
      .map((v) => `<option value="${NS.esc(v)}">${NS.esc(I18N.tOr("pstatus." + v.replace(/\s+/g, ""), v))}</option>`)
      .join("");
  }

  /* ---------- data ---------- */
  async function load() {
    $("budgetError").innerHTML = "";
    try {
      const data = await API.listProjects({ include_demo: "true", limit: 500 });
      rows = data.projects || [];
    } catch (e) {
      rows = [];
      $("budgetError").innerHTML =
        `<div class="alert alert-error" role="alert">${NS.esc(e.message || I18N.t("state.something_wrong"))}</div>`;
    }
    buildFilters();
    render();
  }

  /* ---------- staff form ---------- */
  function showAdminArea() {
    const allowed = Auth.isStaff();
    $("budgetAdmin").classList.toggle("hidden", !allowed);
  }

  function startEdit(id) {
    const p = rows.find((r) => r.id === id);
    if (!p) return;
    editing = p;
    $("pId").value = p.id;
    $("pTitle").value = p.title || "";
    $("pRef").value = p.reference_code || "";
    $("pCategory").value = p.category || CATEGORIES[0];
    $("pStatus").value = p.status || STATUSES[0];
    $("pLocality").value = p.locality || "";
    $("pAgency").value = p.executing_agency || "";
    $("pContractor").value = p.contractor || "";
    $("pFY").value = p.financial_year || "";
    $("pSanctioned").value = amount(p.sanctioned_amount) === null ? "" : p.sanctioned_amount;
    $("pReleased").value = amount(p.released_amount) === null ? "" : p.released_amount;
    $("pSpent").value = amount(p.spent_amount) === null ? "" : p.spent_amount;
    $("pPct").value = amount(p.completion_percent) === null ? "" : p.completion_percent;
    $("pDesc").value = p.description || "";
    $("pSource").value = p.source_label || "";
    $("pSourceUrl").value = p.source_url || "";
    $("pVerified").checked = !!p.is_verified;
    $("pCancel").classList.remove("hidden");
    $("pSave").textContent = I18N.t("budget.save_changes");
    // Deleting a published record is an administrator action (the API says so).
    $("pDelete").classList.toggle("hidden", !(Auth.isAdmin() && editing));
    $("budgetAdmin").scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function resetForm() {
    editing = null;
    $("projectForm").reset();
    $("pId").value = "";
    $("pCancel").classList.add("hidden");
    $("pDelete").classList.add("hidden");
    $("pSave").textContent = I18N.t("budget.save");
    $("formNote").textContent = "";
  }

  function collect() {
    const money = ["pSanctioned", "pReleased", "pSpent"].map((id) => parseAmount($(id).value));
    if (money.some((v) => Number.isNaN(v))) return { error: "budget.err_amount" };
    const pct = parseAmount($("pPct").value);
    if (Number.isNaN(pct)) return { error: "budget.err_pct" };
    if (pct !== null && (pct < 0 || pct > 100)) return { error: "budget.err_pct" };
    const title = $("pTitle").value.trim();
    if (title.length < 2) return { error: "budget.err_title" };
    if (!$("pSource").value.trim()) return { error: "budget.err_source" };
    const url = $("pSourceUrl").value.trim();
    if (url && !/^https?:\/\//i.test(url)) return { error: "budget.err_url" };
    return {
      payload: {
        title,
        reference_code: $("pRef").value.trim() || null,
        description: $("pDesc").value.trim() || null,
        category: $("pCategory").value,
        executing_agency: $("pAgency").value.trim() || null,
        contractor: $("pContractor").value.trim() || null,
        locality: $("pLocality").value.trim() || null,
        taluk: null,
        district: null,
        zone: null,
        ward: null,
        latitude: null,
        longitude: null,
        sanctioned_amount: money[0],
        released_amount: money[1],
        spent_amount: money[2],
        financial_year: $("pFY").value.trim() || null,
        status: $("pStatus").value,
        completion_percent: pct,
        source_label: $("pSource").value.trim(),
        source_url: url || null,
        is_verified: $("pVerified").checked,
      },
    };
  }

  async function save(e) {
    e.preventDefault();
    const parsed = collect();
    if (parsed.error) {
      $("formNote").textContent = I18N.t(parsed.error);
      return;
    }
    // Publishing a budget is a consequential action, so it is confirmed first.
    const ok = await NS.confirm({
      message: editing
        ? I18N.tf("budget.confirm_update", { title: parsed.payload.title })
        : I18N.tf("budget.confirm_publish", { title: parsed.payload.title }),
    });
    if (!ok) return;
    const btn = $("pSave");
    const label = btn.textContent;
    btn.disabled = true;
    btn.textContent = I18N.t("budget.saving");
    try {
      await API.upsertProject(editing ? editing.id : null, parsed.payload);
      resetForm();
      await load();
      NS.toast(I18N.t("budget.saved"), "success");
    } catch (err) {
      $("formNote").textContent = err.message || I18N.t("state.something_wrong");
      NS.toast(err.message || I18N.t("state.something_wrong"), "error", 6000);
    } finally {
      btn.disabled = false;
      btn.textContent = label;
    }
  }

  async function removeProject() {
    if (!editing) return;
    const ok = await NS.confirm({
      title: I18N.t("budget.delete"),
      message: I18N.tf("budget.confirm_delete", { title: editing.title }),
      confirmText: I18N.t("common.delete"),
      danger: true,
    });
    if (!ok) return;
    try {
      await API.deleteProject(editing.id);
      resetForm();
      await load();
      NS.toast(I18N.t("budget.deleted"), "success");
    } catch (err) {
      $("formNote").textContent = err.message || I18N.t("state.something_wrong");
    }
  }

  /* ---------- init ---------- */
  function bind() {
    const set = (id, key, prop) =>
      $(id).addEventListener("input", (e) => {
        filters[key] = prop ? e.target.value : e.target.value.trim();
        render();
      });
    set("fSearch", "q");
    ["fCategory", "fStatus", "fLocality", "fSort"].forEach((id) =>
      $(id).addEventListener("change", (e) => {
        filters[id === "fCategory" ? "category" : id === "fStatus" ? "status" : id === "fLocality" ? "locality" : "sort"] = e.target.value;
        render();
      })
    );
    $("fDemo").addEventListener("change", (e) => {
      filters.demo = e.target.value;
      render();
    });
    $("projectForm").addEventListener("submit", save);
    $("pCancel").addEventListener("click", resetForm);
    $("pDelete").addEventListener("click", removeProject);
    document.addEventListener("ns:rerender", () => {
      const keep = { ...filters };
      buildFilters();
      filters = keep;
      render();
      if (editing) $("pDelete").classList.toggle("hidden", !(Auth.isAdmin() && editing));
    });
  }

  function init() {
    showAdminArea();
    bind();
    load();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
