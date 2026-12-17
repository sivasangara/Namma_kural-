/* Namma Kural — நம்ம AI floating assistant.

   What this widget is: a bilingual helper about THIS website and its records.
   In grounded mode the backend answers with an `answer_code` plus plain values
   (counts, a complaint code, a category list) and never prose; the sentence is
   then composed here from the validated i18n dictionary, so a Tamil user reads
   and hears Tamil and an English user reads English from the same single source
   of truth — and switching language re-translates the whole conversation.

   In model mode the backend may return `answer_text` from the configured
   language model, which is free-form and untrusted: it is escaped, labelled as
   AI-generated, and it never overrides a permission or an action.

   What this widget is not: it does not claim to have contacted a department, it
   does not invent numbers (a missing value is rendered as "Not available"), and
   it does not fake work: the only indicator shown is a real in-flight request,
   and it disappears the moment the request answers or fails.

   What this widget is not: it does not claim to have contacted a department, it
   does not invent numbers (a missing value is rendered as "Not available"), and
   it does not fake work: the only indicator shown is a real in-flight request,
   and it disappears the moment the request answers or fails.

   Voice: one toggle for speech out, one button for speech in. Both are opt-in
   (see js/voice.js); the microphone only ever starts from this button's click. */
(function (global) {
  const CODES = ["how_report", "how_track", "categories", "statuses", "budget", "hazard",
    "pilot_area", "stats", "privacy", "volunteer", "language_help", "greet", "capabilities",
    "fallback", "injection_refused"];

  let history = [];   // {role:"user",text} | {role:"bot",code,params,mode}
  let busy = false;
  let lastSuggestions = ["how_report", "budget", "stats"];
  let open = false;
  let lastMicError = null;

  const el = (id) => document.getElementById(id);

  /* ---------- markup ---------- */
  function inject() {
    if (el("nsAssistantFab")) return;
    const fab = document.createElement("button");
    fab.id = "nsAssistantFab";
    fab.className = "assistant-fab";
    fab.type = "button";
    fab.setAttribute("aria-expanded", "false");
    fab.setAttribute("aria-controls", "nsAssistantPanel");
    fab.setAttribute("data-i18n", "assistant.open");
    fab.textContent = I18N.t("assistant.open");

    const panel = document.createElement("div");
    panel.id = "nsAssistantPanel";
    panel.className = "assistant-panel hidden";
    panel.setAttribute("role", "dialog");
    panel.setAttribute("aria-modal", "false");
    panel.setAttribute("aria-label", I18N.t("assistant.title"));
    panel.innerHTML = `
      <div class="as-head">
        <div>
          <h2 data-i18n="assistant.title">${I18N.t("assistant.title")}</h2>
          <span class="as-sub" data-i18n="assistant.subtitle">${I18N.t("assistant.subtitle")}</span>
        </div>
        <button class="as-close" id="asClose" type="button"
                aria-label="${I18N.t("common.close")}">&times;</button>
      </div>
      <div class="as-body" id="asBody" role="log" aria-live="polite" aria-relevant="additions text"></div>
      <div class="as-foot">
        <div class="as-chips" id="asChips"></div>
        <form class="as-row" id="asForm">
          <input type="text" id="asInput" autocomplete="off" maxlength="600"
                 aria-label="${I18N.t("assistant.placeholder")}"
                 placeholder="${I18N.t("assistant.placeholder")}" />
          <button class="btn btn-primary btn-sm" id="asSend" type="submit"
                  data-i18n="assistant.send">${I18N.t("assistant.send")}</button>
        </form>
        <div class="as-tools">
          <label><input type="checkbox" id="asVoice" /> <span data-i18n="assistant.voice_guidance">${I18N.t("assistant.voice_guidance")}</span></label>
          <button class="btn btn-sm btn-outline as-mic" id="asMic" type="button">
            <span aria-hidden="true">🎤</span> <span data-i18n="assistant.mic" id="asMicLabel">${I18N.t("assistant.mic")}</span>
          </button>
        </div>
        <p class="small muted" data-i18n="voice.privacy">${I18N.t("voice.privacy")}</p>
        <p class="as-status" id="asStatus" role="status" aria-live="polite"></p>
        <p class="as-mode" id="asMode" role="status"></p>
      </div>`;

    document.body.appendChild(fab);
    document.body.appendChild(panel);

    fab.addEventListener("click", () => toggle());
    el("asClose").addEventListener("click", () => setOpen(false));
    el("asForm").addEventListener("submit", (e) => {
      e.preventDefault();
      const q = el("asInput").value.trim();
      if (q) { el("asInput").value = ""; ask(q); }
    });
    el("asVoice").addEventListener("change", (e) => onVoiceToggle(e.target.checked));
    el("asMic").addEventListener("click", onMic);
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && open) setOpen(false);
    });
  }

  /* ---------- rendering ---------- */
  function na() {
    return I18N.t("assistant.not_available");
  }

  function answerText(msg) {
    if (msg.text) return String(msg.text);
    const key = "assistant.a." + msg.code;
    const vars = {};
    Object.keys(msg.params || {}).forEach((k) => {
      const v = msg.params[k];
      vars[k] = v === null || v === undefined ? na() : v;
    });
    return I18N.has(key) ? I18N.tf(key, vars) : I18N.t("assistant.a.fallback");
  }

  /* Params are numbers, lists and codes — never sentences — so they are
     formatted here and the surrounding sentence stays in the dictionary. */
  function value(code, key) {
    const v = code && code.params ? code.params[key] : null;
    if (v === null || v === undefined || v === "") return na();
    return v;
  }

  /* Model-mode answers are prose written by an upstream LLM: untrusted text.
     It is inserted as an escaped string and never as markup, and it always
     carries the visible "AI-generated" label. Grounded answers stay sentences
     from the dictionary, so the two kinds can never be confused. */
  function renderAnswer(msg) {
    const params = msg.params || {};
    const sentence = answerText(msg);

    let extra = "";
    if (msg.code === "categories" && Array.isArray(params.categories) && params.categories.length) {
      extra = "<ul>" + params.categories
        .map((c) => `<li>${NS.esc(I18N.tOr("cat." + c, c))}</li>`)
        .join("") + "</ul>";
    }
    if (msg.code === "how_track" && params.code) {
      extra = `<div class="small"><a href="track.html?code=${encodeURIComponent(params.code)}">${NS.esc(I18N.t("assistant.open_track"))}</a></div>`;
    }
    if (msg.code === "budget") {
      extra = `<div class="small"><a href="budget.html">${NS.esc(I18N.t("assistant.open_budget"))}</a></div>`;
    }
    const label = msg.text
      ? `<div class="as-ai">${NS.esc(I18N.t("assistant.ai_label"))}</div>`
      : "";
    return `<div class="as-msg bot"><span>${NS.esc(sentence)}</span>${label}${extra}
      <div class="as-mode">${NS.esc(I18N.t(msg.mode === "llm" ? "assistant.mode_llm" : "assistant.mode_grounded"))}</div></div>`;
  }

  function renderBody() {
    const body = el("asBody");
    if (!body) return;
    body.innerHTML = history.map((m) =>
      m.role === "user"
        ? `<div class="as-msg user">${NS.esc(m.text)}</div>`
        : renderAnswer(m)
    ).join("") + (busy ? `<div class="as-msg bot">${NS.esc(I18N.t("assistant.pending"))}</div>` : "");
    body.scrollTop = body.scrollHeight;
  }

  function renderChips() {
    const host = el("asChips");
    if (!host) return;
    host.innerHTML = lastSuggestions.map((code) =>
      `<button type="button" data-code="${NS.esc(code)}">${NS.esc(I18N.t("assistant.chip." + code))}</button>`
    ).join("");
    host.querySelectorAll("button").forEach((b) =>
      b.addEventListener("click", () => {
        // The chip asks a canned question in the *current* language, so a Tamil
        // user is never sending English text behind their back.
        const q = I18N.t("assistant.ask." + b.dataset.code);
        ask(q);
      })
    );
  }

  function renderAll() {
    const fab = el("nsAssistantFab");
    if (fab) fab.textContent = I18N.t(open ? "assistant.close_short" : "assistant.open");
    document.querySelectorAll("#nsAssistantPanel [data-i18n]").forEach((n) => {
      n.textContent = I18N.t(n.getAttribute("data-i18n"));
    });
    const input = el("asInput");
    if (input) input.setAttribute("aria-label", I18N.t("assistant.placeholder"));
    if (input) input.placeholder = I18N.t("assistant.placeholder");
    renderBody();
    renderChips();
    const cb = el("asVoice");
    if (cb) cb.checked = Voice.isActive();
  }

  function status(key, vars) {
    const p = el("asStatus");
    if (p) p.textContent = I18N.has(key) ? I18N.tf(key, vars) : I18N.t("assistant.status_idle");
  }

  /* ---------- behaviour ---------- */
  function toggle() {
    setOpen(!open);
  }

  function setOpen(next) {
    open = !!next;
    const panel = el("nsAssistantPanel");
    const fab = el("nsAssistantFab");
    if (!panel || !fab) return;
    panel.classList.toggle("hidden", !open);
    fab.setAttribute("aria-expanded", open ? "true" : "false");
    fab.textContent = I18N.t(open ? "assistant.close_short" : "assistant.open");
    if (open) {
      if (!history.length) greet();
      renderAll();
      const input = el("asInput");
      if (input) input.focus();
      Voice.announce("assistant.opened");
    } else {
      Voice.stopListening();
    }
  }

  function greet() {
    history = [{ role: "bot", code: "capabilities", params: {}, mode: "grounded" }];
    lastSuggestions = ["how_report", "how_track", "budget"];
  }

  /* Only real text turns are carried over: a grounded answer is a dictionary
     sentence about a code, so it is sent back as the rendered sentence the user
     saw. The backend bounds and trims this list again — it never trusts the
     browser's count. */
  function chatTurns() {
    const turns = [];
    history.forEach((m) => {
      if (m.role === "user") turns.push({ role: "user", text: m.text });
      else if (m.text) turns.push({ role: "assistant", text: m.text });
      else if (m.code && I18N.has("assistant.a." + m.code)) {
        turns.push({ role: "assistant", text: I18N.tf("assistant.a." + m.code, m.params || {}) });
      }
    });
    return turns.slice(-6);
  }

  async function ask(question, options = {}) {
    if (busy) return;
    const speakResponse = Boolean(options.fromVoice || Voice.isActive());
    const turns = chatTurns();
    history.push({ role: "user", text: question });
    busy = true;
    renderBody();
    try {
      const res = await API.assistantChat(question, I18N.lang, turns);
      const answer = {
        role: "bot",
        text: res.answer_text || null,
        code: res.answer_code || "fallback",
        params: res.params || {},
        mode: res.mode,
      };
      history.push(answer);
      if (speakResponse) Voice.speakNow(answerText(answer));
      if (Array.isArray(res.suggestions) && res.suggestions.length) {
        lastSuggestions = res.suggestions.filter((s) => CODES.indexOf(s) !== -1).slice(0, 4);
      }
      if (res.mode) el("asMode").textContent = I18N.t(res.mode === "llm" ? "assistant.mode_note_llm" : "assistant.mode_note");
      if (res.llm_fallback) status("assistant.llm_fallback");
    } catch (e) {
      const answer = { role: "bot", code: "error", params: {}, mode: "grounded" };
      history.push(answer);
      if (speakResponse) Voice.speakNow(answerText(answer));
      status("assistant.error");
    } finally {
      busy = false;
      renderBody();
      renderChips();
    }
  }

  /* ---------- voice ---------- */
  function onVoiceToggle(checked) {
    if (checked && !Voice.ttsAvailable()) {
      el("asVoice").checked = false;
      status("voice.no_tts");
      return;
    }
    Voice.setEnabled(checked);
    if (checked) {
      Voice.speakNow("voice.enabled");
      status("voice.enabled");
    } else {
      status("voice.disabled");
    }
  }

  function onMic() {
    if (!Voice.micAvailable()) {
      status("voice.no_mic");
      return;
    }
    if (Voice.isListening()) {
      Voice.stopListening();
      return;
    }
    Voice.startListening({
      result: (text) => {
        el("asInput").value = "";
        const cmd = Voice.match(text);
        if (cmd) {
          history.push({ role: "user", text: text });
          Voice.run(text);
          if (cmd.act !== "read_page" && cmd.act !== "help" && cmd.act !== "stop") {
            // Navigation was announced and is happening; nothing else to do.
            return;
          }
          if (cmd.act === "read_page") {
            Voice.readAloud();
            renderBody();
            return;
          }
          if (cmd.act === "help") {
            history.push({ role: "bot", code: "voice_help", params: {}, mode: "grounded" });
            renderBody();
            renderChips();
            return;
          }
          return;
        }
        // Not a command: treat the words as a question for the assistant.
        ask(text, { fromVoice: true });
      },
      state: (state, extra) => {
        const btn = el("asMic");
        const label = el("asMicLabel");
        btn.classList.toggle("on", state === "listening");
        if (label) label.textContent = I18N.t(state === "listening" ? "assistant.mic_stop" : "assistant.mic");
        if (state === "listening") { lastMicError = null; status("voice.listening"); }
        else if (state === "denied") { lastMicError = "voice.denied"; status("voice.denied"); }
        else if (state === "insecure") { lastMicError = "voice.insecure"; status("voice.insecure"); }
        else if (state === "unsupported") { lastMicError = "voice.no_mic"; status("voice.no_mic"); }
        else if (state === "error") {
          lastMicError = extra === "network"
            ? "voice.network"
            : extra === "no-speech"
              ? "voice.no_speech"
              : extra === "audio-capture"
                ? "voice.audio_capture"
                : "voice.error";
          status(lastMicError, { code: extra || "" });
        }
        /* Recognition always closes with "idle". A reason the user needs —
           permission refused, no microphone — must survive that, or a denied
           mic reads as a plain "Ready." */
        else if (!lastMicError) status("assistant.status_idle");
      },
    });
  }

  /* ---------- wiring ---------- */
  function init() {
    inject();
    const cb = el("asVoice");
    if (cb) {
      cb.checked = Voice.isActive();
      if (!Voice.ttsAvailable()) {
        cb.disabled = true;
        status("voice.no_tts");
      }
    }
    if (!Voice.micAvailable()) {
      const btn = el("asMic");
      btn.disabled = true;
      btn.setAttribute("title", I18N.t("voice.no_mic"));
      status("voice.no_mic");
    }
    document.addEventListener("ns:rerender", renderAll);
    document.addEventListener("ns:langchange", () => {
      // Labels inside the injected widget are not in the static HTML, so they
      // refresh here; the conversation itself re-translates from answer codes.
      renderAll();
    });
  }

  global.Assistant = { open: () => setOpen(true), close: () => setOpen(false), ask, render: renderAll };

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})(window);
