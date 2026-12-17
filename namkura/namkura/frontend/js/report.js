/* Namma Kural — Citizen report page controller.
   Flow: capture/upload -> GPS -> map -> AI analysis -> details -> submit.
   Includes localStorage draft (offline/poor-internet) support. */
(function () {
  const DRAFT_KEY = "ns_report_draft_v1";
  const state = {
    step: 1,
    file: null,
    imageDataUrl: null,      // in-memory only: preview of the chosen photo
    imageThumb: null,        // small draft-safe preview (never the full photo)
    imageUrl: null,          // server URL returned by /api/ai/analyze
    ai: null,                // AI analysis result
    loc: null,               // {latitude, longitude, accuracy, address, locality, taluk, district, zone, ward}
    manualMode: false,
    categoryTouched: false,  // user edited the category: never overwrite it
  };

  let emap = null; // editable map
  let localities = []; // pilot localities for the local-area picker
  let draftTimer = null; // debounce timer for draft writes
  let readToken = 0; // guards against a slow file read overwriting a newer pick
  let aiBusy = false; // a /api/ai/analyze request is in flight
  let aiQueued = false; // a re-run was requested while one was in flight
  let uploadPromise = null; // downscaled upload blob (large photos only)

  const $ = (id) => document.getElementById(id);

  function setStep(n) {
    state.step = n;
    const panel = $("step-" + n);
    // Exactly one panel is visible at a time. If the target panel is already
    // the visible one, skip the class swap: re-adding "active" would replay
    // the fade animation and look like a blink. The form DOM is never
    // recreated here — panels are only shown/hidden, so every value the user
    // has entered stays untouched.
    const activePanels = document.querySelectorAll(".step-panel.active");
    if (!(panel && panel.classList.contains("active") && activePanels.length === 1)) {
      document.querySelectorAll(".step-panel").forEach((p) => p.classList.remove("active"));
      if (panel) panel.classList.add("active");
    }
    // Step 2 hosts the map: make sure it exists and is correctly sized.
    if (n === 2) {
      ensureMap();
      // Size the map after the browser has painted the freshly shown panel,
      // and once more after the fade transition ends, so tiles never flash
      // on slower devices.
      requestAnimationFrame(invalidateMap);
      setTimeout(invalidateMap, 320);
    }
    document.querySelectorAll(".step-chip").forEach((c) => {
      const cn = parseInt(c.dataset.step, 10);
      c.classList.toggle("active", cn === n);
      c.classList.toggle("done", cn < n);
    });
    window.scrollTo(0, 0);
    saveDraft();
  }

  /* ----------------------------- Step 1: image ----------------------------- */
  /* Small JPEG preview kept in the draft (never the full-size image). */
  function makeThumb(dataUrl) {
    return new Promise((resolve) => {
      try {
        const img = new Image();
        img.onload = () => {
          try {
            const max = 480;
            const scale = Math.min(1, max / Math.max(img.width, img.height));
            const c = document.createElement("canvas");
            c.width = Math.max(1, Math.round(img.width * scale));
            c.height = Math.max(1, Math.round(img.height * scale));
            c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
            resolve(c.toDataURL("image/jpeg", 0.72));
          } catch (err) {
            resolve(null);
          }
        };
        img.onerror = () => resolve(null);
        img.src = dataUrl;
      } catch (err) {
        resolve(null);
      }
    });
  }

  /* Downscale a photo to a web-friendly upload size. Photos above ~2 MB are
     sent as a 1600px JPEG instead of the original: uploads stay fast on poor
     connections and never hit the server's image size limit. */
  function makeUploadBlob(dataUrl) {
    return new Promise((resolve) => {
      try {
        const img = new Image();
        img.onload = () => {
          try {
            const max = 1600;
            const scale = Math.min(1, max / Math.max(img.width, img.height));
            const c = document.createElement("canvas");
            c.width = Math.max(1, Math.round(img.width * scale));
            c.height = Math.max(1, Math.round(img.height * scale));
            c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
            c.toBlob((blob) => resolve(blob), "image/jpeg", 0.85);
          } catch (err) {
            resolve(null);
          }
        };
        img.onerror = () => resolve(null);
        img.src = dataUrl;
      } catch (err) {
        resolve(null);
      }
    });
  }

  function onFile(file) {
    if (!file) return;
    if (!file.type.startsWith("image/")) {
      NS.toast(I18N.t("ai.unavailable"), "error");
      return;
    }
    const my = ++readToken; // a newer pick supersedes this read
    state.file = file;
    const reader = new FileReader();
    reader.onload = (e) => {
      if (my !== readToken) return; // a newer image was chosen meanwhile
      // All updates happen in one task, so the browser paints a single frame:
      // preview on, step switched, draft queued — no intermediate flash.
      state.imageDataUrl = e.target.result;
      $("previewImg").src = e.target.result;
      $("previewWrap").classList.remove("hidden");
      // Keep only a small thumbnail in the draft: persisting the full-size
      // photo made every save heavy and the page stutter.
      makeThumb(e.target.result).then((thumb) => {
        if (thumb && my === readToken) {
          state.imageThumb = thumb;
          saveDraft();
        }
      });
      // Large photos are downscaled before the AI upload (faster on poor
      // connections + never hits the server size limit); small ones go as-is.
      uploadPromise = file.size > 2 * 1024 * 1024
        ? makeUploadBlob(e.target.result)
        : Promise.resolve(null);
      saveDraft();
      // Immediately begin the location process (per spec).
      setStep(2);
      startGps();
      // Kick off AI analysis in the background; results shown on step 3.
      runAi();
    };
    reader.onerror = () => {
      if (my !== readToken) return;
      NS.toast(I18N.t("ai.unavailable"), "error");
    };
    reader.readAsDataURL(file);
  }

  /* ----------------------------- Step 2: GPS ------------------------------- */
  /* Shared handler when the user clicks/taps the map or drags the pin. */
  function onMapPick(lat, lon) {
    state.loc = state.loc || {};
    state.loc.latitude = lat;
    state.loc.longitude = lon;
    $("latOut").textContent = lat.toFixed(5);
    $("lonOut").textContent = lon.toFixed(5);
    $("manualLat").value = lat.toFixed(5);
    $("manualLon").value = lon.toFixed(5);
    lookupAddress(lat, lon);
    saveDraft();
  }

  /* Create the editable map once. Safe to call repeatedly. */
  function ensureMap(center) {
    if (!emap) {
      emap = NSMap.singleMarkerMap("reportMap", {
        center: center || NSMap.PILOT_CENTER,
        onChange: onMapPick,
      });
    }
    return emap;
  }

  /* Leaflet needs this when the container was hidden while initialised. */
  function invalidateMap() {
    if (emap && emap.invalidateSize) emap.invalidateSize();
  }

  async function startGps() {
    // A fresh detection re-enables automatic area detection.
    state.loc = state.loc || {};
    state.loc.localityManual = false;
    if ($("localitySelect")) $("localitySelect").value = "";
    const status = $("gpsStatus");
    status.innerHTML = `<span class="spinner dark"></span> ${I18N.t("gps.requesting")}`;
    try {
      const pos = await GPS.getPosition();
      state.manualMode = false;
      await applyLocation(pos.latitude, pos.longitude, pos.accuracy, true);
      if (pos.accuracy && pos.accuracy > 50) {
        status.innerHTML = `<div class="alert alert-warn">${I18N.t("gps.lowacc")}</div>`;
      } else {
        status.innerHTML = `<div class="alert alert-success">${I18N.t("gps.detected")}</div>`;
      }
    } catch (err) {
      const msg =
        err.reason === "unavailable" ? I18N.t("gps.unavailable")
        : err.reason === "timeout" ? I18N.t("gps.timeout")
        : I18N.t("gps.denied");
      status.innerHTML =
        `<div class="alert alert-error">${NS.esc(msg)}</div>` +
        `<div class="alert alert-info" style="margin-top:8px">${NS.esc(I18N.t("gps.maptip"))}</div>`;
      offerManual();
      ensureMap();
      invalidateMap();
    }
  }

  function offerManual() {
    $("manualWrap").classList.remove("hidden");
  }

  async function applyLocation(lat, lon, accuracy, fromGps) {
    state.loc = Object.assign(state.loc || {}, {
      latitude: lat, longitude: lon,
      accuracy: accuracy != null ? accuracy : state.loc && state.loc.accuracy,
    });
    $("latOut").textContent = lat.toFixed(5);
    $("lonOut").textContent = lon.toFixed(5);
    $("accOut").textContent = accuracy != null ? accuracy + " m" : "—";

    ensureMap([lat, lon]).setMarker(lat, lon, accuracy, true);
    requestAnimationFrame(invalidateMap);

    // Manual lat/lon inputs reflect current marker
    $("manualLat").value = lat.toFixed(5);
    $("manualLon").value = lon.toFixed(5);

    await lookupAddress(lat, lon);
    saveDraft();
  }

  async function lookupAddress(lat, lon) {
    const manual = !!(state.loc && state.loc.localityManual);
    $("addrOut").textContent = I18N.t("common.loading");
    try {
      const r = await API.reverseGeocode(lat, lon);
      if (manual) {
        // Keep the local area the user selected; only fill the street address
        // when we do not have one yet.
        if (!state.loc.address) {
          state.loc.address = r.address ||
            `${state.loc.locality || ""}, ${state.loc.taluk || ""}, ${state.loc.district || ""}`
              .replace(/^,\s*/, "");
        }
        syncManualArea();
        return;
      }
      state.loc.address = r.address || `${r.locality || ""}, ${r.taluk || ""}, ${r.district || ""}`.replace(/^,\s*/, "");
      state.loc.locality = r.locality;
      state.loc.taluk = r.taluk;
      state.loc.district = r.district;
      state.loc.zone = r.zone;
      state.loc.ward = r.ward;
      $("addrOut").textContent = state.loc.address || "—";
      $("localityOut").textContent = r.locality || "—";
      $("zoneOut").textContent = r.zone || "—";
      $("srcOut").textContent = r.source || "—";
    } catch (e) {
      if (manual) {
        // The lookup server is unreachable, but the selected area stays valid.
        $("addrOut").textContent = state.loc.address || `${lat.toFixed(5)}, ${lon.toFixed(5)}`;
        syncManualArea();
        return;
      }
      // Lookup server unreachable: show the captured coordinates, never invent
      // an address, and clear stale administrative fields.
      state.loc.address = null;
      state.loc.locality = null;
      state.loc.taluk = null;
      state.loc.district = null;
      state.loc.zone = null;
      state.loc.ward = null;
      $("addrOut").textContent = `${lat.toFixed(5)}, ${lon.toFixed(5)}`;
      $("localityOut").textContent = "—";
      $("zoneOut").textContent = "—";
      $("srcOut").textContent = I18N.t("common.not_available");
    }
  }

  /* ---------------------- Step 2: local-area picker ------------------------ */
  /* If automatic detection is missing or wrong, the citizen can pick the local
     area directly. The list is loaded from the backend (pilot localities). */
  async function loadLocalities() {
    const sel = $("localitySelect");
    if (!sel) return;
    try {
      const res = await API.localities();
      localities = res.localities || [];
      localities.forEach((l) => {
        const opt = document.createElement("option");
        opt.value = l.locality;
        opt.textContent = l.locality;
        sel.appendChild(opt);
      });
      // A restored draft may already carry a saved manual selection.
      if (state.loc && state.loc.localityManual && state.loc.locality) {
        sel.value = state.loc.locality;
      }
    } catch (e) {
      /* backend unreachable: the picker keeps only the auto-detect option */
    }
  }

  /* Reflect the manually selected area in the readouts. */
  function syncManualArea() {
    $("addrOut").textContent = state.loc.address || "—";
    $("localityOut").textContent = state.loc.locality || "—";
    $("zoneOut").textContent = state.loc.zone || "—";
    $("srcOut").textContent = I18N.t("loc.manualSource");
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
    state.loc.address = `${area.locality}, ${area.taluk || ""}, ${area.district || ""}`
      .replace(/,\s*$/, "")
      .replace(/,\s*,/g, ", ");
    // No pin yet (GPS denied/unavailable): place it at the area centre so the
    // rest of the flow (analysis, submit) can continue.
    if (state.loc.latitude == null) {
      applyLocation(area.latitude, area.longitude, null, false);
    }
    syncManualArea();
    saveDraft();
  }

  function onLocalityChange() {
    const name = $("localitySelect").value;
    state.loc = state.loc || {};
    if (!name) {
      // Back to automatic detection for the current pin.
      state.loc.localityManual = false;
      if (state.loc.latitude != null) {
        lookupAddress(state.loc.latitude, state.loc.longitude);
      } else {
        $("srcOut").textContent = "—";
      }
      saveDraft();
      return;
    }
    applyManualArea(name);
  }

  /* ----------------------------- Step 3: AI -------------------------------- */
  async function runAi(queueIfBusy = false) {
    // Single-flight: never let two analyses run at once. Without this, the
    // upload-triggered run plus a "Next"/re-analyze would render the panel
    // twice (spinner → result → spinner → result), which looks like blinking.
    if (aiBusy) {
      if (queueIfBusy) aiQueued = true;
      return;
    }
    aiBusy = true;
    const hint = $("hintSelect") ? $("hintSelect").value : null;
    $("aiPanel").innerHTML = `<div class="alert alert-info"><span class="spinner dark"></span> ${I18N.t("ai.analyzing")}</div>`;
    try {
      const fd = new FormData();
      if (state.file) {
        const up = uploadPromise;
        const blob = up ? await up : null;
        if (blob) fd.append("file", blob, "photo.jpg");
        else fd.append("file", state.file, state.file.name || "photo.jpg");
      }
      if (hint) fd.append("hint", hint);
      const res = await API.analyze(fd);
      state.ai = res;
      if (res.image_url) state.imageUrl = res.image_url;
      renderAi(res);
      prefillForm(res);
      saveDraft();
    } catch (e) {
      // Keep the previous analysis (it must survive per spec); only a
      // first-ever failure shows the unavailable notice.
      if (state.ai) {
        renderAi(state.ai);
        NS.toast(I18N.t("ai.unavailable"), "error");
      } else {
        $("aiPanel").innerHTML = `<div class="alert alert-warn">${I18N.t("ai.unavailable")}</div>`;
        prefillForm(null);
      }
    } finally {
      aiBusy = false;
      if (aiQueued) {
        aiQueued = false;
        runAi(); // trailing run for a hint change / explicit re-analyze
      }
    }
  }

  function renderAi(res) {
    const conf = Math.round(res.confidence);
    $("aiPanel").innerHTML = `
      <div class="card ai-panel">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:8px;">
          <h3 style="margin:0">${I18N.t("ai.title")}</h3>
          <span class="tag-proto">${NS.esc(NS.aiLabel(res.label))}</span>
        </div>
        <div class="ai-row"><span class="k">${I18N.t("ai.detected")}</span><span class="v">${NS.esc(NS.issueLabel(res.detected_issue))}</span></div>
        <div class="ai-row"><span class="k">${I18N.t("ai.category")}</span><span class="v">${I18N.tOr("cat." + res.category, res.category)}</span></div>
        <div class="ai-row"><span class="k">${I18N.t("ai.severity")}</span><span class="v">${NS.sevBadge(res.severity)}</span></div>
        <div class="ai-row" style="display:block">
          <span class="k">${I18N.t("ai.confidence")}: ${conf}%</span>
          <div class="conf-bar"><span style="width:${conf}%"></span></div>
        </div>
        <p class="small" style="margin:10px 0 0"><strong>${I18N.t("ai.why")}</strong> ${NS.esc(NS.reasonLabel(res.detected_issue, res.severity_reason))}</p>
      </div>`;
  }

  function prefillForm(res) {
    if (!res) return;
    // Never overwrite a category the user picked themselves.
    if ($("category") && !state.categoryTouched) $("category").value = res.category;
    if ($("severityOut")) $("severityOut").innerHTML = NS.sevBadge(res.severity);
    if ($("detectedOut")) $("detectedOut").textContent = NS.issueLabel(res.detected_issue);
    if ($("desc") && !$("desc").value) {
      // The prefilled sentence becomes the citizen's own complaint text, so it
      // is written in the language they are reading the form in.
      $("desc").value =
        NS.issueLabel(res.detected_issue) +
        " — " +
        NS.reasonLabel(res.detected_issue, res.severity_reason);
    }
    state.severity = res.severity;
    state.severityReason = res.severity_reason;
  }

  /* ----------------------------- Step 4: submit ---------------------------- */
  function validateForm() {
    const name = $("name").value.trim();
    const mobile = $("mobile").value.trim();
    if (!name || mobile.length < 6) {
      NS.toast(I18N.t("form.required"), "error");
      return null;
    }
    if (!state.loc || state.loc.latitude == null) {
      NS.toast(I18N.t("gps.denied"), "error");
      return null;
    }
    return {
      name,
      mobile,
      email: $("email").value.trim() || null,
      sms_consent: $("smsConsent").checked,
      category: $("category").value,
      description: $("desc").value.trim() || null,
      ai_detected_issue: state.ai ? state.ai.detected_issue : null,
      ai_confidence: state.ai ? state.ai.confidence : null,
      ai_mode: state.ai ? state.ai.mode : "prototype",
      severity: state.severity || "Medium",
      severity_reason: state.severityReason || null,
      latitude: state.loc.latitude,
      longitude: state.loc.longitude,
      gps_accuracy: state.loc.accuracy || null,
      address: state.loc.address || null,
      locality: state.loc.locality || null,
      taluk: state.loc.taluk || null,
      district: state.loc.district || null,
      zone: state.loc.zone || null,
      ward: state.loc.ward || null,
      image_url: state.imageUrl || null,
    };
  }

  async function submit() {
    const payload = validateForm();
    if (!payload) return;
    const btn = $("submitBtn");
    btn.disabled = true;
    btn.innerHTML = `<span class="spinner"></span> ${I18N.t("btn.submit")}`;
    try {
      const res = await API.createComplaint(payload);
      clearDraft();
      showSuccess(res);
    } catch (e) {
      // Offline / server unavailable: keep the draft so nothing is lost.
      saveDraft();
      NS.toast(e.message || I18N.t("state.something_wrong"), "error");
      $("offlineNote").classList.remove("hidden");
    } finally {
      btn.disabled = false;
      btn.innerHTML = I18N.t("btn.submit");
    }
  }

  function showSuccess(res) {
    const c = res.complaint;
    const reporterNextStep = Auth.isLoggedIn()
      ? `<p class="small muted">${NS.esc(I18N.t("report.followup_note"))}</p>
        <a class="btn btn-outline" href="my-activity.html">${NS.esc(I18N.t("report.followup_dashboard"))}</a>`
      : `<p class="small muted">${NS.esc(I18N.t("report.followup_signin"))}</p>
        <a class="btn btn-outline btn-sm" href="login.html?next=my-activity.html">${NS.esc(I18N.t("nav.login"))}</a>
        <a class="btn btn-ghost btn-sm" href="register.html">${NS.esc(I18N.t("report.followup_create"))}</a>`;
    $("reportFlow").classList.add("hidden");
    const box = $("successBox");
    box.classList.remove("hidden");
    box.innerHTML = `
      <div class="card center">
        <div style="font-size:3rem">✅</div>
        <h2>${I18N.t("success.title")}</h2>
        <p class="muted">${I18N.t("success.id")}</p>
        <div style="font-size:1.8rem;font-weight:800;color:var(--blue-800);letter-spacing:1px">${NS.esc(c.complaint_code)}</div>
        <div class="kv" style="max-width:460px;margin:20px auto;text-align:left">
          <div class="k">${I18N.t("tbl.problem")}</div><div class="v">${NS.esc(c.ai_detected_issue ? NS.issueLabel(c.ai_detected_issue) : c.category)}</div>
          <div class="k">${I18N.t("form.category")}</div><div class="v">${I18N.tOr("cat." + c.category, c.category)}</div>
          <div class="k">${I18N.t("form.location")}</div><div class="v">${NS.esc(c.locality || c.address || "")}</div>
          <div class="k">${I18N.t("ai.severity")}</div><div class="v">${NS.sevBadge(c.severity)}</div>
          <div class="k">${I18N.t("tbl.auth")}</div><div class="v">${NS.esc(c.suggested_authority ? NS.authorityLabel(c.suggested_authority) : "—")}</div>
          <div class="k">${I18N.t("tbl.date")}</div><div class="v">${NS.fmtDateTime(c.created_at)}</div>
          <div class="k">${I18N.t("tbl.status")}</div><div class="v">${NS.statusBadge(c.status)}</div>
        </div>
        <div class="hero-actions" style="justify-content:center">
          <a class="btn btn-primary" href="track.html?code=${encodeURIComponent(c.complaint_code)}">${I18N.t("nav.track")}</a>
          <a class="btn btn-outline" href="map.html">${I18N.t("nav.map")}</a>
          <button class="btn btn-ghost" id="reportAnother">${NS.esc(I18N.t("report.another"))}</button>
        </div>
        <div class="alert alert-info" role="status" style="max-width:620px;margin:18px auto 0">
          ${reporterNextStep}
        </div>
        ${receiptNote(res.notification)}
      </div>`;
    $("reportAnother").addEventListener("click", () => location.reload());
    window.scrollTo({ top: 0 });
  }

  /* What the server actually did about a confirmation. It never says "sent":
     a message is only sent once a provider accepts it, and that happens later
     in the background. `providers` is the server's own configuration state. */
  function receiptNote(note) {
    if (!note) return "";
    const p = note.providers || {};
    const requested = note.requested || { email: true, sms: true };
    const lines = [];
    if (note.queued > 0) {
      lines.push(I18N.tf("report.receipt_queued", { count: note.queued }));
    } else {
      lines.push(I18N.t("report.receipt_none"));
    }
    if (p.enabled === false) {
      lines.push(I18N.t("report.receipt_disabled"));
    } else if (
      (requested.email && p.email !== "configured") ||
      (requested.sms && p.sms !== "configured")
    ) {
      lines.push(I18N.t("report.receipt_provider"));
    }
    return `<div class="alert alert-info" role="status" style="max-width:520px;margin:18px auto 0;text-align:left">
      ${lines.map(NS.esc).join("<br />")}
      <a href="account.html">${NS.esc(I18N.t("report.receipt_prefs"))}</a>
    </div>`;
  }

  /* ----------------------------- Draft storage ----------------------------- */
  /* Draft writes are debounced — upload, GPS and readout updates call
     saveDraft several times within a second. The payload keeps only a small
     thumbnail of the photo (never the full-size image), so saving stays cheap
     even for multi-megabyte camera photos. */
  function saveDraft() {
    if (draftTimer) clearTimeout(draftTimer);
    draftTimer = setTimeout(writeDraft, 300);
  }

  function writeDraft() {
    draftTimer = null;
    const draft = {
      name: $("name") ? $("name").value : "",
      mobile: $("mobile") ? $("mobile").value : "",
      email: $("email") ? $("email").value : "",
      smsConsent: $("smsConsent") ? $("smsConsent").checked : false,
      category: $("category") ? $("category").value : "",
      desc: $("desc") ? $("desc").value : "",
      loc: state.loc,
      ai: state.ai,
      imageUrl: state.imageUrl,
      severity: state.severity,
      severityReason: state.severityReason,
      imageThumb: state.imageThumb,
      step: state.step,
      categoryTouched: state.categoryTouched,
    };
    const payload = JSON.stringify(draft);
    try {
      localStorage.setItem(DRAFT_KEY, payload);
    } catch (e) {
      // Quota exceeded (e.g. a legacy heavy draft): drop the old value and
      // retry once with the small payload.
      try {
        localStorage.removeItem(DRAFT_KEY);
        localStorage.setItem(DRAFT_KEY, payload);
      } catch (err) {
        /* private mode / quota — ignore */
      }
    }
  }

  function loadDraft() {
    let raw;
    try { raw = localStorage.getItem(DRAFT_KEY); } catch (e) { return; }
    if (!raw) return;
    let d;
    try { d = JSON.parse(raw); } catch (e) { return; }
    if (!d || (!d.imageThumb && !d.imageDataUrl && !d.name && !d.loc)) return;

    const bar = $("draftBar");
    bar.classList.remove("hidden");
    bar.innerHTML = `
      <div class="alert alert-info" style="display:flex;justify-content:space-between;gap:12px;align-items:center;flex-wrap:wrap">
        <span>${NS.esc(I18N.t("report.draft_found"))}</span>
        <span>
          <button class="btn btn-sm btn-primary" id="draftYes">${NS.esc(I18N.t("report.restore"))}</button>
          <button class="btn btn-sm btn-ghost" id="draftNo">${NS.esc(I18N.t("report.discard"))}</button>
        </span>
      </div>`;
    $("draftYes").onclick = () => {
      if (d.name) $("name").value = d.name;
      if (d.mobile) $("mobile").value = d.mobile;
      if (d.email) $("email").value = d.email;
      if ($("smsConsent")) $("smsConsent").checked = !!d.smsConsent;
      if (d.category) $("category").value = d.category;
      if (d.desc) $("desc").value = d.desc;
      state.loc = d.loc; state.ai = d.ai; state.imageUrl = d.imageUrl;
      state.severity = d.severity; state.severityReason = d.severityReason;
      state.categoryTouched = !!d.categoryTouched;
      if (d.imageThumb) {
        state.imageThumb = d.imageThumb;
        $("previewImg").src = d.imageThumb;
        $("previewWrap").classList.remove("hidden");
      } else if (d.imageDataUrl) {
        // Legacy draft that embedded the full photo: show it, then convert to
        // a small thumbnail so the next save stays light.
        $("previewImg").src = d.imageDataUrl;
        $("previewWrap").classList.remove("hidden");
        makeThumb(d.imageDataUrl).then((t) => {
          if (t) { state.imageThumb = t; saveDraft(); }
        });
      }
      if (state.ai) { renderAi(state.ai); prefillForm(state.ai); }
      if (state.loc && state.loc.latitude != null) {
        applyLocation(state.loc.latitude, state.loc.longitude, state.loc.accuracy, false);
      }
      if (state.loc && state.loc.localityManual && $("localitySelect")) {
        $("localitySelect").value = state.loc.locality || "";
      }
      bar.classList.add("hidden");
      if (d.step) setStep(d.step);
      NS.toast(I18N.t("report.draft_restored"), "success");
    };
    $("draftNo").onclick = () => { clearDraft(); bar.classList.add("hidden"); };
  }

  function clearDraft() {
    if (draftTimer) { clearTimeout(draftTimer); draftTimer = null; }
    try { localStorage.removeItem(DRAFT_KEY); } catch (e) {}
  }

  /* ----------------------------- Wiring ------------------------------------ */
  function init() {
    // image inputs (reset value so re-picking the same file fires again)
    $("captureInput").addEventListener("change", (e) => {
      const f = e.target.files[0];
      e.target.value = "";
      onFile(f);
    });
    $("uploadInput").addEventListener("change", (e) => {
      const f = e.target.files[0];
      e.target.value = "";
      onFile(f);
    });

    // step navigation
    $("toStep2").addEventListener("click", () => {
      if (!state.file) { NS.toast(I18N.t("report.photo_required"), "error"); return; }
      setStep(2);
    });
    $("redetect").addEventListener("click", startGps);
    const localitySel = $("localitySelect");
    if (localitySel) localitySel.addEventListener("change", onLocalityChange);
    $("manualToggle").addEventListener("click", () => {
      $("manualForm").classList.toggle("hidden");
      // Map is always available for manual picking, centred on the pilot area
      // (Sholinganallur) until a real position is set.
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
      applyLocation(lat, lon, null, false);
      $("gpsStatus").innerHTML = `<div class="alert alert-info">${NS.esc(I18N.t("report.manual_set"))}</div>`;
    });
    $("toStep3").addEventListener("click", () => {
      if (!state.loc || state.loc.latitude == null) { NS.toast(I18N.t("gps.denied"), "error"); return; }
      setStep(3);
      if (!state.ai) runAi();
    });
    $("reanalyze").addEventListener("click", () => runAi(true));
    $("hintSelect").addEventListener("change", () => runAi(true));
    $("toStep4").addEventListener("click", () => { setStep(4); prefillForm(state.ai); });
    $("back2").addEventListener("click", () => setStep(1));
    $("back3").addEventListener("click", () => setStep(2));
    $("back4").addEventListener("click", () => setStep(3));
    $("submitBtn").addEventListener("click", submit);

    ["name", "mobile", "email", "category", "desc"].forEach((id) => {
      const el = $(id);
      if (!el) return;
      el.addEventListener("input", () => {
        if (id === "category") state.categoryTouched = true; // don't auto-overwrite
        saveDraft();
      });
    });

    // offline / online indicators
    window.addEventListener("online", () => {
      $("offlineNote").classList.add("hidden");
      NS.toast(I18N.t("report.ready"), "success");
    });
    window.addEventListener("offline", () => {
      $("offlineNote").classList.remove("hidden");
    });
    if (!navigator.onLine) $("offlineNote").classList.remove("hidden");

    document.addEventListener("ns:rerender", () => {
      if (state.ai) renderAi(state.ai);
    });

    // Flush a pending debounced draft write before the page goes away.
    window.addEventListener("pagehide", () => {
      if (draftTimer) { clearTimeout(draftTimer); writeDraft(); }
    });

    loadLocalities();
    loadDraft();
    setStep(1);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
