/* Namma Kural — voice layer (நம்ம AI).

   Two separate capabilities, both strictly opt-in:

   1. Speech OUT (SpeechSynthesis). Speaks answers to voice questions and, when
      enabled, announces page actions in the language the citizen is reading.
      Automatic guidance is OFF by default; the browser requires a user gesture
      before audio may play.

   2. Speech IN (SpeechRecognition). Listens ONLY while the user presses the mic
      button. Starting it takes an explicit click, it stops after one phrase, and
      the browser shows its own permission prompt. No background listening, no
      continuous recording: browser speech recognition may process microphone
      audio through its speech service, and the recognized transcript is sent to
      the site's assistant when the user asks a question.

   Announcements reuse text the page already renders (the page heading, the label
   of the control pressed, the message that just appeared), so a Tamil user hears
   Tamil without a second dictionary to keep in sync.

   Commands navigate or change settings. They can never invent a privilege: the
   server still checks the role for anything protected, and an unrecognised
   phrase gets an honest "I didn't catch a command" reply instead of a guess. */
(function (global) {
  const PREF_KEY = "ns_voice";

  const synth = window.speechSynthesis || null;
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition || null;

  function stored(key, def) {
    try {
      const raw = localStorage.getItem(key);
      return raw === null ? def : raw;
    } catch (e) {
      return def;
    }
  }

  function store(key, value) {
    try {
      localStorage.setItem(key, value);
    } catch (e) {
      /* private mode: the setting holds for this page only */
    }
  }

  let enabled = stored(PREF_KEY, "0") === "1";

  /* The browser's voice list loads asynchronously on most engines, so refresh it
     both early and when it changes. Speech uses the page's language hint even
     when the browser has not enumerated a matching installed voice yet. */
  let voices = [];
  if (synth) {
    const load = () => {
      try { voices = synth.getVoices() || []; } catch (e) { voices = []; }
    };
    load();
    if (typeof synth.addEventListener === "function") synth.addEventListener("voiceschanged", load);
  }

  function ttsAvailable() {
    return !!synth;
  }

  function micAvailable() {
    return !!Recognition;
  }

  function pickVoice(lang) {
    if (synth && !voices.length) {
      try { voices = synth.getVoices() || []; } catch (e) { voices = []; }
    }
    if (!voices.length) return null;
    const base = lang.split("-")[0];
    return (
      voices.find((v) => v.lang && v.lang.toLowerCase() === lang.toLowerCase()) ||
      voices.find((v) => v.lang && v.lang.toLowerCase().startsWith(base)) ||
      null
    );
  }

  /* This reports installed voices only. Speech can still be attempted with the
     utterance language hint when a browser has not populated its voice list. */
  function hasVoiceFor(lang) {
    return !!pickVoice(lang);
  }

  function utterance(text) {
    const lang = I18N.lang === "ta" ? "ta-IN" : "en-IN";
    const u = new SpeechSynthesisUtterance(String(text));
    u.lang = lang;
    const v = pickVoice(lang);
    if (v) u.voice = v;
    u.rate = lang === "ta-IN" ? 0.95 : 1;
    u.pitch = 1;
    u.volume = 1;
    return u;
  }

  let warnedForMissingVoice = null;
  let speechSequence = 0;
  function speak(text, onFinished) {
    if (!synth || !text) return false;
    const lang = I18N.lang === "ta" ? "ta-IN" : "en-IN";
    if (hasVoiceFor(lang)) {
      warnedForMissingVoice = null;
    } else if (warnedForMissingVoice !== lang) {
      warnedForMissingVoice = lang;
      if (global.NS) NS.toast(I18N.t("voice.no_voice"), "info", 7000);
    }
    const sequence = ++speechSequence;
    let finished = false;
    const finish = () => {
      if (finished || sequence !== speechSequence) return;
      finished = true;
      if (typeof onFinished === "function") onFinished();
    };
    try {
      // One announcement at a time: a new action interrupts the previous
      // sentence rather than queueing text the user has already moved past.
      synth.cancel();
      const u = utterance(text);
      u.onend = finish;
      u.onerror = (event) => {
        const code = event && event.error ? event.error : "error";
        if (code !== "interrupted" && code !== "canceled" && global.NS) {
          NS.toast(I18N.tf("voice.speech_error", { code }), "error", 6000);
        }
        finish();
      };
      synth.speak(u);
      return true;
    } catch (e) {
      return false;
    }
  }

  /* Keys are announced in the interface language, so switching to Tamil
     switches what is spoken as well. */
  function announce(keyOrText, vars, fallback) {
    if (!enabled) return false;
    let text = "";
    if (keyOrText && I18N.has(keyOrText)) {
      text = vars ? I18N.tf(keyOrText, vars) : I18N.t(keyOrText);
    } else if (fallback) {
      text = fallback;
    } else {
      text = keyOrText || "";
    }
    text = String(text).replace(/\s+/g, " ").trim();
    if (!text) return false;
    return speak(text.slice(0, 240));
  }

  /* Speak regardless of the guidance setting — used only when the user has just
     asked for something by voice (a click or a spoken command). */
  function speakNow(keyOrText, vars, fallback, onFinished) {
    if (keyOrText && I18N.has(keyOrText)) {
      return speak(vars ? I18N.tf(keyOrText, vars) : I18N.t(keyOrText), onFinished);
    } else {
      return speak(fallback || keyOrText || "", onFinished);
    }
  }

  function setEnabled(next) {
    enabled = !!next;
    store(PREF_KEY, enabled ? "1" : "0");
    if (!enabled && synth) {
      speechSequence += 1;
      try { synth.cancel(); } catch (e) {}
    }
    stopListening();
    return enabled;
  }

  function isActive() {
    return enabled;
  }

  /* ---------------- speech in ---------------- */
  let recognition = null;
  let listening = false;
  let onResult = null;
  let onState = null;

  function emitState(state, extra) {
    if (typeof onState === "function") onState(state, extra);
  }

  function stopListening() {
    if (!recognition) return;
    try { recognition.stop(); } catch (e) {}
    recognition = null;
    listening = false;
    emitState("stopped");
  }

  /* Called from a click handler only. One phrase, then it stops by itself. */
  function startListening(handlers) {
    if (!micAvailable()) {
      emitState("unsupported");
      return false;
    }
    if (global.isSecureContext === false) {
      emitState("insecure");
      return false;
    }
    if (listening) { stopListening(); return true; }
    if (handlers) {
      onResult = handlers.result || onResult;
      onState = handlers.state || onState;
    }

    let rec;
    try {
      rec = new Recognition();
      rec.lang = I18N.lang === "ta" ? "ta-IN" : "en-IN";
      rec.interimResults = false;
      rec.maxAlternatives = 1;
      rec.continuous = false;

      rec.onstart = () => { listening = true; emitState("listening"); };
      rec.onresult = (ev) => {
        const said = ev.results && ev.results[0] && ev.results[0].transcript;
        if (said && typeof onResult === "function") onResult(String(said).trim());
      };
      rec.onerror = (ev) => {
        const code = (ev && ev.error) || "error";
        listening = false;
        recognition = null;
        emitState(code === "not-allowed" || code === "service-not-allowed" ? "denied" : "error", code);
      };
      rec.onend = () => {
        listening = false;
        recognition = null;
        emitState("idle");
      };
      recognition = rec;
      rec.start();
      return true;
    } catch (e) {
      recognition = null;
      listening = false;
      emitState("error", "start_failed");
      return false;
    }
  }

  /* ---------------- commands ---------------- */
  /* `said` holds the phrases that mean this command, in both scripts. Matching
     is a substring (multi-word) or word-boundary (single word) test against the
     transcript — which is all recognition actually gives us. `navKey` reuses the
     navigation label the site already translates, so announcing where we are
     going needs no extra dictionary entry. */
  const COMMANDS = [
    { act: "home", href: "index.html", navKey: "nav.home",
      said: ["home page", "main page", "first page", "go home", "முதல் பக்கம்", "வீட்டு பக்கம்"] },
    { act: "report", href: "report.html", navKey: "nav.report",
      said: ["report a problem", "report a complaint", "file a complaint", "new complaint",
             "report", "புகார் அளிக்க", "புகார் சொல்ல", "புதிய புகார்", "புகார் பதிவு"] },
    { act: "track", href: "track.html", navKey: "nav.track",
      said: ["track complaint", "track my complaint", "check status", "status of my complaint", "track",
             "கண்காணிக்க", "நிலை பார்க்க", "எங்கே என் புகார்"] },
    /* Phrases are matched longest-first, so "urgent report" wins over the plain
       "report" command instead of sending the speaker to the complaint form. */
    { act: "respond", href: "respond.html", navKey: "nav.respond",
      said: ["urgent report", "emergency report", "there is a fight", "a fight going on",
             "crowd report", "illegal barricade", "அவசர புகார்", "சண்டை", "கூட்டம்", "தடை"] },
    { act: "volunteer", href: "volunteer.html", navKey: "nav.volunteer",
      said: ["volunteer console", "volunteer work", "i am on duty", "duty status", "become a volunteer",
             "தன்னார்வலர் பணி", "நான் டியூட்டி", "டியூட்டி நிலை", "தன்னார்வலராக"] },
    { act: "map", href: "map.html", navKey: "nav.map",
      said: ["problem map", "open map", "show map", "map", "புகார் வரைபடம்", "வரைபடம்"] },
    { act: "budget", href: "budget.html", navKey: "nav.budget",
      said: ["project budget", "open budget", "the budget", "budget", "where is the money", "public money",
             "பட்ஜெட்", "பணம் எங்கே", "பொதுப் பணம்"] },
    { act: "my_activity", href: "my-activity.html", navKey: "nav.my_activity",
      said: ["my complaints", "my activity", "my dashboard", "என் புகார்கள்", "என் சுருக்கம்", "என் பலகை"] },
    { act: "staff_dashboard", href: "dashboard.html", navKey: "nav.dashboard",
      said: ["authority dashboard", "staff dashboard", "அதிகாரிகள் பலகை"] },
    { act: "analytics", href: "analytics.html", navKey: "nav.analytics",
      said: ["analytics", "statistics", "புள்ளிவிவரம்"] },
    { act: "account", href: "account.html", navKey: "nav.account",
      said: ["my account", "account settings", "என் கணக்கு"] },
    { act: "sources", href: "data-sources.html", navKey: "nav.sources",
      said: ["data sources", "தரவு ஆதாரங்கள்"] },
    { act: "login", href: "login.html", navKey: "nav.login",
      said: ["sign in", "log in", "login", "உள்நுழை"] },
    { act: "register", href: "register.html", navKey: "nav.register",
      said: ["create account", "sign up", "register", "கணக்கு தொடங்க"] },
    { act: "lang_ta",
      said: ["change to tamil", "speak tamil", "switch to tamil", "தமிழ் மாற்று", "தமிழில்",
             "தமிழாக மாற்று", "தமிழுக்கு மாற்று"] },
    { act: "lang_en",
      said: ["change to english", "switch to english", "in english", "ஆங்கிலம் மாற்று",
             "ஆங்கிலமாக மாற்று", "ஆங்கிலத்திற்கு மாற்று"] },
    { act: "read_page",
      said: ["read this page", "read the page", "read it aloud", "say the page", "பக்கத்தை படி",
             "பக்கத்தைப் படி", "இந்த பக்கத்தை படி"] },
    { act: "stop",
      said: ["stop talking", "be quiet", "please stop", "stop", "நிறுத்து", "மெளனம்", "நிறுத்துங்கள்"] },
    { act: "help",
      said: ["voice help", "what can i say", "command list", "என்ன சொல்லலாம்"] },
  ];

  function match(text) {
    const t = " " + String(text || "").toLowerCase().trim() + " ";
    let best = null, bestLen = 0;
    COMMANDS.forEach((c) => {
      c.said.forEach((raw) => {
        const p = raw.toLowerCase();
        /* `\b` only knows ASCII letters, so a Tamil word has no word boundary
           for it and a single-word Tamil command would never match. Tamil is
           agglutinative anyway, so substring matching is the right test there;
           the boundary test stays for short English words ("map" inside "maple"). */
        const asciiOnly = /^[\x00-\x7f]+$/.test(p);
        const hit = (p.indexOf(" ") !== -1 || !asciiOnly)
          ? t.indexOf(p) !== -1
          : new RegExp("\\b" + p + "\\b").test(t);
        if (hit && p.length > bestLen) { best = c; bestLen = p.length; }
      });
    });
    return best;
  }

  function pageText() {
    const main = document.querySelector("main") || document.body;
    return String(main.innerText || main.textContent || "").replace(/\s+/g, " ").trim().slice(0, 1500);
  }

  function run(text) {
    const cmd = match(text);
    if (!cmd) return { ok: false, act: null };

    if (cmd.act === "stop") {
      if (synth) { try { synth.cancel(); } catch (e) {} }
      stopListening();
      speakNow("voice.stopped");
      return { ok: true, act: cmd.act };
    }
    if (cmd.act === "read_page") {
      if (!synth) { speakNow("voice.no_tts"); return { ok: true, act: cmd.act, silent: true }; }
      return { ok: true, act: cmd.act };
    }
    if (cmd.act === "help") {
      speakNow("voice.help");
      return { ok: true, act: cmd.act };
    }
    if (cmd.act === "lang_ta" || cmd.act === "lang_en") {
      const lang = cmd.act === "lang_ta" ? "ta" : "en";
      const changeLanguage = () => I18N.setLang(lang);
      if (!speakNow(lang === "ta" ? "voice.lang_tamil" : "voice.lang_english", null, null, changeLanguage)) {
        changeLanguage();
      }
      return { ok: true, act: cmd.act };
    }
    // Leaving the page: say where we are going, then go.
    if (cmd.href) {
      const navigate = () => { location.href = cmd.href; };
      if (!speakNow("voice.opening", { page: I18N.t(cmd.navKey) }, null, navigate)) navigate();
    }
    return { ok: true, act: cmd.act };
  }

  /* Reading aloud when asked, even if guidance is off — the request itself is
     the interaction that authorises the audio. */
  function readAloud() {
    if (!synth) return false;
    return speak(pageText());
  }

  /* ---------------- automatic announcements ---------------- */
  function describeClick(ev) {
    if (!enabled) return;
    const target = ev.target;
    if (!target || !target.closest) return;
    const control = target.closest("a,button");
    if (control && (control.closest(".assistant-panel") || control.classList.contains("assistant-fab"))) {
      return;
    }

    function visibleLabel(el) {
      const text = String(el.innerText || el.textContent || "").replace(/\s+/g, " ").trim();
      /* Icon-only controls have no words to read; use their translated name. */
      const words = /[A-Za-z\u0B80-\u0BFF]/.test(text)
        ? text
        : String(el.getAttribute("aria-label") || el.getAttribute("title") || "").trim();
      return words.slice(0, 300);
    }

    if (control && control.tagName === "A") {
      const label = visibleLabel(control);
      if (!label) return;
      const href = control.getAttribute("href");
      if (href && control.id !== "logoutLink" && control.target !== "_blank") {
        const destination = new URL(href, location.href);
        const isPageNavigation =
          destination.origin === location.origin &&
          (destination.pathname !== location.pathname ||
            destination.search !== location.search ||
            destination.hash !== location.hash);
        if (isPageNavigation) {
          ev.preventDefault();
          const navigate = () => { location.href = destination.href; };
          if (!speak(I18N.tf("voice.opening", { page: label }), navigate)) navigate();
          return;
        }
      }
      announce(null, null, label);
      return;
    }

    if (control) {
      const label = visibleLabel(control);
      if (label) announce(null, null, label);
      return;
    }

    /* A tap/click on page content reads the nearest useful piece, rather than
       the entire card or page. Delegation also covers content rendered later. */
    const content = target.closest(
      "h1,h2,h3,h4,h5,p,label,li,td,th,summary,legend,figcaption,blockquote,.card,.field,section"
    );
    if (!content || content.closest(".assistant-panel")) return;
    const text = visibleLabel(content);
    if (text) announce(null, null, text);
  }

  function announcePage() {
    if (!enabled) return;
    const h1 = document.querySelector("main h1");
    const pageTitleKey = document.body && document.body.dataset.pageTitle;
    const text = h1
      ? String(h1.textContent || "").replace(/\s+/g, " ").trim()
      : (pageTitleKey && I18N.has(pageTitleKey) ? I18N.t(pageTitleKey) : document.title);
    if (text) announce(null, null, text);
  }

  function attachGlobalHooks() {
    document.addEventListener("click", describeClick, false);
    document.addEventListener("change", (ev) => {
      if (!enabled) return;
      const el = ev.target;
      if (!el || typeof el.matches !== "function" || el.closest(".assistant-panel")) return;
      if (el.matches("select")) {
        const label = el.labels && el.labels[0] ? el.labels[0].innerText : "";
        const option = el.selectedOptions && el.selectedOptions[0];
        const value = option ? option.textContent : "";
        const text = [label, value].filter(Boolean).join(": ").replace(/\s+/g, " ").trim();
        if (text) announce(null, null, text);
      } else if (el.matches('input[type="checkbox"],input[type="radio"]')) {
        const label = el.labels && el.labels[0] ? el.labels[0].innerText : "";
        if (label) announce(null, null, `${label.trim()}: ${el.checked ? I18N.t("common.yes") : I18N.t("common.no")}`);
      }
    });
  }

  global.Voice = {
    ttsAvailable,
    micAvailable,
    hasVoiceFor,
    isActive,
    setEnabled,
    speak,
    speakNow,
    announce,
    startListening,
    stopListening,
    isListening: () => listening,
    match,
    run,
    readAloud,
    announcePage,
    attachGlobalHooks,
    COMMANDS,
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => {
      attachGlobalHooks();
      announcePage();
    });
  } else {
    attachGlobalHooks();
    announcePage();
  }
})(window);
