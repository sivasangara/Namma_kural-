/* NammaSolution — Admin config: department routing + locality/ward reference. */
(function () {
  const $ = (id) => document.getElementById(id);
  const CATS = ["Road", "Garbage", "Water", "Drainage", "Street Light", "Tree", "Public Safety", "Other"];

  function catOptions(sel) {
    return CATS.map((c) => `<option value="${c}" ${c === sel ? "selected" : ""}>${c}</option>`).join("");
  }

  async function loadDepartments() {
    const rows = await API.listDepartments();
    $("deptBody").innerHTML = rows.map((d) => `<tr>
      <td>${NS.esc(d.name)}</td>
      <td>${I18N.t("cat." + d.category) || d.category}</td>
      <td class="small">${NS.esc(d.description || "")}</td>
      <td>${d.active ? "✅" : "—"}</td>
      <td><div class="row-actions">
        <button class="btn btn-sm btn-outline" data-edit="${d.id}">Edit</button>
        <button class="btn btn-sm btn-ghost" data-del="${d.id}">Delete</button>
      </div></td></tr>`).join("");
    $("deptBody").querySelectorAll("[data-edit]").forEach((b) =>
      b.addEventListener("click", () => editDept(rows.find((r) => r.id == b.dataset.edit))));
    $("deptBody").querySelectorAll("[data-del]").forEach((b) =>
      b.addEventListener("click", async () => { await API.deleteDepartment(b.dataset.del); loadDepartments(); }));
  }

  function editDept(d) {
    d = d || { name: "", category: "Road", description: "", active: true };
    $("deptForm").innerHTML = `
      <input type="hidden" id="d_id" value="${d.id || ""}"/>
      <div class="field"><label>Authority name (Suggested Authority)</label><input type="text" id="d_name" value="${NS.esc(d.name)}"/></div>
      <div class="field"><label>Category</label><select id="d_cat">${catOptions(d.category)}</select></div>
      <div class="field"><label>Description</label><textarea id="d_desc">${NS.esc(d.description || "")}</textarea></div>
      <label style="display:flex;gap:8px;align-items:center"><input type="checkbox" id="d_active" ${d.active ? "checked" : ""} style="width:auto"/> Active</label>
      <div style="margin-top:12px;display:flex;gap:8px">
        <button class="btn btn-primary" id="d_save">${I18N.t("common.save")}</button>
        <button class="btn btn-ghost" id="d_cancel">${I18N.t("common.cancel")}</button>
      </div>`;
    $("d_save").onclick = async () => {
      const id = $("d_id").value || null;
      await API.upsertDepartment(id, {
        name: $("d_name").value.trim(), category: $("d_cat").value,
        description: $("d_desc").value.trim(), active: $("d_active").checked,
      });
      $("deptForm").innerHTML = "";
      loadDepartments(); NS.toast("Saved", "success");
    };
    $("d_cancel").onclick = () => ($("deptForm").innerHTML = "");
  }

  async function loadLocations() {
    const rows = await API.listLocations();
    $("locBody").innerHTML = rows.map((l) => `<tr>
      <td>${NS.esc(l.locality)}</td>
      <td>${NS.esc(l.taluk || "")}</td>
      <td>${NS.esc(l.zone || "")}</td>
      <td>${NS.esc(l.ward || "—")}</td>
      <td class="small">${l.latitude.toFixed(4)}, ${l.longitude.toFixed(4)}</td>
      <td><div class="row-actions">
        <button class="btn btn-sm btn-outline" data-edit="${l.id}">Edit</button>
        <button class="btn btn-sm btn-ghost" data-del="${l.id}">Delete</button>
      </div></td></tr>`).join("");
    $("locBody").querySelectorAll("[data-edit]").forEach((b) =>
      b.addEventListener("click", () => editLoc(rows.find((r) => r.id == b.dataset.edit))));
    $("locBody").querySelectorAll("[data-del]").forEach((b) =>
      b.addEventListener("click", async () => { await API.deleteLocation(b.dataset.del); loadLocations(); }));
  }

  function editLoc(l) {
    l = l || { locality: "", taluk: "Sholinganallur", district: "Chennai", zone: "Zone XV - Sholinganallur", ward: "", latitude: 12.916, longitude: 80.221 };
    $("locForm").innerHTML = `
      <input type="hidden" id="l_id" value="${l.id || ""}"/>
      <div class="form-row">
        <div class="field"><label>Locality</label><input type="text" id="l_locality" value="${NS.esc(l.locality)}"/></div>
        <div class="field"><label>Ward (official GCC — update as published)</label><input type="text" id="l_ward" value="${NS.esc(l.ward || "")}"/></div>
      </div>
      <div class="form-row">
        <div class="field"><label>Taluk (revenue)</label><input type="text" id="l_taluk" value="${NS.esc(l.taluk || "")}"/></div>
        <div class="field"><label>Zone (GCC)</label><input type="text" id="l_zone" value="${NS.esc(l.zone || "")}"/></div>
      </div>
      <div class="form-row">
        <div class="field"><label>Latitude</label><input type="number" step="0.00001" id="l_lat" value="${l.latitude}"/></div>
        <div class="field"><label>Longitude</label><input type="number" step="0.00001" id="l_lon" value="${l.longitude}"/></div>
      </div>
      <div style="display:flex;gap:8px">
        <button class="btn btn-primary" id="l_save">${I18N.t("common.save")}</button>
        <button class="btn btn-ghost" id="l_cancel">${I18N.t("common.cancel")}</button>
      </div>`;
    $("l_save").onclick = async () => {
      const id = $("l_id").value || null;
      await API.upsertLocation(id, {
        locality: $("l_locality").value.trim(), taluk: $("l_taluk").value.trim(),
        district: "Chennai", zone: $("l_zone").value.trim(), ward: $("l_ward").value.trim() || null,
        latitude: parseFloat($("l_lat").value), longitude: parseFloat($("l_lon").value),
      });
      $("locForm").innerHTML = ""; loadLocations(); NS.toast("Saved", "success");
    };
    $("l_cancel").onclick = () => ($("locForm").innerHTML = "");
  }

  function init() {
    $("addDept").addEventListener("click", () => editDept(null));
    $("addLoc").addEventListener("click", () => editLoc(null));
    document.addEventListener("ns:rerender", () => { loadDepartments(); loadLocations(); });
    loadDepartments(); loadLocations();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
