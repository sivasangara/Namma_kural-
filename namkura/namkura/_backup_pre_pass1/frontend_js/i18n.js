/* NammaSolution — Language configuration (i18n).
   Translations live in this single file so more Indian languages can be added
   later by extending the `dict` object. Official department names are NOT
   machine-translated; they stay as configured on the backend. */
(function (global) {
  const dict = {
    en: {
      "nav.home": "Home",
      "nav.report": "Report a Problem",
      "nav.track": "Track Complaint",
      "nav.map": "Problem Map",
      "nav.dashboard": "Authority Dashboard",
      "nav.analytics": "Analytics",
      "nav.admin": "Admin",
      "nav.sources": "Data Sources",
      "nav.logout": "Logout",

      "brand.tagline": "From Citizen Report to Local Solution",

      "hero.title": "NammaSolution",
      "hero.tag": "See a Problem. Report It. Track the Solution.",
      "hero.support":
        "An AI-powered public problem reporting and resolution platform for smarter local services.",
      "hero.report": "Report a Problem",
      "hero.track": "Track Complaint",
      "hero.map": "View Problem Map",
      "hero.dashboard": "Authority Dashboard",
      "hero.pilot": "Pilot area: Sholinganallur, Chennai, Tamil Nadu",

      "cap.ai": "AI Detection",
      "cap.gps": "GPS Location",
      "cap.map": "Live Map",
      "cap.priority": "Smart Priority",
      "cap.tracking": "Complaint Tracking",
      "cap.lang": "Tamil + English",

      "how.title": "How It Works",
      "how.1.t": "Capture", "how.1.d": "Photograph the public problem.",
      "how.2.t": "Locate", "how.2.d": "GPS pinpoints the exact location.",
      "how.3.t": "Analyze", "how.3.d": "AI detects the issue and severity.",
      "how.4.t": "Assign", "how.4.d": "Routed to a suggested authority.",
      "how.5.t": "Track", "how.5.d": "Follow the complaint timeline.",
      "how.6.t": "Resolve", "how.6.d": "Authority closes the issue.",

      "feat.title": "Features",
      "report.title": "Report a Public Problem",
      "report.subtitle":
        "Capture a photo, let GPS find the location, and submit. Minimal typing needed.",

      "step1": "Capture / Upload Image",
      "step2": "Location",
      "step3": "AI Analysis",
      "step4": "Details & Submit",

      "btn.capture": "📷 Capture Image",
      "btn.upload": "📁 Upload Image",
      "btn.detect": "📍 Detect Location",
      "btn.submit": "📤 Submit Complaint",
      "btn.next": "Next",
      "btn.back": "Back",
      "btn.manual": "Select Location Manually",

      "gps.detected": "📍 Your current location detected",
      "gps.requesting": "Requesting location permission…",
      "gps.denied":
        "Location permission is required for automatic location detection.",
      "gps.lowacc": "Location accuracy is low. Please confirm the map marker.",
      "gps.unavailable": "Geolocation is not available on this device.",
      "gps.maptip": "Tap the map to place the pin, or drag it to adjust the exact spot.",
      "lat": "Latitude", "lon": "Longitude", "acc": "Accuracy",
      "marker.you": "Citizen Location",

      "loc.selectLabel": "Local Area (if not detected or wrong)",
      "loc.autoOption": "Auto-detect from map / GPS",
      "loc.selectHint": "Missing or wrong area? Choose your local area — the report will use it.",
      "loc.manualSource": "Manual selection",

      "ai.title": "AI Analysis",
      "ai.detected": "Detected Issue",
      "ai.category": "Category",
      "ai.confidence": "Confidence",
      "ai.severity": "Severity",
      "ai.why": "Why this priority?",
      "ai.proto": "Prototype AI Analysis",
      "ai.unavailable":
        "AI analysis is temporarily unavailable. You can still submit the complaint manually.",
      "ai.analyzing": "Analyzing image…",

      "form.name": "Name",
      "form.mobile": "Mobile Number",
      "form.email": "Email (optional)",
      "form.category": "Problem Category",
      "form.desc": "Description",
      "form.location": "Location",
      "form.privacy":
        "Your information is used only for complaint processing in this prototype.",
      "form.required": "Please fill in your name and mobile number.",

      "cat.Road": "Road", "cat.Garbage": "Garbage", "cat.Water": "Water",
      "cat.Drainage": "Drainage", "cat.Street Light": "Street Light",
      "cat.Tree": "Tree", "cat.Public Safety": "Public Safety", "cat.Other": "Other",

      "sev.High": "High", "sev.Medium": "Medium", "sev.Low": "Low",

      "success.title": "Your complaint has been successfully registered.",
      "success.id": "Complaint ID",

      "track.title": "Track Your Complaint",
      "track.placeholder": "Enter Complaint ID (e.g. NS-2026-0001)",
      "track.btn": "Track",
      "track.notfound": "No complaint found with that ID.",
      "tl.submitted": "Complaint Submitted",
      "tl.ai": "AI Analysis Completed",
      "tl.loc": "Location Verified",
      "tl.assigned": "Assigned",
      "tl.progress": "In Progress",
      "tl.resolved": "Resolved",

      "dash.title": "Authority Dashboard",
      "dash.total": "Total Complaints", "dash.pending": "Pending",
      "dash.progress": "In Progress", "dash.resolved": "Resolved",
      "dash.high": "High Priority", "dash.today": "Today's Complaints",
      "dash.proto": "Prototype Data",

      "tbl.id": "Complaint ID", "tbl.date": "Date", "tbl.cat": "Category",
      "tbl.problem": "Problem", "tbl.loc": "Locality", "tbl.sev": "Severity",
      "tbl.status": "Status", "tbl.auth": "Suggested Authority", "tbl.actions": "Actions",
      "act.view": "View", "act.status": "Update Status", "act.map": "View Map", "act.remark": "Add Remark",

      "map.title": "Live Problem Map",
      "filter.category": "Category", "filter.severity": "Severity",
      "filter.status": "Status", "filter.locality": "Locality", "filter.all": "All",

      "analytics.title": "Analytics",
      "an.category": "Complaints by Category",
      "an.severity": "Complaints by Severity",
      "an.status": "Complaints by Status",
      "an.locality": "Complaints by Locality",
      "an.time": "Complaints over Time",
      "an.avg": "Average Resolution Time",
      "an.hotspots": "Problem Hotspots",
      "an.recurring": "Recurring Problem Detection",
      "an.hours": "hours",

      "footer.rights": "Prototype build. Not affiliated with or endorsed by any government body.",
      "footer.sources": "Data Sources",
      "common.demo": "Demo Record",
      "common.loading": "Loading…",
      "common.close": "Close",
      "common.save": "Save",
      "common.cancel": "Cancel",

      "login.title": "Admin Login",
      "login.subtitle": "Restricted area: Authority Dashboard, Analytics and Admin configuration.",
      "login.password": "Admin Password",
      "login.btn": "Sign in",
      "login.error": "Incorrect password. Please try again.",
      "login.noservice":
        "The backend is running an old version without the login service. Restart the server and try again.",
      "login.note":
        "Only the authority pages require this login. Citizen reporting, complaint tracking and the public problem map stay open to everyone.",
    },

    ta: {
      "nav.home": "முகப்பு",
      "nav.report": "பிரச்சினையைப் புகாரளிக்கவும்",
      "nav.track": "புகார் கண்காணிப்பு",
      "nav.map": "பிரச்சினை வரைபடம்",
      "nav.dashboard": "அதிகாரி டாஷ்போர்டு",
      "nav.analytics": "பகுப்பாய்வு",
      "nav.admin": "நிர்வாகம்",
      "nav.sources": "தரவு ஆதாரங்கள்",
      "nav.logout": "வெளியேறு",

      "brand.tagline": "குடிமகன் புகாரிலிருந்து உள்ளூர் தீர்வு வரை",

      "hero.title": "நம்மSolution",
      "hero.tag": "பிரச்சினையைப் பாருங்கள். புகாரளியுங்கள். தீர்வைக் கண்காணியுங்கள்.",
      "hero.support":
        "சிறந்த உள்ளூர் சேவைகளுக்கான AI-இயங்கும் பொதுப் பிரச்சினை புகார் மற்றும் தீர்வு தளம்.",
      "hero.report": "பிரச்சினையைப் புகாரளிக்கவும்",
      "hero.track": "புகாரைக் கண்காணி",
      "hero.map": "பிரச்சினை வரைபடம்",
      "hero.dashboard": "அதிகாரி டாஷ்போர்டு",
      "hero.pilot": "சோதனைப் பகுதி: சோழிங்கநல்லூர், சென்னை, தமிழ்நாடு",

      "cap.ai": "AI கண்டறிதல்",
      "cap.gps": "GPS இருப்பிடம்",
      "cap.map": "நேரடி வரைபடம்",
      "cap.priority": "ஹீரான் கவனம்",
      "cap.tracking": "புகார் கண்காணிப்பு",
      "cap.lang": "தமிழ் + ஆங்கிலம்",

      "how.title": "எப்படி வேலை செய்கிறது",
      "how.1.t": "படம் பிடி", "how.1.d": "பொதுப் பிரச்சினையை புகைப்படம் எடுக்கவும்.",
      "how.2.t": "இருப்பிடம்", "how.2.d": "GPS சரியான இடத்தைக் கண்டறியும்.",
      "how.3.t": "பகுப்பாய்வு", "how.3.d": "AI பிரச்சினையையும் தீவிரத்தையும் கண்டறியும்.",
      "how.4.t": "ஒப்படைப்பு", "how.4.d": "பரிந்துரைக்கப்பட்ட அதிகாரத்திற்கு அனுப்பப்படும்.",
      "how.5.t": "கண்காணி", "how.5.d": "புகாரின் காலவரிசையைப் பின்தொடரவும்.",
      "how.6.t": "தீர்வு", "how.6.d": "அதிகாரி பிரச்சினையை முடிப்பார்.",

      "feat.title": "அம்சங்கள்",
      "report.title": "பொதுப் பிரச்சினையைப் புகாரளியுங்கள்",
      "report.subtitle":
        "புகைப்படம் எடுத்து, GPS இடத்தைக் கண்டறிய விட்டு, சமர்ப்பியுங்கள். குறைவான தட்டச்சு தேவை.",

      "step1": "படம் பிடி / பதிவேற்று",
      "step2": "இருப்பிடம்",
      "step3": "AI பகுப்பாய்வு",
      "step4": "விவரங்கள் & சமர்ப்பிப்பு",

      "btn.capture": "📷 படம் பிடி",
      "btn.upload": "📁 படம் பதிவேற்று",
      "btn.detect": "📍 இருப்பிடம் கண்டறி",
      "btn.submit": "📤 புகார் சமர்ப்பி",
      "btn.next": "அடுத்து",
      "btn.back": "பின்",
      "btn.manual": "கைமுறையாக இடத்தைத் தேர்ந்தெடு",

      "gps.detected": "📍 உங்கள் தற்போதைய இருப்பிடம் கண்டறியப்பட்டது",
      "gps.requesting": "இருப்பிட அனுமதி கோரப்படுகிறது…",
      "gps.denied": "தானியங்கி இருப்பிட கண்டறிதலுக்கு இருப்பிட அனுமதி தேவை.",
      "gps.lowacc": "இருப்பிட துல்லியம் குறைவாக உள்ளது. வரைபடக் குறியீட்டை உறுதிப்படுத்தவும்.",
      "gps.unavailable": "இந்த சாதனத்தில் இருப்பிட வசதி இல்லை.",
      "gps.maptip": "வரைபடத்தில் தட்டி இருப்பிடக் குறியை வைக்கவும், இழுத்து சரியான இடத்தைச் சரிசெய்யவும்.",
      "lat": "அட்சரேகை", "lon": "தீர்க்கரேகை", "acc": "துல்லியம்",
      "marker.you": "குடிமகன் இருப்பிடம்",

      "loc.selectLabel": "உள்ளூர் பகுதி (கண்டறியவில்லை அல்லது தவறு எனில்)",
      "loc.autoOption": "வரைபடம் / GPS மூலம் தானாகக் கண்டறி",
      "loc.selectHint": "பகுதி கிடைக்கவில்லையா அல்லது தவறா? உங்கள் உள்ளூர் பகுதியைத் தேர்ந்தெடுக்கவும் — அது புகாரில் பயன்படுத்தப்படும்.",
      "loc.manualSource": "கைமுறை தேர்வு",

      "ai.title": "AI பகுப்பாய்வு",
      "ai.detected": "கண்டறியப்பட்ட பிரச்சினை",
      "ai.category": "வகை",
      "ai.confidence": "நம்பகத்தன்மை",
      "ai.severity": "தீவிரம்",
      "ai.why": "ஏன் இந்த முன்னுரிமை?",
      "ai.proto": "முன்மாதிரி AI பகுப்பாய்வு",
      "ai.unavailable":
        "AI பகுப்பாய்வு தற்காலிகமாக கிடைக்கவில்லை. நீங்கள் கைமுறையாக புகாரை சமர்ப்பிக்கலாம்.",
      "ai.analyzing": "படம் பகுப்பாய்வு செய்யப்படுகிறது…",

      "form.name": "பெயர்",
      "form.mobile": "கைபேசி எண்",
      "form.email": "மின்னஞ்சல் (விருப்பம்)",
      "form.category": "பிரச்சினை வகை",
      "form.desc": "விளக்கம்",
      "form.location": "இருப்பிடம்",
      "form.privacy":
        "இந்த முன்மாதிரியில் புகார் செயலாக்கத்திற்கு மட்டுமே உங்கள் தகவல் பயன்படுத்தப்படுகிறது.",
      "form.required": "உங்கள் பெயர் மற்றும் கைபேசி எண்ணை நிரப்பவும்.",

      "cat.Road": "சாலை", "cat.Garbage": "குப்பை", "cat.Water": "தண்ணீர்",
      "cat.Drainage": "வடிகால்", "cat.Street Light": "தெருவிளக்கு",
      "cat.Tree": "மரம்", "cat.Public Safety": "பொது பாதுகாப்பு", "cat.Other": "மற்றவை",

      "sev.High": "அதிகம்", "sev.Medium": "நடுத்தரம்", "sev.Low": "குறைவு",

      "success.title": "உங்கள் புகார் வெற்றிகரமாக பதிவு செய்யப்பட்டது.",
      "success.id": "புகார் எண்",

      "track.title": "உங்கள் புகாரைக் கண்காணிக்கவும்",
      "track.placeholder": "புகார் எண்ணை உள்ளிடவும் (எ.கா. NS-2026-0001)",
      "track.btn": "கண்காணி",
      "track.notfound": "அந்த எண்ணில் புகார் எதுவும் இல்லை.",
      "tl.submitted": "புகார் சமர்ப்பிக்கப்பட்டது",
      "tl.ai": "AI பகுப்பாய்வு முடிந்தது",
      "tl.loc": "இருப்பிடம் சரிபார்க்கப்பட்டது",
      "tl.assigned": "ஒப்படைக்கப்பட்டது",
      "tl.progress": "செயலில்",
      "tl.resolved": "தீர்க்கப்பட்டது",

      "dash.title": "அதிகாரி டாஷ்போர்டு",
      "dash.total": "மொத்த புகார்கள்", "dash.pending": "நிலுவையில்",
      "dash.progress": "செயலில்", "dash.resolved": "தீர்க்கப்பட்டது",
      "dash.high": "அதிக முன்னுரிமை", "dash.today": "இன்றைய புகார்கள்",
      "dash.proto": "முன்மாதிரி தரவு",

      "tbl.id": "புகார் எண்", "tbl.date": "தேதி", "tbl.cat": "வகை",
      "tbl.problem": "பிரச்சினை", "tbl.loc": "பகுதி", "tbl.sev": "தீவிரம்",
      "tbl.status": "நிலை", "tbl.auth": "பரிந்துரைக்கப்பட்ட அதிகாரம்", "tbl.actions": "செயல்கள்",
      "act.view": "பார்", "act.status": "நிலை மாற்று", "act.map": "வரைபடம்", "act.remark": "குறிப்பு சேர்",

      "map.title": "நேரடி பிரச்சினை வரைபடம்",
      "filter.category": "வகை", "filter.severity": "தீவிரம்",
      "filter.status": "நிலை", "filter.locality": "பகுதி", "filter.all": "அனைத்தும்",

      "analytics.title": "பகுப்பாய்வு",
      "an.category": "வகை வாரியான புகார்கள்",
      "an.severity": "தீவிரம் வாரியான புகார்கள்",
      "an.status": "நிலை வாரியான புகார்கள்",
      "an.locality": "பகுதி வாரியான புகார்கள்",
      "an.time": "காலப்போக்கில் புகார்கள்",
      "an.avg": "சராசரி தீர்வு நேரம்",
      "an.hotspots": "பிரச்சினை மையங்கள்",
      "an.recurring": "மீண்டும் வரும் பிரச்சினை கண்டறிதல்",
      "an.hours": "மணி",

      "footer.rights": "முன்மாதிரி பதிப்பு. எந்த அரசு அமைப்புடனும் தொடர்புடையது அல்ல.",
      "footer.sources": "தரவு ஆதாரங்கள்",
      "common.demo": "மாதிரி பதிவு",
      "common.loading": "ஏற்றுகிறது…",
      "common.close": "மூடு",
      "common.save": "சேமி",
      "common.cancel": "ரத்து",

      "login.title": "நிர்வாக உள்நுழைவு",
      "login.subtitle": "கட்டுப்படுத்தப்பட்ட பகுதி: அதிகாரி டாஷ்போர்டு, பகுப்பாய்வு மற்றும் நிர்வாக அமைப்புகள்.",
      "login.password": "நிர்வாக கடவுச்சொல்",
      "login.btn": "உள்நுழை",
      "login.error": "தவறான கடவுச்சொல். மீண்டும் முயற்சிக்கவும்.",
      "login.noservice":
        "பின்தளம் பழைய பதிப்பில் இயங்குகிறது — உள்நுழைவு சேவை இல்லை. சேவையகத்தை மீண்டும் தொடங்கி முயற்சிக்கவும்.",
      "login.note":
        "இந்த உள்நுழைவு அதிகாரி பக்கங்களுக்கு மட்டுமே தேவை. குடிமகன் புகாரளித்தல், புகார் கண்காணிப்பு மற்றும் பொது பிரச்சினை வரைபடம் அனைவருக்கும் திறந்தே உள்ளது.",
    },
  };

  const STORE_KEY = "ns_lang";
  let current = localStorage.getItem(STORE_KEY) || "en";
  if (!dict[current]) current = "en";

  function t(key) {
    return (dict[current] && dict[current][key]) || dict.en[key] || key;
  }

  function setLang(lang) {
    if (!dict[lang]) return;
    current = lang;
    localStorage.setItem(STORE_KEY, lang);
    apply();
    document.dispatchEvent(new CustomEvent("ns:langchange", { detail: { lang } }));
  }

  function apply(root) {
    const scope = root || document;
    scope.querySelectorAll("[data-i18n]").forEach((el) => {
      el.textContent = t(el.getAttribute("data-i18n"));
    });
    scope.querySelectorAll("[data-i18n-ph]").forEach((el) => {
      el.setAttribute("placeholder", t(el.getAttribute("data-i18n-ph")));
    });
    scope.querySelectorAll("[data-i18n-aria]").forEach((el) => {
      el.setAttribute("aria-label", t(el.getAttribute("data-i18n-aria")));
    });
    document.documentElement.lang = current === "ta" ? "ta" : "en";
    // update switcher active state
    scope.querySelectorAll(".lang-switch button").forEach((b) => {
      b.classList.toggle("active", b.dataset.lang === current);
    });
  }

  global.I18N = { t, setLang, apply, get lang() { return current; }, dict };
})(window);
