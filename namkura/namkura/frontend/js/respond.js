/* Namma Kural — citizen urgent (rapid) reports.

   Nothing on this page is invented locally:
   * every status, timestamp and timeline row is what the server returned, and
     the countdown is seeded from the server's `seconds_remaining` — the browser
     only ticks the clock face, it never decides whether anyone responded;
   * an overdue report is shown as escalated, which is the truth stored on the
     row, instead of "help is on the way";
   * `distance_km`/`volunteers_notified` are labelled exactly as what they are.
   Sending requires an explicit confirmation, as it is a consequential action. */
(function () {
  const $ = (id) => document.getElementById(id);
  const KINDS = ["fight", "crowd", "unauthorised_barricade", "obstruction", "other"];
  /* Statuses that still have work to do, so the card keeps refreshing. */
  const LIVE = ["Reported", "Acknowledged", "On Scene", "Escalated"];
  const POLL_MS = 20000;

  const state = {
    loc: null,            // {latitude, longitude, accuracy, address, locality, …}
    current: null,        // the rapid report being watched
    deadlineAt: null,     // local wall-clock guess of ack_deadline
    timer: null,
    poller: null,
    mine: [],
    busy: false,
    repairImages: [],
    repairRequest: 0,
  };
  let localities = [];
  let rmap = null;

  function kindLabel(kind) {
    return I18N.tOr("rapid.kind." + kind, kind);
  }

  /* ------------------------------ location ------------------------------ */
  function ensureMap(center) {
    if (!rmap) {
      rmap = NSMap.singleMarkerMap("respMap", {
        center: center || NSMap.PILOT_CENTER,
        onChange: onMapPick,
      });
    }
    return rmap;
  }

  function invalidateMap() {
    if (rmap && rmap.invalidateSize) rmap.invalidateSize();
  }

  function onMapPick(lat, lon) {
    state.loc = state.loc || {};
    state.loc.latitude = lat;
    state.loc.longitude = lon;
    setReadout(lat, lon, state.loc.accuracy);
    lookupAddress(lat, lon);
  }

  function setReadout(lat, lon, accuracy) {
    $("latOut").textContent = lat != null ? Number(lat).toFixed(5) : "—";
    $("lonOut").textContent = lon != null ? Number(lon).toFixed(5) : "—";
    $("accOut").textContent = accuracy != null ? accuracy + " m" : "—";
    if ($("manualLat")) $("manualLat").value = lat != null ? Number(lat).toFixed(5) : "";
    if ($("manualLon")) $("manualLon").value = lon != null ? Number(lon).toFixed(5) : "";
  }

  async function startGps() {
    state.loc = state.loc || {};
    state.loc.localityManual = false;
    if ($("localitySelect")) $("localitySelect").value = "";
    const status = $("gpsStatus");
    status.className = "alert alert-info";
    status.textContent = I18N.t("gps.requesting");
    try {
      const pos = await GPS.getPosition();
      await applyLocation(pos.latitude, pos.longitude, pos.accuracy);
      const weak = pos.accuracy && pos.accuracy > 50;
      status.className = "alert " + (weak ? "alert-warn" : "alert-success");
      status.textContent = I18N.t(weak ? "gps.lowacc" : "gps.detected");
    } catch (err) {
      const msg =
        err.reason === "unavailable" ? I18N.t("gps.unavailable")
        : err.reason === "timeout" ? I18N.t("gps.timeout")
        : I18N.t("gps.denied");
      status.className = "alert alert-error";
      status.textContent = msg + " " + I18N.t("gps.maptip");
      $("manualWrap").classList.remove("hidden");
      ensureMap();
      requestAnimationFrame(invalidateMap);
    }
  }

  async function applyLocation(lat, lon, accuracy) {
    state.loc = Object.assign(state.loc || {}, {
      latitude: lat, longitude: lon,
      accuracy: accuracy != null ? accuracy : (state.loc && state.loc.accuracy),
    });
    setReadout(lat, lon, accuracy);
    ensureMap([lat, lon]).setMarker(lat, lon, accuracy, true);
    requestAnimationFrame(invalidateMap);
    await lookupAddress(lat, lon);
  }

  /* Reverse geocoding is a lookup of the pilot reference data; when it is
     unavailable the coordinates still stand and no address is invented. */
  async function lookupAddress(lat, lon) {
    const manual = !!(state.loc && state.loc.localityManual);
    $("addrOut").textContent = I18N.t("common.loading");
    try {
      const r = await API.reverseGeocode(lat, lon);
      if (manual) {
        if (!state.loc.address) $("addrOut").textContent = state.loc.address || `${lat.toFixed(5)}, ${lon.toFixed(5)}`;
        syncManualArea();
        return;
      }
      state.loc.address = r.address || null;
      state.loc.locality = r.locality || null;
      state.loc.taluk = r.taluk || null;
      state.loc.district = r.district || null;
      state.loc.zone = r.zone || null;
      state.loc.ward = r.ward || null;
    } catch (e) {
      if (manual) { syncManualArea(); return; }
      state.loc.address = null;
      state.loc.locality = null;
      state.loc.taluk = null;
      state.loc.district = null;
      state.loc.zone = null;
      state.loc.ward = null;
      $("addrOut").textContent = `${lat.toFixed(5)}, ${lon.toFixed(5)}`;
      $("localityOut").textContent = I18N.t("common.not_available");
      $("zoneOut").textContent = "—";
      return;
    }
    $("addrOut").textContent = state.loc.address || `${lat.toFixed(5)}, ${lon.toFixed(5)}`;
    $("localityOut").textContent = state.loc.locality || "—";
    $("zoneOut").textContent = state.loc.zone || "—";
  }

  async function loadLocalities() {
    const sel = $("localitySelect");
    try {
      const res = await API.localities();
      localities = res.localities || [];
      localities.forEach((l) => {
        const opt = document.createElement("option");
        opt.value = l.locality;
        opt.textContent = l.locality;
        sel.appendChild(opt);
      });
    } catch (e) {
      /* offline: the picker keeps only the auto-detect option */
    }
  }

  function syncManualArea() {
    $("addrOut").textContent = state.loc.address || "—";
    $("localityOut").textContent = state.loc.locality || "—";
    $("zoneOut").textContent = state.loc.zone || "—";
  }

  function applyManualArea(name) {
    const area = localities.find((l) => l.locality === name);
    if (!area) return;
    state.loc = state.loc || {};
    state.loc.localityManual = true;
    state.loc.locality = area.locality;
    state.loc.taluk = area.taluk || null;
    state.loc.district = area.district || null;
    state.loc.zone = area.zone || null;
    state.loc.ward = area.ward != null ? String(area.ward) : null;
    state.loc.address = [area.locality, area.taluk, area.district]
      .filter(Boolean).join(", ");
    if (state.loc.latitude == null) {
      applyLocation(area.latitude, area.longitude, null);
      return;
    }
    syncManualArea();
  }

  function onLocalityChange() {
    const name = $("localitySelect").value;
    state.loc = state.loc || {};
    if (!name) {
      state.loc.localityManual = false;
      if (state.loc.latitude != null) lookupAddress(state.loc.latitude, state.loc.longitude);
      return;
    }
    applyManualArea(name);
  }

  /* ------------------------------ sending ------------------------------ */
  function buildPayload() {
    const description = $("desc").value.trim();
    if (description.length < 5) {
      NS.toast(I18N.t("resp.need_desc"), "error");
      return null;
    }
    if (!state.loc || state.loc.latitude == null) {
      NS.toast(I18N.t("resp.need_location"), "error");
      return null;
    }
    return {
      kind: $("kind").value,
      description,
      latitude: state.loc.latitude,
      longitude: state.loc.longitude,
      address: state.loc.address || null,
      locality: state.loc.locality || null,
      taluk: state.loc.taluk || null,
      district: state.loc.district || null,
      zone: state.loc.zone || null,
      ward: state.loc.ward || null,
    };
  }

  async function send() {
    if (state.busy) return;
    const payload = buildPayload();
    if (!payload) return;
    const ok = await NS.confirm({
      title: I18N.t("resp.confirm_title"),
      message: I18N.t("resp.confirm_text") +
        " " + kindLabel(payload.kind) +
        " — " + (payload.locality || `${payload.latitude.toFixed(4)}, ${payload.longitude.toFixed(4)}`) +
        ". " + I18N.t("resp.confirm_emergency"),
      confirmText: I18N.t("resp.send"),
    });
    if (!ok) return;

    const btn = $("sendBtn");
    const beforePhoto = $("beforePhoto").files && $("beforePhoto").files[0];
    state.busy = true;
    btn.disabled = true;
    const label = btn.querySelector("span");
    const oldLabel = label.textContent;
    label.textContent = I18N.t("resp.sending");
    try {
      const res = await API.createRapidReport(payload);
      let report = res.report;
      let photoError = null;
      if (beforePhoto) {
        try {
          report = await API.uploadRapidBefore(res.response_code, beforePhoto);
        } catch (e) {
          photoError = e;
        }
      }
      /* The server's own notes are shown verbatim — the target wording and the
         emergency number come from the API, not from a browser-side guess. */
      $("respNotice").innerHTML =
        `<div class="alert alert-success" role="status">` +
        `<strong>${NS.esc(I18N.tf("resp.recorded", { code: res.response_code }))}</strong>` +
        `<div class="small">${NS.esc(res.target_note || "")}</div>` +
        `<div class="small"><strong>${NS.esc(res.emergency_notice || "")}</strong></div></div>`;
      if (photoError) {
        $("respNotice").innerHTML +=
          `<div class="alert alert-error" role="alert">${NS.esc(I18N.t("resp.before_photo_failed"))} ${NS.esc(photoError.message)}</div>`;
      }
      $("desc").value = "";
      $("beforePhoto").value = "";
      show(report);
      await loadMine();
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (e) {
      NS.toast(e.message || I18N.t("state.something_wrong"), "error", 6000);
    } finally {
      state.busy = false;
      btn.disabled = false;
      label.textContent = oldLabel;
    }
  }

  /* --------------------------- live status card --------------------------- */
  function stopTimers() {
    if (state.timer) { clearInterval(state.timer); state.timer = null; }
    if (state.poller) { clearInterval(state.poller); state.poller = null; }
  }

  function mmss(total) {
    const s = Math.max(0, Math.round(total));
    const m = Math.floor(s / 60);
    return String(m).padStart(2, "0") + ":" + String(s % 60).padStart(2, "0");
  }

  /* Only the seconds face is recomputed locally; `seconds_remaining` came from
     the server at read time, so the card cannot show a status the database
     does not hold. Once it reaches zero the text says "target passed" and the
     next refresh brings the real Escalated status. */
  function remainingNow(r) {
    if (r.status !== "Reported" || !state.deadlineAt) return null;
    return Math.round((state.deadlineAt - Date.now()) / 1000);
  }

  function timeLeftLine(r) {
    const left = remainingNow(r);
    if (left == null) return "";
    if (left > 0) {
      return `<div class="countdown">${NS.esc(I18N.tf("resp.time_left", { time: mmss(left) }))}</div>`;
    }
    return `<div class="countdown over">${NS.esc(I18N.tf("resp.time_over", { target: r.target_seconds }))}</div>`;
  }

  function stepLine(r) {
    switch (r.status) {
      case "Reported":
        return `<div class="alert alert-info">${NS.esc(I18N.tf("resp.step_reported", { count: r.volunteers_notified }))}</div>`;
      case "Acknowledged":
        return `<div class="alert alert-info">${NS.esc(I18N.tf("resp.step_taken", { name: r.assigned_name || I18N.t("resp.responder") }))}</div>`;
      case "On Scene":
        return `<div class="alert alert-info">${NS.esc(I18N.tf("resp.step_onscene", { name: r.assigned_name || I18N.t("resp.responder") }))}</div>`;
      case "Cleared":
        return `<div class="alert alert-success">${NS.esc(I18N.t("resp.step_cleared"))}</div>`;
      case "Escalated":
        return `<div class="alert alert-warn">${NS.esc(I18N.t("resp.step_escalated"))}</div>`;
      case "Cancelled":
        return `<div class="alert">${NS.esc(I18N.t("resp.step_cancelled"))}</div>`;
      default:
        return "";
    }
  }

  function timelineHtml(r) {
    if (!r.events || !r.events.length) return "";
    return `<ul class="timeline">` + r.events.map((e) => `
      <li class="done">
        <span class="node"></span>
        <div class="t-title">${NS.esc(I18N.tOr("status." + String(e.status).replace(/\s+/g, ""), e.status))}</div>
        <div class="t-meta">${NS.esc(NS.fmtDateTime(e.created_at))} · ${NS.esc(e.actor_label || "—")}${e.actor_role ? " (" + NS.esc(I18N.tOr("role." + e.actor_role, e.actor_role)) + ")" : ""}</div>
        ${e.note ? `<div class="t-remark">${NS.esc(e.note)}</div>` : ""}
      </li>`).join("") + `</ul>`;
  }

  function clearRepairImages() {
    state.repairImages.forEach((url) => URL.revokeObjectURL(url));
    state.repairImages = [];
  }

  async function renderUrgentRepair(r) {
    const host = $("urgentRepairDetails");
    if (!host || !r.complaint_code) return;
    clearRepairImages();
    const requestId = ++state.repairRequest;
    host.innerHTML = `<p class="small muted">${NS.esc(I18N.t("state.loading"))}</p>`;
    try {
      const view = await API.repairView(r.complaint_code);
      if (requestId !== state.repairRequest || !state.current ||
          state.current.response_code !== r.response_code) return;
      const active = view.evidence.filter((e) => !e.superseded_by_id)[0] || view.evidence[0];
      if (!view.can_view_evidence) {
        host.innerHTML = `<div class="card card-flat" style="margin-top:14px;background:var(--blue-050)">
          <strong>${NS.esc(I18N.t("resp.repair_status"))}</strong>
          <div class="kv"><div class="k">${NS.esc(I18N.t("common.status"))}</div><div class="v">${NS.statusBadge(view.status)}</div></div>
          <p class="small muted">${NS.esc(I18N.t("resp.repair_private"))}</p></div>`;
        return;
      }
      if (!active) {
        host.innerHTML = `<div class="card card-flat" style="margin-top:14px;background:var(--blue-050)">
          <strong>${NS.esc(I18N.t("resp.repair_status"))}</strong>
          <div class="kv"><div class="k">${NS.esc(I18N.t("common.status"))}</div><div class="v">${NS.statusBadge(view.status)}</div></div>
          <p class="small muted">${NS.esc(I18N.t("resp.repair_pending"))}</p></div>`;
        return;
      }

      const beforePath = active.before_url || active.original_url || "";
      const requestImages = [];
      let beforeUrl = beforePath;
      let afterUrl;
      try {
        if (beforePath.startsWith("/api/")) {
          beforeUrl = await API.loadPrivateImage(beforePath);
          requestImages.push(beforeUrl);
        }
        afterUrl = await API.loadEvidenceImage(view.complaint_code, active.id);
        requestImages.push(afterUrl);
      } catch (e) {
        requestImages.forEach((url) => URL.revokeObjectURL(url));
        throw e;
      }
      if (requestId !== state.repairRequest || !state.current ||
          state.current.response_code !== r.response_code) {
        requestImages.forEach((url) => URL.revokeObjectURL(url));
        return;
      }
      state.repairImages.push(...requestImages);
      const answered = view.feedback.some((f) => f.evidence_id === active.id);
      const feedbackForm = view.can_give_feedback && !answered
        ? `<div class="field" style="margin-top:10px">
             <label for="urgentFeedbackNote">${NS.esc(I18N.t("rep.fb_note_label"))}</label>
             <textarea id="urgentFeedbackNote" rows="2" maxlength="1000"
               placeholder="${NS.esc(I18N.t("rep.fb_note_ph"))}"></textarea>
           </div>
           <div class="btn-group">
             <button class="btn btn-primary btn-sm" type="button" data-urgent-feedback="complete">${NS.esc(I18N.t("rep.fb_complete"))}</button>
             <button class="btn btn-outline btn-sm" type="button" data-urgent-feedback="remains">${NS.esc(I18N.t("rep.fb_remains"))}</button>
           </div>`
        : "";
      const feedbackHistory = view.feedback.map((f) =>
        `<p class="small muted">${NS.esc(I18N.t(f.verdict === "complete" ? "rep.fb_complete" : "rep.fb_remains"))}` +
        `${f.note ? " — " + NS.esc(f.note) : ""}</p>`
      ).join("");
      host.innerHTML = `<div class="card card-flat" style="margin-top:14px;background:var(--blue-050)">
        <h3>${NS.esc(I18N.t("rep.compare_title"))}</h3>
        <div class="kv"><div class="k">${NS.esc(I18N.t("common.status"))}</div><div class="v">${NS.statusBadge(view.status)}</div></div>
        <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin-top:10px">
          ${beforeUrl ? `<figure style="margin:0"><img src="${NS.esc(beforeUrl)}" alt="${NS.esc(I18N.t("rep.tag_before"))}" style="width:100%;max-height:240px;object-fit:cover;border-radius:8px" /><figcaption>${NS.esc(I18N.t("rep.tag_before"))}</figcaption></figure>` : ""}
          <figure style="margin:0"><img src="${NS.esc(afterUrl)}" alt="${NS.esc(I18N.t("rep.tag_after"))}" style="width:100%;max-height:240px;object-fit:cover;border-radius:8px" /><figcaption>${NS.esc(I18N.t("rep.tag_after"))}</figcaption></figure>
        </div>
        <p style="margin:8px 0">${NS.esc(active.description)}</p>
        ${active.completion_note ? `<p class="small muted">${NS.esc(active.completion_note)}</p>` : ""}
        ${view.can_give_feedback ? `<h3 style="margin-top:12px">${NS.esc(I18N.t("rep.fb_title"))}</h3>${feedbackForm}${feedbackHistory}` : feedbackHistory}
      </div>`;
      host.querySelectorAll("[data-urgent-feedback]").forEach((button) =>
        button.addEventListener("click", () =>
          submitUrgentFeedback(r.complaint_code, button.dataset.urgentFeedback)
        )
      );
    } catch (e) {
      if (requestId !== state.repairRequest) return;
      host.innerHTML = `<div class="alert alert-error" role="alert">${NS.esc(e.message || I18N.t("state.something_wrong"))}</div>`;
    }
  }

  async function submitUrgentFeedback(code, verdict) {
    const note = $("urgentFeedbackNote") ? $("urgentFeedbackNote").value.trim() : "";
    if (verdict === "remains" && note.length < 3) {
      NS.toast(I18N.t("rep.need_note"), "error");
      return;
    }
    try {
      await API.repairFeedback(code, { verdict, note: note || null });
      NS.toast(I18N.t("rep.feedback_saved"), "success");
      if (state.current) await renderUrgentRepair(state.current);
    } catch (e) {
      NS.toast(e.message || I18N.t("state.something_wrong"), "error", 6000);
    }
  }

  function renderLive(r) {
    stopTimers();
    clearRepairImages();
    state.repairRequest += 1;
    state.current = r;
    if (r.status === "Reported" && r.seconds_remaining != null) {
      state.deadlineAt = Date.now() + r.seconds_remaining * 1000;
    } else {
      state.deadlineAt = null;
    }

    /* Every citizen-supplied string is escaped: a report description is
       untrusted text and must never reach the DOM as markup. Only the status
       badge is pre-built HTML. */
    const closed = r.status === "Cleared" || r.status === "Cancelled";
    const kv = [
      [I18N.t("resp.kind_label"), NS.esc(kindLabel(r.kind))],
      [I18N.t("tbl.problem"), NS.esc(r.description)],
      [I18N.t("form.location"), NS.esc(r.locality || r.address || `${r.latitude}, ${r.longitude}`)],
      [I18N.t("resp.coords_label"), NS.esc(`${Number(r.latitude).toFixed(5)}, ${Number(r.longitude).toFixed(5)}`)],
      [I18N.t("common.status"), NS.statusBadge(r.status)],
      [I18N.t("common.created"), NS.esc(NS.fmtDateTime(r.created_at))],
      [I18N.t("resp.target_label"), NS.esc(I18N.tf("resp.target_value", { seconds: r.target_seconds }))],
      [I18N.t("resp.witnesses_label"), NS.esc(I18N.tf("resp.witnesses_value", { count: r.volunteers_notified }))],
    ];
    if (r.distance_km != null) {
      kv.push([I18N.t("resp.straight_line"), NS.esc(I18N.tf("resp.straight_line_value", { km: r.distance_km }))]);
    }
    if (r.assigned_name) kv.push([I18N.t("resp.responder"), NS.esc(r.assigned_name)]);

    $("liveCard").innerHTML = `
      <div class="card-head">
        <h2>${NS.esc(I18N.t("resp.live_title"))} ${NS.esc(r.response_code)}</h2>
        ${closed ? "" : `<button class="btn btn-ghost btn-sm" id="refreshLive" type="button">${NS.esc(I18N.t("common.refresh"))}</button>`}
      </div>
      ${timeLeftLine(r)}
      ${stepLine(r)}
      <div class="kv">${kv.map(([k, v]) =>
        `<div class="k">${NS.esc(k)}</div><div class="v">${v}</div>`).join("")}</div>
      <p class="small muted">${NS.esc(I18N.t("resp.target_note"))}</p>
      ${timelineHtml(r)}
      ${r.complaint_code ? `<div id="urgentRepairDetails"></div>` : ""}
      ${closed ? "" : `<div style="margin-top:14px">
        <button class="btn btn-outline btn-sm" id="cancelLive" type="button">${NS.esc(I18N.t("resp.cancel"))}</button>
      </div>`}`;

    $("refreshLive") && $("refreshLive").addEventListener("click", () => refresh(r.response_code));
    $("cancelLive") && $("cancelLive").addEventListener("click", () => cancel(r));
    if (r.complaint_code) renderUrgentRepair(r);

    if (!closed) {
      if (r.status === "Reported") state.timer = setInterval(() => tick(r), 1000);
      state.poller = setInterval(() => refresh(r.response_code), POLL_MS);
    }
  }

  function tick(r) {
    const box = document.querySelector("#liveCard .countdown");
    if (!box) { stopTimers(); return; }
    const left = remainingNow(r);
    if (left == null) { stopTimers(); return; }
    if (left > 0) {
      box.textContent = I18N.tf("resp.time_left", { time: mmss(left) });
      return;
    }
    box.classList.add("over");
    box.textContent = I18N.tf("resp.time_over", { target: r.target_seconds });
    stopTimers();
    /* The escalation happens on the server, so the card asks for the row again
       instead of declaring the outcome itself. */
    refresh(r.response_code);
  }

  async function refresh(code) {
    try {
      const r = await API.getRapidReport(code);
      renderLive(r);
      loadMine();
    } catch (e) {
      NS.toast(e.message || I18N.t("state.something_wrong"), "error");
    }
  }

  function show(r) {
    renderLive(r);
    if (Voice && Voice.isActive()) {
      Voice.announce("resp.announced", {
        code: r.response_code,
        status: I18N.tOr("status." + String(r.status).replace(/\s+/g, ""), r.status),
      });
    }
  }

  async function cancel(r) {
    const ok = await NS.confirm({
      title: I18N.t("resp.cancel"),
      message: I18N.tf("resp.cancel_confirm", { code: r.response_code }),
      confirmText: I18N.t("resp.cancel"),
      danger: true,
    });
    if (!ok) return;
    try {
      const next = await API.cancelRapidReport(r.response_code, I18N.t("resp.cancel_note"));
      renderLive(next);
      await loadMine();
      NS.toast(I18N.t("resp.cancelled_toast"), "success");
    } catch (e) {
      NS.toast(e.message || I18N.t("state.something_wrong"), "error", 6000);
    }
  }

  /* ----------------------------- my reports ----------------------------- */
  async function loadMine() {
    const box = $("mineList");
    try {
      state.mine = await API.myRapidReports();
    } catch (e) {
      box.innerHTML = `<div class="alert alert-error">${NS.esc(e.message || I18N.t("state.something_wrong"))}</div>`;
      return;
    }
    if (!state.mine.length) {
      box.innerHTML = `<div class="state-box"><div class="state-title">${NS.esc(I18N.t("resp.mine_empty_title"))}</div>
        <p>${NS.esc(I18N.t("resp.mine_empty_text"))}</p></div>`;
      return;
    }
    box.innerHTML = state.mine.map((r) => `
      <div class="list-row">
        <div>
          <strong>${NS.esc(r.response_code)}</strong>${r.is_demo ? ` <span class="tag-demo">${NS.esc(I18N.t("common.demo"))}</span>` : ""}
          <div class="small muted">${NS.esc(kindLabel(r.kind))} · ${NS.esc(r.locality || "—")} · ${NS.esc(NS.fmtDateTime(r.created_at))}</div>
          <div class="small">${NS.esc(r.description).slice(0, 120)}</div>
        </div>
        <div class="right">
          ${NS.statusBadge(r.status)}
          <div class="small muted">${NS.esc(r.status === "Reported" && r.seconds_remaining > 0
            ? I18N.tf("resp.time_left", { time: mmss(r.seconds_remaining) })
            : I18N.t("resp.see_live"))}</div>
          <button class="btn btn-outline btn-sm" type="button" data-open="${NS.esc(r.response_code)}">${NS.esc(I18N.t("resp.open"))}</button>
        </div>
      </div>`).join("") +
      `<p class="small muted">${NS.esc(I18N.t("resp.privacy_note"))}</p>`;
    box.querySelectorAll("[data-open]").forEach((b) =>
      b.addEventListener("click", () => refresh(b.dataset.open)));
  }

  /* ------------------------------- wiring ------------------------------- */
  function init() {
    $("redetect").addEventListener("click", startGps);
    $("manualToggle").addEventListener("click", () => {
      $("manualForm").classList.toggle("hidden");
      ensureMap();
      invalidateMap();
      if (!$("manualLat").value) $("manualLat").value = NSMap.PILOT_CENTER[0].toFixed(5);
      if (!$("manualLon").value) $("manualLon").value = NSMap.PILOT_CENTER[1].toFixed(5);
    });
    $("manualApply").addEventListener("click", () => {
      const lat = parseFloat($("manualLat").value);
      const lon = parseFloat($("manualLon").value);
      if (isNaN(lat) || isNaN(lon) || lat < -90 || lat > 90 || lon < -180 || lon > 180) {
        NS.toast(I18N.t("form.invalid_coordinates"), "error");
        return;
      }
      state.loc = state.loc || {};
      state.loc.localityManual = $("localitySelect").value ? true : state.loc.localityManual;
      applyLocation(lat, lon, null);
    });
    $("localitySelect").addEventListener("change", onLocalityChange);
    $("sendBtn").addEventListener("click", send);
    $("reloadMine").addEventListener("click", loadMine);
    document.addEventListener("ns:rerender", () => {
      if (state.current) refresh(state.current.response_code);
      loadMine();
    });
    /* A hidden tab must not keep polling; the card refreshes on its own when
       the citizen comes back. */
    document.addEventListener("visibilitychange", () => {
      if (document.hidden) stopTimers();
      else if (state.current) refresh(state.current.response_code);
    });

    ensureMap();
    loadLocalities();
    loadMine();
    startGps();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
