/* Namma Kural — repair verification (feature 1).

   The page never decides what a visitor may do: /api/repair/{code} answers with
   the evidence the caller is allowed to see and with capability flags
   (can_upload_evidence, can_give_feedback, can_handle_review) computed on the
   server. Showing or hiding a control here is only presentation.

   After-repair photographs are not public URLs. Each one is fetched with the
   session token and shown from an object URL, so a saved link cannot be shared
   and a stranger's request gets a 403 from the backend. */
(function () {
  const $ = (id) => document.getElementById(id);
  const NA = "—";
  let view = null;
  let mode = "side";
  let blobUrls = [];

  function clearBlobs() {
    blobUrls.forEach((u) => URL.revokeObjectURL(u));
    blobUrls = [];
  }

  function row(labelKey, value) {
    return `<div class="k" >${NS.esc(I18N.t(labelKey))}</div><div class="v">${value || NS.esc(NA)}</div>`;
  }

  function dt(value) {
    return value ? NS.esc(NS.fmtDateTime(value)) : `<span class="muted">${NS.esc(NA)}</span>`;
  }

  function notice(key, type) {
    $("repNotice").innerHTML =
      `<div class="alert alert-${type}" role="${type === "error" ? "alert" : "status"}">${NS.esc(I18N.t(key))}</div>`;
  }

  function verificationLabel(state) {
    return I18N.t("rep.state." + state);
  }

  function renderSummary() {
    const v = view;
    $("repSummary").innerHTML = [
      row("rep.label.code", `<strong>${NS.esc(v.complaint_code)}</strong>` +
        (v.is_demo ? ` <span class="tag-demo">${NS.esc(I18N.t("common.demo"))}</span>` : "")),
      row("rep.label.status", NS.statusBadge(v.status)),
      row("rep.label.verification", `<span class="badge badge-info">${NS.esc(verificationLabel(v.verification_state))}</span>`),
      row("form.category", NS.esc(v.category)),
      row("rep.label.severity", NS.sevBadge(v.severity)),
      row("report.label.locality", NS.esc(v.locality || "")),
      row("report.label.address", NS.esc(v.address || "")),
      row("rep.label.department", NS.esc(v.department_name || I18N.t("common.not_available"))),
      row("rep.label.officer", NS.esc(v.officer_name || I18N.t("common.not_available"))),
      row("rep.label.reported", dt(v.created_at)),
      row("rep.label.due", dt(v.due_at)),
      row("rep.label.resolved", dt(v.resolved_at)),
      row("rep.label.escalations", String(v.escalation_level)),
      row("rep.label.reopens", String(v.reopened_count)),
      row("rep.label.description", NS.esc(v.description || "")),
    ].join("");
  }

  function sliderHtml(before, after) {
    return `<div class="cmp-slider" data-cmp>
        <img src="${before}" alt="${NS.esc(I18N.t("rep.img_before"))}" class="cmp-base" />
        <div class="cmp-top" style="--pos:50%"><img src="${after}" alt="${NS.esc(I18N.t("rep.img_after"))}" /></div>
        <input type="range" min="0" max="100" value="50" step="1"
               class="cmp-range" aria-label="${NS.esc(I18N.t("rep.slider_label"))}"
               data-slider />
        <span class="cmp-handle" aria-hidden="true"></span>
        <span class="cmp-tag cmp-tag-l">${NS.esc(I18N.t("rep.tag_before"))}</span>
        <span class="cmp-tag cmp-tag-r">${NS.esc(I18N.t("rep.tag_after"))}</span>
      </div>`;
  }

  function sideHtml(before, after, e) {
    return `<div class="cmp-side">
        <figure class="cmp-fig"><img src="${before}" alt="${NS.esc(I18N.t("rep.img_before"))}" />
          <figcaption>${NS.esc(I18N.t("rep.tag_before"))}${e.original_url ? "" : ` · ${NS.esc(I18N.t("rep.no_original"))}`}</figcaption></figure>
        <figure class="cmp-fig"><img src="${after}" alt="${NS.esc(I18N.t("rep.img_after"))}" />
          <figcaption>${NS.esc(I18N.t("rep.tag_after"))} · ${NS.esc(NS.fmtDateTime(e.completed_at))}</figcaption></figure>
      </div>`;
  }

  function missingHtml() {
    const v = view;
    const parts = [];
    if (!v.has_original_photo) {
      parts.push(`<div class="state-box"><div class="state-title">${NS.esc(I18N.t("rep.no_original_title"))}</div>
        <p>${NS.esc(I18N.t("rep.no_original_text"))}</p></div>`);
    }
    if (!v.evidence.length) {
      parts.push(`<div class="state-box"><div class="state-title">${NS.esc(I18N.t("rep.no_evidence_title"))}</div>
        <p>${NS.esc(I18N.t("rep.no_evidence_text"))}</p></div>`);
    }
    return parts.join("");
  }

  function ocrOutcome(labelKey, result) {
    const statusFallback = result.status === "unavailable"
      ? I18N.t("rep.ocr.unavailable")
      : I18N.t("rep.ocr.error_generic");
    const message = result.code
      ? I18N.tOr("rep.ocr.code." + result.code, statusFallback)
      : I18N.tOr("rep.ocr.status." + result.status, statusFallback);
    const text = result.status === "ready" && result.text
      ? `<pre style="white-space:pre-wrap;overflow-wrap:anywhere;max-height:16rem;overflow:auto">${NS.esc(result.text)}</pre>`
      : "";
    return `<section class="state-box">
        <h3>${NS.esc(I18N.t(labelKey))}</h3>
        <p class="small">${NS.esc(message)}</p>
        ${text}
      </section>`;
  }

  async function extractEvidenceText(evidence) {
    const button = $("repOcrRun");
    const status = $("repOcrStatus");
    const results = $("repOcrResults");
    button.disabled = true;
    button.setAttribute("aria-busy", "true");
    status.textContent = I18N.t("rep.ocr.running");
    results.innerHTML = "";
    try {
      const response = await API.repairEvidenceOcr(view.complaint_code, evidence.id);
      results.innerHTML = `
        <p class="small muted">${NS.esc(I18N.tf("rep.ocr.engine", { engine: response.engine, languages: response.languages }))}</p>
        <div class="grid grid-2">
          ${ocrOutcome("rep.ocr.before", response.before)}
          ${ocrOutcome("rep.ocr.after", response.after)}
        </div>`;
      status.textContent = I18N.t("rep.ocr.complete");
    } catch (error) {
      status.textContent = I18N.t("rep.ocr.error_generic");
    } finally {
      button.disabled = false;
      button.removeAttribute("aria-busy");
    }
  }

  function renderOcrPanel(evidence) {
    const panel = $("repOcr");
    panel.innerHTML = `
      <h2>${NS.esc(I18N.t("rep.ocr.title"))}</h2>
      <p class="small muted">${NS.esc(I18N.t("rep.ocr.note"))}</p>
      <button class="btn btn-outline" id="repOcrRun" type="button">${NS.esc(I18N.t("rep.ocr.action"))}</button>
      <p class="small" id="repOcrStatus" role="status"></p>
      <div id="repOcrResults"></div>`;
    panel.classList.remove("hidden");
    $("repOcrRun").addEventListener("click", () => extractEvidenceText(evidence));
  }

  async function renderCompare() {
    const v = view;
    clearBlobs();
    const active = v.evidence.filter((e) => !e.superseded_by_id)[0] || v.evidence[0];
    if (!active) {
      $("repCompare").innerHTML = missingHtml();
      $("repSuggestion").textContent = "";
      $("repOcr").classList.add("hidden");
      $("repOcr").innerHTML = "";
      return;
    }
    let afterUrl = "";
    try {
      afterUrl = await API.loadEvidenceImage(v.complaint_code, active.id);
      blobUrls.push(afterUrl);
    } catch (e) {
      $("repCompare").innerHTML = `<div class="alert alert-error" role="alert">${NS.esc(e.message)}</div>`;
      $("repOcr").classList.add("hidden");
      return;
    }
    /* The before photo is the one retained on the evidence row at resolve time,
       so a later edit of the complaint cannot change what is compared. */
    let beforeUrl = active.before_url || active.original_url || "";
    if (beforeUrl.startsWith("/api/")) {
      try {
        beforeUrl = await API.loadPrivateImage(beforeUrl);
        blobUrls.push(beforeUrl);
      } catch (e) {
        $("repCompare").innerHTML =
          `<div class="alert alert-error" role="alert">${NS.esc(e.message)}</div>`;
        $("repOcr").classList.add("hidden");
        return;
      }
    }
    const before = beforeUrl || "assets/namma-kural-logo.png";
    $("repCompare").innerHTML =
      mode === "slide" && beforeUrl ? sliderHtml(before, afterUrl) : sideHtml(before, afterUrl, active);
    wireSlider();
    const s = active.suggestion
      ? `${I18N.t("rep.suggestion." + active.suggestion)} ${active.suggestion_note || ""}`
      : I18N.t("rep.suggestion.none");
    $("repSuggestion").textContent = s;
    $("repSuggestion").className = "small " + (active.suggestion ? "warn-text" : "muted");
    renderOcrPanel(active);
  }

  function wireSlider() {
    const box = $("repCompare").querySelector("[data-cmp]");
    if (!box) return;
    const range = box.querySelector("[data-slider]");
    const top = box.querySelector(".cmp-top");
    const handle = box.querySelector(".cmp-handle");
    const move = () => {
      top.style.setProperty("--pos", range.value + "%");
      handle.style.left = range.value + "%";
    };
    range.addEventListener("input", move);
    move();
  }

  function renderEvidence() {
    const list = view.evidence;
    if (!list.length) {
      $("repEvidence").innerHTML = `<p class="small muted">${NS.esc(I18N.t("rep.no_evidence_text"))}</p>`;
      return;
    }
    $("repEvidence").innerHTML = list.map((e) => `<div class="list-item${e.superseded_by_id ? " is-superseded" : ""}">
        <div class="row1"><strong>${NS.esc(NS.fmtDateTime(e.completed_at))}</strong>
          ${e.superseded_by_id ? `<span class="tag-demo">${NS.esc(I18N.t("rep.superseded"))}</span>` : ""}
          ${e.is_demo ? `<span class="tag-demo">${NS.esc(I18N.t("common.demo"))}</span>` : ""}</div>
        <p style="margin:6px 0">${NS.esc(e.description)}</p>
        ${e.completion_note ? `<p class="small muted">${NS.esc(e.completion_note)}</p>` : ""}
        <p class="small muted">${NS.esc(I18N.tf("rep.recorded_by", { who: e.recorded_by_label || NA, role: e.recorded_by_role || NA }))}</p>
        ${e.suggestion ? `<p class="small warn-text">${NS.esc(I18N.t("rep.suggestion." + e.suggestion))}</p>` : ""}
      </div>`).join("");
  }

  function renderFeedback() {
    const list = view.feedback;
    $("repFeedback").innerHTML = list.length
      ? list.map((f) => `<div class="list-item">
          <div class="row1"><strong>${NS.esc(f.verdict === "complete" ? I18N.t("rep.fb_complete") : I18N.t("rep.fb_remains"))}</strong>
            <span class="small muted">${NS.esc(NS.fmtDateTime(f.created_at))}</span></div>
          ${f.note ? `<p style="margin:6px 0">${NS.esc(f.note)}</p>` : ""}
          <p class="small muted">${NS.esc(f.reviewer_label || "")}</p></div>`).join("")
      : `<p class="small muted">${NS.esc(I18N.t("rep.fb_none"))}</p>`;
  }

  function renderNotifications() {
    const list = view.notifications;
    $("repNotifications").innerHTML = list.length
      ? list.map((n) => `<div class="list-item list-compact">
          <div class="row1"><strong>${NS.esc(I18N.t("rep.event." + n.event))}</strong>
            <span class="badge badge-${n.status === "sent" ? "green" : n.status === "queued" ? "orange" : "grey"}">${NS.esc(I18N.t("rep.delivery." + n.status))}</span></div>
          <p class="small muted">${NS.esc(n.channel)} · ${NS.esc(n.recipient_hint || "")} · ${NS.esc(NS.fmtDateTime(n.created_at))}</p>
          ${n.error_code ? `<p class="small warn-text">${NS.esc(I18N.t("rep.delivery_err." + n.error_code))}</p>` : ""}
        </div>`).join("")
      : `<p class="small muted">${NS.esc(I18N.t("rep.notify_none"))}</p>`;
  }

  function renderReviews() {
    const open = view.review_requests.filter((r) => r.status === "open");
    const card = $("repReviewCard");
    card.classList.toggle("hidden", !(view.can_handle_review && view.review_requests.length));
    /* The reason box only appears while a decision is actually pending. */
    $("repReviewNoteField").classList.toggle("hidden", !(view.can_handle_review && open.length));
    if (!view.review_requests.length) return;
    $("repReview").innerHTML = view.review_requests.map((r) => `<div class="list-item">
        <div class="row1"><strong>${NS.esc(I18N.t("rep.review." + r.status))}</strong>
          <span class="small muted">${NS.esc(NS.fmtDateTime(r.created_at))}</span></div>
        ${r.reason ? `<p style="margin:6px 0">${NS.esc(r.reason)}</p>` : ""}
        ${r.handle_note ? `<p class="small muted">${NS.esc(I18N.t("rep.review.outcome"))}: ${NS.esc(r.handle_note)}</p>` : ""}
        ${r.status === "open" && view.status === "Resolved" && view.can_handle_review ? `<div class="btn-group" style="margin-top:8px">
            <button class="btn btn-outline btn-sm" type="button" data-reopen="${r.id}">${NS.esc(I18N.t("rep.review.reopen"))}</button>
            <button class="btn btn-ghost btn-sm" type="button" data-decline="${r.id}">${NS.esc(I18N.t("rep.review.decline"))}</button>
          </div>` : ""}
      </div>`).join("");
    $("repReview").querySelectorAll("[data-reopen]").forEach((b) =>
      b.addEventListener("click", () => handleReview(Number(b.dataset.reopen), "accept")));
    $("repReview").querySelectorAll("[data-decline]").forEach((b) =>
      b.addEventListener("click", () => handleReview(Number(b.dataset.decline), "reject")));
    $("repReview").querySelectorAll("button[data-reopen],button[data-decline]").forEach((b) =>
      b.setAttribute("aria-label", I18N.t(b.dataset.reopen ? "rep.review.reopen" : "rep.review.decline")));
  }

  function renderControls() {
    $("repUploadCard").classList.toggle("hidden", !view.can_upload_evidence);
    $("evBeforeField").classList.toggle("hidden", view.has_original_photo);
    $("evBeforeFile").required = !view.has_original_photo;
    /* The citizen is asked once per recorded repair: an answer already given for
       the current evidence is shown in the history instead of a second prompt. */
    const active = view.evidence.filter((e) => !e.superseded_by_id)[0];
    const answered = active
      ? view.feedback.some((f) => f.evidence_id === active.id)
      : false;
    $("repFeedbackCard").classList.toggle(
      "hidden", !(view.can_give_feedback && active && !answered)
    );
  }

  /* Every render reads only from `view`, so each server reply redraws the whole
     page — the one exception being the compare view, which fetches the private
     after-photo and therefore has to be awaited separately. */
  function renderView() {
    renderSummary();
    renderEvidence();
    renderFeedback();
    renderNotifications();
    renderReviews();
    renderControls();
    return renderCompare();
  }

  async function load(code) {
    const box = $("repBody");
    try {
      view = await API.repairView(code);
    } catch (e) {
      box.classList.add("hidden");
      $("repNotice").innerHTML =
        `<div class="alert alert-error" role="alert">${NS.esc(e.message)}</div>`;
      return;
    }
    $("repNotice").innerHTML = "";
    box.classList.remove("hidden");
    await renderView();
    document.title = `${I18N.t("rep.title")} — ${view.complaint_code}`;
  }

  async function submitEvidence() {
    const input = $("evFile");
    const file = input.files && input.files[0];
    if (!file) { notice("rep.need_file", "warn"); return; }
    const beforeInput = $("evBeforeFile");
    const beforeFile = beforeInput.files && beforeInput.files[0];
    if (!view.has_original_photo && !beforeFile) {
      notice("rep.need_before", "warn");
      return;
    }
    const desc = $("evDesc").value.trim();
    if (desc.length < 5) { notice("rep.need_desc", "warn"); return; }
    const ok = await NS.confirm({
      title: I18N.t("rep.upload_title"),
      message: I18N.t("rep.confirm_upload"),
    });
    if (!ok) return;
    const btn = $("evSubmit");
    btn.disabled = true;
    btn.textContent = I18N.t("common.saving");
    try {
      const fd = new FormData();
      fd.append("file", file, file.name);
      if (beforeFile) fd.append("before_file", beforeFile, beforeFile.name);
      fd.append("description", desc);
      fd.append("completion_note", $("evNote").value.trim());
      const when = $("evWhen").value;
      if (when) fd.append("completed_at", new Date(when).toISOString());
      view = await API.repairEvidence(view.complaint_code, fd);
      input.value = "";
      beforeInput.value = "";
      $("evDesc").value = "";
      $("evNote").value = "";
      $("evWhen").value = "";
      notice("rep.uploaded", "success");
      await renderView();
    } catch (e) {
      notice("rep.upload_failed", "error");
      $("repNotice").innerHTML =
        `<div class="alert alert-error" role="alert">${NS.esc(e.message)}</div>`;
    } finally {
      btn.disabled = false;
      btn.innerHTML = `✅ <span data-i18n="rep.submit">${NS.esc(I18N.t("rep.submit"))}</span>`;
    }
  }

  async function giveFeedback(verdict) {
    const note = $("fbNote").value.trim();
    if (verdict === "remains" && note.length < 3) { notice("rep.need_note", "warn"); return; }
    const ok = await NS.confirm({
      title: I18N.t("rep.fb_title"),
      message: I18N.t(verdict === "complete" ? "rep.confirm_complete" : "rep.confirm_remains"),
    });
    if (!ok) return;
    try {
      view = await API.repairFeedback(view.complaint_code, { verdict, note: note || null });
      $("fbNote").value = "";
      notice("rep.feedback_saved", "success");
      renderView();
    } catch (e) {
      $("repNotice").innerHTML =
        `<div class="alert alert-error" role="alert">${NS.esc(e.message)}</div>`;
    }
  }

  async function handleReview(id, action) {
    const box = $("repReviewNote");
    const note = box.value.trim();
    if (note.length < 3) { notice("rep.need_review_note", "warn"); box.focus(); return; }
    const ok = await NS.confirm({
      title: I18N.t("rep.review_title"),
      message: I18N.t(action === "accept" ? "rep.confirm_reopen" : "rep.confirm_decline"),
    });
    if (!ok) return;
    try {
      view = action === "accept"
        ? await API.repairReviewAccept(id, { note })
        : await API.repairReviewReject(id, { note });
      box.value = "";
      notice(action === "accept" ? "rep.reopened" : "rep.review_kept", "success");
      await renderView();
    } catch (e) {
      $("repNotice").innerHTML =
        `<div class="alert alert-error" role="alert">${NS.esc(e.message)}</div>`;
    }
  }

  function fillMine() {
    const sel = $("repMine");
    sel.innerHTML = `<option value="">${NS.esc(I18N.t("rep.mine_placeholder"))}</option>`;
    API.myComplaints().then((list) => {
      list.slice(0, 50).forEach((c) => {
        const o = document.createElement("option");
        o.value = c.complaint_code;
        o.textContent = `${c.complaint_code} · ${c.status}`;
        sel.appendChild(o);
      });
    }).catch(() => { /* the lookup box still works without this list */ });
  }

  function openFromForm() {
    const code = $("repCode").value.trim() || $("repMine").value;
    if (!code) { notice("rep.need_code", "warn"); return; }
    const url = new URL(location.href);
    url.searchParams.set("code", code);
    history.replaceState(null, "", url);
    load(code);
  }

  function init() {
    fillMine();
    $("repOpen").addEventListener("click", openFromForm);
    $("repCode").addEventListener("keydown", (e) => { if (e.key === "Enter") openFromForm(); });
    $("repMine").addEventListener("change", (e) => {
      if (e.target.value) { $("repCode").value = e.target.value; openFromForm(); }
    });
    $("evSubmit").addEventListener("click", submitEvidence);
    $("fbComplete").addEventListener("click", () => giveFeedback("complete"));
    $("fbRemains").addEventListener("click", () => giveFeedback("remains"));
    $("viewSide").addEventListener("click", () => setMode("side"));
    $("viewSlide").addEventListener("click", () => setMode("slide"));
    document.addEventListener("ns:rerender", () => { if (view) renderView(); });
    const code = new URLSearchParams(location.search).get("code");
    if (code) { $("repCode").value = code; load(code); }
  }

  function setMode(next) {
    mode = next;
    ["viewSide", "viewSlide"].forEach((id, i) => {
      const on = (i === 0 ? "side" : "slide") === mode;
      $(id).classList.toggle("active", on);
      $(id).setAttribute("aria-pressed", on ? "true" : "false");
    });
    if (view) renderCompare();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
