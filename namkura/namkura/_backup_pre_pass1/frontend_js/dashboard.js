/* NammaSolution — Authority dashboard (reads real records from the DB). */
(function () {
  const $ = (id) => document.getElementById(id);
  const STATUSES = ["Reported", "Verified", "Assigned", "In Progress", "Resolved", "Rejected"];
  let all = [];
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
    $("protoNote").innerHTML = `<span class="tag-demo">${I18N.t("dash.proto")}</span>
      <span class="small muted"> ${NS.esc(a.note)} (${t.demo_records} demo record${t.demo_records === 1 ? "" : "s"}).</span>`;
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
    });

    $("tbody").innerHTML = rows
      .map(
        (c) => `<tr>
          <td><strong>${NS.esc(c.complaint_code)}</strong>${c.is_demo ? ' <span class="tag-demo">Demo</span>' : ""}</td>
          <td>${NS.fmtDate(c.created_at)}</td>
          <td>${I18N.t("cat." + c.category) || c.category}</td>
          <td>${NS.esc(c.ai_detected_issue || c.description || "")}</td>
          <td>${NS.esc(c.locality || "—")}</td>
          <td>${NS.sevBadge(c.severity)}</td>
          <td>${NS.statusBadge(c.status)}</td>
          <td class="small">${NS.esc((c.suggested_authority || "").replace(" (Demo Routing)", ""))}</td>
          <td><div class="row-actions">
            <button class="btn btn-sm btn-outline" data-act="view" data-code="${c.complaint_code}">${I18N.t("act.view")}</button>
          </div></td>
        </tr>`
      )
      .join("");

    $("tbody").querySelectorAll("button[data-act=view]").forEach((b) =>
      b.addEventListener("click", () => openDetail(b.dataset.code))
    );
    $("emptyRow").classList.toggle("hidden", rows.length > 0);
  }

  async function openDetail(code) {
    const c = await API.getComplaintAdmin(code);
    $("modalBody").innerHTML = `
      <div class="grid grid-2" style="gap:20px">
        <div>
          ${c.image_url ? `<img src="${API.base}${c.image_url}" alt="complaint" style="border-radius:12px;border:1px solid var(--border)"/>` : `<div class="upload-zone">No image</div>`}
          <div id="detailMap" class="map-box" style="margin-top:12px;height:220px"></div>
        </div>
        <div>
          <div style="display:flex;gap:8px;align-items:center;margin-bottom:8px;flex-wrap:wrap">
            ${NS.statusBadge(c.status)} ${NS.sevBadge(c.severity)}
            ${c.is_demo ? '<span class="tag-demo">' + I18N.t("common.demo") + "</span>" : ""}
            ${c.ai_mode === "prototype" ? '<span class="tag-proto">Prototype AI</span>' : ""}
          </div>
          <div class="kv">
            <div class="k">Complaint ID</div><div class="v">${NS.esc(c.complaint_code)}</div>
            <div class="k">AI Detection</div><div class="v">${NS.esc(c.ai_detected_issue || "—")}${c.ai_confidence ? " (" + Math.round(c.ai_confidence) + "%)" : ""}</div>
            <div class="k">Category</div><div class="v">${I18N.t("cat." + c.category) || c.category}</div>
            <div class="k">Description</div><div class="v">${NS.esc(c.description || "—")}</div>
            <div class="k">GPS</div><div class="v">${c.latitude.toFixed(5)}, ${c.longitude.toFixed(5)}${c.gps_accuracy ? " (±" + Math.round(c.gps_accuracy) + "m)" : ""}</div>
            <div class="k">Address</div><div class="v">${NS.esc(c.address || "—")}</div>
            <div class="k">Locality / Taluk</div><div class="v">${NS.esc(c.locality || "—")} / ${NS.esc(c.taluk || "—")}</div>
            <div class="k">Zone / Ward</div><div class="v">${NS.esc(c.zone || "—")} / ${NS.esc(c.ward || "—")}</div>
            <div class="k">Suggested Authority</div><div class="v">${NS.esc(c.suggested_authority || "—")}</div>
            <div class="k">Citizen</div><div class="v">${NS.esc(c.citizen_name || "—")} · ${NS.esc(c.citizen_mobile || "—")}</div>
          </div>
          <div class="field" style="margin-top:14px">
            <label>${I18N.t("act.status")}</label>
            <select id="statusSel">${STATUSES.map((s) => `<option ${s === c.status ? "selected" : ""}>${s}</option>`).join("")}</select>
          </div>
          <div class="field">
            <label>${I18N.t("act.remark")} <span class="small muted">(required to reject)</span></label>
            <textarea id="remarkBox" placeholder="Add a remark…"></textarea>
          </div>
          <button class="btn btn-primary" id="saveStatus">${NS.esc(I18N.t("common.save"))}</button>
        </div>
      </div>
      <h3 style="margin-top:20px">Status History</h3>
      <ul class="timeline">
        ${(c.status_history || []).map((s) => `<li class="done"><span class="node">•</span>
          <div class="t-title">${s.status} <span class="t-meta">· ${NS.esc(s.updated_by || "")}</span></div>
          <div class="t-meta">${NS.fmtDateTime(s.created_at)}</div>
          ${s.remarks ? `<div class="t-remark">${NS.esc(s.remarks)}</div>` : ""}</li>`).join("")}
      </ul>`;
    $("modalTitle").textContent = c.complaint_code;
    $("modal").classList.add("open");

    const mm = NSMap.markerMap("detailMap", { fit: false });
    mm.render([{ latitude: c.latitude, longitude: c.longitude, severity: c.severity, complaint_code: c.complaint_code }]);
    mm.leaflet.setView([c.latitude, c.longitude], 16);

    $("saveStatus").onclick = async () => {
      const status = $("statusSel").value;
      const remarks = $("remarkBox").value.trim();
      if (status === "Rejected" && !remarks) {
        NS.toast("A reason is required to reject a complaint.", "error");
        return;
      }
      try {
        await API.updateStatus(c.complaint_code, { status, remarks: remarks || null, updated_by: "Authority" });
        NS.toast("Status updated", "success");
        $("modal").classList.remove("open");
        load();
      } catch (e) {
        NS.toast(e.message || "Update failed", "error");
      }
    };
  }

  async function load() {
    try {
      const [admin, an] = await Promise.all([API.adminComplaints(), API.analytics()]);
      all = admin;
      statCards(an);
      const localities = [...new Set(admin.map((c) => c.locality).filter(Boolean))].sort();
      $("fLocality").innerHTML = `<option value="">${I18N.t("filter.all")}</option>` + localities.map((l) => `<option>${NS.esc(l)}</option>`).join("");
      renderTable();
    } catch (e) {
      $("cards").innerHTML = `<div class="alert alert-error">${NS.esc(e.message)}</div>`;
    }
  }

  function init() {
    ["status", "severity", "category"].forEach((k) => {
      $("f" + k[0].toUpperCase() + k.slice(1)).innerHTML =
        `<option value="">${I18N.t("filter.all")}</option>` +
        (k === "status" ? STATUSES : k === "severity" ? ["High", "Medium", "Low"] : ["Road", "Garbage", "Water", "Drainage", "Street Light", "Tree", "Public Safety", "Other"])
          .map((v) => `<option value="${v}">${k === "category" ? I18N.t("cat." + v) || v : v}</option>`).join("");
    });
    $("fStatus").addEventListener("change", (e) => { filters.status = e.target.value; renderTable(); });
    $("fSeverity").addEventListener("change", (e) => { filters.severity = e.target.value; renderTable(); });
    $("fCategory").addEventListener("change", (e) => { filters.category = e.target.value; renderTable(); });
    $("fLocality").addEventListener("change", (e) => { filters.locality = e.target.value; renderTable(); });
    $("fSearch").addEventListener("input", (e) => { filters.q = e.target.value; renderTable(); });
    $("modalClose").addEventListener("click", () => $("modal").classList.remove("open"));
    $("modal").addEventListener("click", (e) => { if (e.target.id === "modal") $("modal").classList.remove("open"); });
    document.addEventListener("ns:rerender", () => { renderTable(); });
    load();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
