/* Independent, opt-in speech navigation. The assistant keeps its own mic and
   speech workflow; this control only accepts explicit navigation requests. */
(function (global) {
  const Recognition = global.SpeechRecognition || global.webkitSpeechRecognition || null;
  const STATUS_KEY = "ns_voice_navigation_confirmation";
  const COMMANDS = [
    { key: "nav.road_analysis", aliases: ["ai road analysis", "road analysis", "road quality", "சாலை பகுப்பாய்வு", "சாலைப் பகுப்பாய்வு", "சாலைப் பகுப்பாய்வை", "சாலை தரம்"] },
    { key: "nav.priorities", aliases: ["community priorities", "priorities", "priority", "முன்னுரிமைகள்", "முன்னுரிமை"] },
    { key: "nav.volunteer", aliases: ["volunteer", "தன்னார்வலர்", "தன்னார்வலர்கள்"] },
    { key: "nav.report", aliases: ["report page", "report", "complaint page", "complaint", "புகார் பக்கம்", "புகாரை", "புகார்"] },
    { key: "nav.map", aliases: ["problem map", "live map", "map", "பிரச்சினை வரைபடம்", "வரைபடத்தை", "வரைபடம்"] },
    { key: "nav.home", aliases: ["home page", "home", "main page", "முகப்பு பக்கம்", "முகப்பு", "வீடு"] },
  ];
  const DESTINATIONS = {
    "nav.home": "index.html",
    "nav.report": "report.html",
    "nav.priorities": "priorities.html",
    "nav.volunteer": "volunteer.html",
    "nav.map": "map.html",
    "nav.road_analysis": "map.html#road-analysis",
  };
  const ENGLISH_ACTION = /\b(?:go\s+to|take\s+me\s+to|open|show|navigate\s+to|visit|head\s+to)\b/;
  const TAMIL_ACTION = /(?:செல்லுங்கள்|செல்லவும்|செல்ல|போகுங்கள்|போகவும்|திறக்கவும்|திற|காட்டுங்கள்|காட்டவும்|காட்டு)/;
  const QUESTION_START = /^(?:(?:what|where|when|why|how|who|which|is|are|do|does|did|will|would|should)\b|(?:can|could|would)\s+you\s+(?:please\s+)?tell\s+me\b)/i;
  const TAMIL_QUESTION = /(?:என்ன|எங்கே|எங்கு|எப்படி|ஏன்|யார்|எது|உள்ளதா|இருக்கிறதா|முடியுமா|வேண்டுமா)/;

  let recognition = null;
  let stage = "idle";
  let timer = null;

  function text(key) {
    return I18N.t("voice_nav." + key);
  }

  function renderStatus(message, visible) {
    const status = document.getElementById("voiceNavStatus");
    if (!status) return;
    status.textContent = message || "";
    status.hidden = !visible;
  }

  function updateButton() {
    const button = document.getElementById("voiceNavButton");
    const label = document.getElementById("voiceNavLabel");
    if (!button || !label) return;
    const busy = stage === "listening" || stage === "processing";
    button.classList.toggle("is-listening", stage === "listening");
    button.classList.toggle("is-processing", stage === "processing");
    button.setAttribute("aria-label", text(busy ? (stage === "processing" ? "cancel" : "stop") : "button"));
    button.setAttribute("aria-pressed", busy ? "true" : "false");
    label.textContent = text(busy ? (stage === "processing" ? "cancel" : "stop") : "button");
  }

  function setStage(next) {
    stage = next;
    updateButton();
  }

  function isQuestion(value) {
    const phrase = String(value || "").trim();
    return QUESTION_START.test(phrase) || TAMIL_QUESTION.test(phrase);
  }

  function parseCommand(value) {
    const phrase = String(value || "").toLowerCase().replace(/[.,!?;:]/g, " ").replace(/\s+/g, " ").trim();
    if (!phrase || isQuestion(phrase)) return null;
    if (!ENGLISH_ACTION.test(phrase) && !TAMIL_ACTION.test(phrase)) return null;
    for (const command of COMMANDS) {
      if (command.aliases.some((alias) => phrase.includes(alias.toLowerCase()))) return command.key;
    }
    return null;
  }

  function getDestination(key) {
    const translatedLabel = Array.from(document.querySelectorAll("#mainNav [data-i18n]"))
      .find((element) => element.getAttribute("data-i18n") === key);
    const navLink = translatedLabel && translatedLabel.closest("a");
    return navLink ? navLink.getAttribute("href") : DESTINATIONS[key];
  }

  function cancel() {
    if (timer !== null) {
      global.clearTimeout(timer);
      timer = null;
    }
    if (recognition) {
      try { recognition.abort(); } catch (e) {}
      recognition = null;
    }
    setStage("idle");
    renderStatus(text("cancelled"), true);
  }

  function onTranscript(transcript) {
    setStage("processing");
    const commandKey = parseCommand(transcript);
    if (!commandKey) {
      setStage("idle");
      renderStatus(isQuestion(transcript) ? text("question") : text("not_understood"), true);
      return;
    }

    const href = getDestination(commandKey);
    if (!href) {
      setStage("idle");
      renderStatus(text("not_understood"), true);
      return;
    }

    renderStatus(I18N.tf("voice_nav.opening", { page: I18N.t(commandKey) }), true);
    timer = global.setTimeout(function () {
      timer = null;
      const target = new URL(href, global.location.href);
      if (target.href === global.location.href) {
        setStage("idle");
        renderStatus(I18N.tf("voice_nav.opened", { page: I18N.t(commandKey) }), true);
        return;
      }
      try { global.sessionStorage.setItem(STATUS_KEY, commandKey); } catch (e) {}
      global.location.assign(target.href);
    }, 1800);
  }

  function start() {
    if (!Recognition) {
      renderStatus(text("unsupported"), true);
      return;
    }
    if (global.isSecureContext === false) {
      renderStatus(text("insecure"), true);
      return;
    }
    if (global.Voice && Voice.isListening()) {
      renderStatus(text("assistant_mic_busy"), true);
      return;
    }

    let activeRecognition;
    try {
      activeRecognition = new Recognition();
      activeRecognition.lang = I18N.lang === "ta" ? "ta-IN" : "en-IN";
      activeRecognition.continuous = false;
      activeRecognition.interimResults = false;
      activeRecognition.maxAlternatives = 1;
      activeRecognition.onstart = function () {
        setStage("listening");
        renderStatus(text("listening"), true);
      };
      activeRecognition.onresult = function (event) {
        const result = event.results && event.results[0] && event.results[0][0];
        const transcript = result && result.transcript;
        if (transcript) onTranscript(String(transcript).trim());
      };
      activeRecognition.onerror = function (event) {
        if (recognition !== activeRecognition) return;
        recognition = null;
        setStage("idle");
        const key = event && event.error === "not-allowed" || event && event.error === "service-not-allowed"
          ? "denied"
          : event && event.error === "no-speech"
            ? "no_speech"
            : event && event.error === "network"
              ? "network"
              : "error";
        renderStatus(I18N.tf("voice_nav." + key, { code: event && event.error || "error" }), true);
      };
      activeRecognition.onend = function () {
        if (recognition !== activeRecognition) return;
        recognition = null;
        if (stage === "listening") {
          setStage("idle");
          renderStatus(text("no_speech"), true);
        }
      };
      recognition = activeRecognition;
      setStage("listening");
      renderStatus(text("listening"), true);
      activeRecognition.start();
    } catch (error) {
      recognition = null;
      setStage("idle");
      renderStatus(I18N.tf("voice_nav.error", { code: error && error.message || "start_failed" }), true);
    }
  }

  function inject() {
    if (document.getElementById("voiceNavigation")) return;
    const wrapper = document.createElement("div");
    wrapper.id = "voiceNavigation";
    wrapper.className = "voice-nav";
    wrapper.innerHTML =
      '<p id="voiceNavStatus" class="voice-nav-status" role="status" aria-live="polite" hidden></p>' +
      '<p id="voiceNavPrivacy" class="sr-only"></p>' +
      '<button id="voiceNavButton" class="voice-nav-button" type="button" aria-pressed="false" aria-describedby="voiceNavPrivacy">' +
      '<span class="voice-nav-icon" aria-hidden="true">🎙️</span>' +
      '<span id="voiceNavLabel"></span></button>';
    document.body.appendChild(wrapper);
    document.getElementById("voiceNavPrivacy").textContent = text("privacy");
    updateButton();

    document.getElementById("voiceNavButton").addEventListener("click", function () {
      if (stage !== "idle") cancel();
      else start();
    });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && stage !== "idle") cancel();
    });
    document.addEventListener("click", function (event) {
      const assistantMic = event.target && event.target.closest && event.target.closest("#asMic");
      if (assistantMic && stage !== "idle") cancel();
    }, true);
    document.addEventListener("ns:langchange", function () {
      updateButton();
      const privacy = document.getElementById("voiceNavPrivacy");
      if (privacy) privacy.textContent = text("privacy");
      if (stage === "listening") renderStatus(text("listening"), true);
    });
    try {
      const key = global.sessionStorage.getItem(STATUS_KEY);
      if (key && DESTINATIONS[key]) {
        global.sessionStorage.removeItem(STATUS_KEY);
        renderStatus(I18N.tf("voice_nav.opened", { page: I18N.t(key) }), true);
        global.setTimeout(function () { renderStatus("", false); }, 6000);
      }
    } catch (e) {}
  }

  global.VoiceNavigation = { parseCommand: parseCommand, isQuestion: isQuestion };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", inject);
  else inject();
})(window);
