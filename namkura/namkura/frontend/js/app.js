/* Namma Kural — shared app shell: header, nav, footer, toasts, helpers.
   Every page includes <div id="site-header"></div> and <div id="site-footer"></div>.

   The header is two rows: the brand plus the language and account controls, then
   a quick shortcut bar carrying the page links. These links in two languages do
   not fit one row — the Tamil labels are about a quarter wider than the English
   ones — so the bar scrolls sideways instead of pushing navigation outside the
   header. Below 721px the same markup becomes the hamburger drawer.

   The nav adapts to the signed-in role, but that is presentation only — the
   backend checks the role on every protected call, so removing a link here
   never grants or removes an actual permission. */
(function (global) {
  const PUBLIC_NAV = [
    { href: "index.html", key: "nav.home", ico: "🏠" },
    { href: "report.html", key: "nav.report", ico: "📝" },
    { href: "priorities.html", key: "nav.priorities", ico: "🗳️" },
    { href: "volunteer.html", key: "nav.volunteer", ico: "🦺" },
    { href: "respond.html", key: "nav.respond", ico: "🚨" },
    { href: "track.html", key: "nav.track", ico: "🔍" },
    { href: "map.html", key: "nav.map", ico: "🗺️" },
    { href: "map.html#road-analysis", key: "nav.road_analysis", ico: "🛣️" },
    { href: "traffic-pulse.html", key: "nav.traffic_pulse", ico: "🚦" },
    { href: "water-intelligence.html", key: "nav.water_intelligence", ico: "💧" },
    { href: "local-jobs.html", key: "nav.local_jobs", ico: "💼" },
    { href: "budget.html", key: "nav.budget", ico: "💰" },
    { href: "transparency.html", key: "nav.transparency", ico: "🏛️" },
  ];

  const FOOTER_SOURCES = [
    { name: "Greater Chennai Corporation", url: "https://www.chennaicorporation.gov.in/" },
    { name: "Chennai District Administration", url: "https://chennai.nic.in/" },
    { name: "OpenStreetMap", url: "https://www.openstreetmap.org/" },
  ];

  function currentPage() {
    const p = location.pathname.split("/").pop();
    return p && p.length ? p : "index.html";
  }

  /* The icon is decoration (aria-hidden); the label stays a real, translatable
     text node so screen readers, the dictionary and the voice layer all read the
     same words. */
  function navLink(item, cur) {
    return `<a href="${item.href}"${item.id ? ` id="${item.id}"` : ""}${
      cur === item.href ? ' class="active" aria-current="page"' : ""
    }><span class="nav-ico" aria-hidden="true">${item.ico}</span>` +
    `<span class="nav-label" data-i18n="${item.key}">${item.key}</span></a>`;
  }

  /* Authority links appear for the accounts the server marked as staff;
     an administrator additionally sees the configuration page. */
  function staffNav() {
    if (!global.Auth || !Auth.isStaff()) return [];
    const links = [
      { href: "dashboard.html", key: "nav.dashboard", ico: "📊" },
      { href: "deadlines.html", key: "nav.deadlines", ico: "⏳" },
      { href: "analytics.html", key: "nav.analytics", ico: "📈" },
      { href: "jobs-admin.html", key: "nav.jobs_admin", ico: "💼" },
    ];
    if (Auth.isAdmin()) links.push({ href: "admin.html", key: "nav.admin", ico: "🛠️" });
    return links;
  }

  function accountNav() {
    if (global.Auth && Auth.isLoggedIn()) {
      const links = [
        { href: "my-activity.html", key: "nav.my_activity", ico: "🧾" },
      ];
      /* The volunteer console is a work surface, not a privilege switch: the
         link only appears for accounts the server already marked `volunteer`,
         and every action on that page is re-checked by the API. */
      if (Auth.role() === "volunteer") {
        links.push({ href: "volunteer-dashboard.html", key: "nav.volunteer_complaints", ico: "🧰" });
      }
      links.push(
        { href: "account.html", key: "nav.account", ico: "👤" },
        { href: "#logout", key: "nav.logout", ico: "🚪", id: "logoutLink" },
      );
      return links;
    }
    return [
      { href: "login.html", key: "nav.login", ico: "🔑" },
      { href: "register.html", key: "nav.register", ico: "✍️" },
    ];
  }

  function navSection(labelKey, links, cur) {
    if (!links.length) return "";
    return `
      <div class="nav-section">
        <span class="nav-section-label" data-i18n="${labelKey}">${labelKey}</span>
        <div class="nav-section-links">${links.map((l) => navLink(l, cur)).join("")}</div>
      </div>`;
  }

  /* Sticky height is published as --stick-h so full-height views (the map)
     subtract what the header really occupies instead of a guessed constant. */
  function measureHeader() {
    const h = document.querySelector(".site-header");
    if (h) document.documentElement.style.setProperty("--stick-h", h.offsetHeight + "px");
  }

  let syncNavArrows = null;

  /* Arrow buttons for the shortcut bar. They exist only while there is
     something to scroll, so an English page that fits shows none and a Tamil
     page that does not shows both. */
  function wireNavScroll(nav) {
    const prev = document.getElementById("navPrev");
    const next = document.getElementById("navNext");
    if (!prev || !next) { syncNavArrows = null; return; }

    function sync() {
      const max = nav.scrollWidth - nav.clientWidth;
      const scrollable = max > 4;
      const left = nav.scrollLeft;
      prev.hidden = !scrollable || left <= 2;
      next.hidden = !scrollable || left >= max - 2;
      measureHeader();
    }
    [prev, next].forEach((btn) =>
      btn.addEventListener("click", () => {
        const step = Math.max(160, Math.round(nav.clientWidth * 0.7));
        nav.scrollBy({ left: step * Number(btn.dataset.navDir), behavior: "smooth" });
      })
    );
    nav.addEventListener("scroll", sync, { passive: true });
    syncNavArrows = sync;
  }

  function renderHeader() {
    const host = document.getElementById("site-header");
    if (!host) return;
    const cur = currentPage();
    const account = global.Auth ? Auth.account() : null;
    const who = account
      ? `<span class="nav-user" title="${NS.esc(account.display_name)}">${NS.esc(
          account.display_name
        )} · ${I18N.t("role." + account.role)}</span>`
      : "";

    host.innerHTML = `
      <header class="site-header">
        <div class="header-inner">
          <a class="brand" href="index.html">
            <img src="assets/namma-kural-logo.png" data-i18n-alt="brand.logo_alt" alt="Namma Kural logo" />
            <span class="brand-text">
              <span class="brand-name">Namma Kural</span>
              <span class="brand-tag" data-i18n="brand.tagline">From Citizen Report to Local Solution</span>
            </span>
          </a>
          <div class="header-tools">
            <div class="lang-switch" role="group" data-i18n-aria="common.language" aria-label="Language">
              <button data-lang="en" class="${I18N.lang === "en" ? "active" : ""}" aria-pressed="${
                I18N.lang === "en"
              }">English</button>
              <button data-lang="ta" class="${I18N.lang === "ta" ? "active" : ""}" aria-pressed="${
                I18N.lang === "ta"
              }">தமிழ்</button>
            </div>
            ${who}
            <button class="nav-toggle" id="navToggle" aria-expanded="false" aria-controls="mainNav"
                    data-i18n-aria="nav.menu" aria-label="Open menu">☰</button>
          </div>
        </div>
        <div class="header-bar">
          <button class="nav-arrow" id="navPrev" data-nav-dir="-1" type="button"
                  data-i18n-aria="nav.scroll_prev" aria-label="Scroll navigation left" hidden>&lsaquo;</button>
          <nav class="main-nav" id="mainNav" data-i18n-aria="nav.main" aria-label="Main">
            ${navSection("nav.section.public", PUBLIC_NAV, cur)}
            ${navSection("nav.section.staff", staffNav(), cur)}
            ${navSection("nav.section.account", accountNav(), cur)}
          </nav>
          <button class="nav-arrow" id="navNext" data-nav-dir="1" type="button"
                  data-i18n-aria="nav.scroll_next" aria-label="Scroll navigation right" hidden>&rsaquo;</button>
        </div>
      </header>`;

    const toggle = document.getElementById("navToggle");
    const nav = document.getElementById("mainNav");
    toggle &&
      toggle.addEventListener("click", () => {
        const open = nav.classList.toggle("open");
        toggle.setAttribute("aria-expanded", open ? "true" : "false");
      });
    host.querySelectorAll(".lang-switch button").forEach((b) =>
      b.addEventListener("click", () => I18N.setLang(b.dataset.lang))
    );
    wireNavScroll(nav);

    const logout = document.getElementById("logoutLink");
    logout &&
      logout.addEventListener("click", async (e) => {
        e.preventDefault();
        logout.setAttribute("aria-disabled", "true");
        await NS.signOut();
      });
  }

  /* Sign out for real: tell the server (its session table rotates the token so
     a copied token cannot outlive the logout), then clear the browser copy. */
  async function signOut() {
    try {
      await API.logout();
    } catch (err) {
      // A dead/expired session still ends here; the local copy is dropped.
    }
    Auth.clearSession();
    location.href = "index.html?signedout=1";
  }

  function renderFooter() {
    const host = document.getElementById("site-footer");
    if (!host) return;
    host.innerHTML = `
      <footer class="site-footer">
        <div class="container">
          <div class="footer-grid">
            <div>
              <div class="footer-brand">
                <img src="assets/namma-kural-logo.png" alt="" />
                <strong>Namma Kural</strong>
              </div>
              <p class="small" style="color:#9fb2cf;margin-top:10px;">
                <span data-i18n="footer.pilot_line">Sholinganallur Pilot · Chennai, Tamil Nadu</span><br/>
                <span data-i18n="footer.zone_line">Greater Chennai Corporation — Zone XV (Sholinganallur)</span>
              </p>
              <p class="small" style="color:#9fb2cf;">
                <span class="tag-proto" data-i18n="common.prototype">Prototype</span>
                <span data-i18n="footer.rights">Prototype build.</span>
              </p>
            </div>
            <div>
              <h4 data-i18n="footer.sources">Data Sources</h4>
              <ul>
                ${FOOTER_SOURCES.map(
                  (s) =>
                    `<li><a href="${s.url}" target="_blank" rel="noopener noreferrer">${s.name}</a></li>`
                ).join("")}
                <li><a href="data-sources.html" data-i18n="nav.sources">Data Sources</a></li>
              </ul>
            </div>
            <div>
              <h4>Namma Kural</h4>
              <ul>
                <li><a href="report.html" data-i18n="nav.report">Report</a></li>
                <li><a href="track.html" data-i18n="nav.track">Track</a></li>
                <li><a href="map.html" data-i18n="nav.map">Map</a></li>
                <li><a href="budget.html" data-i18n="nav.budget">Budgets</a></li>
                <li><a href="dashboard.html" data-i18n="nav.dashboard">Dashboard</a></li>
                <li><a href="my-activity.html" data-i18n="nav.my_activity">My dashboard</a></li>
                <li><a href="account.html" data-i18n="nav.account">My account</a></li>
              </ul>
            </div>
          </div>
          <div class="footer-bottom">
            <span>© 2026 Namma Kural — <span data-i18n="footer.rights"></span></span>
            <span data-i18n="footer.demo_routing">Demo Routing · Suggested Authority only</span>
          </div>
        </div>
      </footer>`;
  }

  function toast(msg, type = "info", ms = 3600) {
    let root = document.getElementById("toast-root");
    if (!root) {
      root = document.createElement("div");
      root.id = "toast-root";
      root.setAttribute("role", "status");
      root.setAttribute("aria-live", "polite");
      document.body.appendChild(root);
    }
    const el = document.createElement("div");
    el.className = "toast " + (type || "");
    el.textContent = msg;
    root.appendChild(el);
    setTimeout(() => el.remove(), ms);
    /* Voice guidance reads the result aloud — the same sentence the user sees,
       so nothing is announced that is not also on screen. */
    if (global.Voice) Voice.announce(null, null, msg);
  }

  /* Accessible replacement for window.confirm(). Returns a Promise<boolean> so
     callers keep the same "if (!ok) return" shape. Reuses the .modal-backdrop
     CSS, traps Tab inside the dialog, closes on Escape or a backdrop click, and
     restores focus to the trigger so keyboard users are not left stranded. */
  function confirmDialog(opts) {
    const o = typeof opts === "string" ? { message: opts } : opts || {};
    return new Promise((resolve) => {
      const backdrop = document.createElement("div");
      backdrop.className = "modal-backdrop open";
      const okLabel = esc(o.confirmText || I18N.t("common.confirm"));
      const cancelLabel = esc(o.cancelText || I18N.t("common.cancel"));
      const title = esc(o.title || I18N.t("common.confirm"));
      backdrop.innerHTML = `<div class="modal" role="dialog" aria-modal="true" aria-labelledby="nsConfirmTitle" style="max-width:460px">
        <div class="modal-head"><h3 id="nsConfirmTitle" style="margin:0;font-size:1.05rem">${title}</h3>
          <button class="modal-close" type="button" data-x aria-label="${esc(I18N.t("common.close"))}">&times;</button></div>
        <div class="modal-body"><p style="margin:0">${esc(o.message || "")}</p></div>
        <div class="modal-body" style="padding-top:0;display:flex;gap:10px;justify-content:flex-end">
          <button class="btn btn-ghost" type="button" data-cancel>${cancelLabel}</button>
          <button class="btn ${o.danger ? "btn-danger" : "btn-primary"}" type="button" data-ok>${okLabel}</button>
        </div></div>`;
      document.body.appendChild(backdrop);
      const prevFocus = document.activeElement;
      const okBtn = backdrop.querySelector("[data-ok]");
      const cancelBtn = backdrop.querySelector("[data-cancel]");
      const closeBtn = backdrop.querySelector("[data-x]");
      let settled = false;
      function close(result) {
        if (settled) return;
        settled = true;
        document.removeEventListener("keydown", onKey, true);
        backdrop.remove();
        if (prevFocus && prevFocus.focus) prevFocus.focus();
        resolve(result);
      }
      function onKey(e) {
        if (e.key === "Escape") { e.preventDefault(); close(false); return; }
        if (e.key === "Tab") {
          const order = [closeBtn, cancelBtn, okBtn];
          const i = order.indexOf(document.activeElement);
          e.preventDefault();
          const next = e.shiftKey
            ? (i <= 0 ? order.length - 1 : i - 1)
            : (i === order.length - 1 ? 0 : i + 1);
          order[next].focus();
        }
      }
      backdrop.addEventListener("click", (e) => { if (e.target === backdrop) close(false); });
      closeBtn.addEventListener("click", () => close(false));
      cancelBtn.addEventListener("click", () => close(false));
      okBtn.addEventListener("click", () => close(true));
      document.addEventListener("keydown", onKey, true);
      okBtn.focus();
    });
  }

  function statusClass(status) {
    return "st-" + String(status || "").replace(/\s+/g, "");
  }

  function sevBadge(sev) {
    return `<span class="badge sev-${sev}">${I18N.tOr("sev." + sev, sev)}</span>`;
  }
  function statusBadge(status) {
    const label = I18N.tOr("status." + String(status || "").replace(/\s+/g, ""), status) || "";
    return `<span class="badge ${statusClass(status)}">${NS.esc(label)}</span>`;
  }

  function fmtDate(iso) {
    if (!iso) return "—";
    const d = new Date(iso);
    if (isNaN(d)) return "—";
    return d.toLocaleDateString(I18N.lang === "ta" ? "ta-IN" : "en-IN", {
      year: "numeric", month: "short", day: "numeric",
    });
  }
  function fmtDateTime(iso) {
    if (!iso) return "—";
    const d = new Date(iso);
    if (isNaN(d)) return "—";
    return d.toLocaleString(I18N.lang === "ta" ? "ta-IN" : "en-IN", {
      year: "numeric", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit",
    });
  }

  function esc(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  /* Backend enum texts (detected issue, AI label) are stored on the complaint
     record, so old rows cannot carry a code. Deriving the key from the value
     keeps them translatable while tOr() still shows the stored text whenever a
     value is unknown — never a raw dictionary key. */
  function slug(text) {
    return String(text == null ? "" : text)
      .trim().toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "");
  }
  function issueLabel(text) {
    if (!text) return "";
    return I18N.tOr("issue." + slug(text), text);
  }
  function aiLabel(text) {
    if (!text) return "";
    return I18N.tOr("ai.label." + slug(text), text);
  }
  /* The reason belongs to the detected issue, not to the sentence itself. */
  function reasonLabel(issueText, reasonText) {
    return I18N.tOr("ai.reason." + slug(issueText), reasonText || "");
  }

  /* The authority suggestion is frozen on the complaint record, so the old
     English suffix has to be recognised in the text itself. Everything before
     it is department naming — record data that stays exactly as written. */
  function authorityLabel(text) {
    const s = String(text == null ? "" : text);
    const base = s.replace(/\s*\(Demo Routing\)\s*$/, "");
    if (base === s) return s;
    return base + " " + I18N.tOr("routing.demo_suffix", "(Demo Routing)");
  }
  /* Seed sample remarks are our own sentences, so they can be translated.
     Anything an authority typed is a record and is shown as entered. */
  function remarkLabel(text) {
    if (!text) return "";
    return I18N.tOr("seed." + slug(text), text);
  }

  /* Every message the backend produced for this page, rendered in the
     current language. Keys are the same stable codes on every page. */
  function flashFromQuery() {
    const q = new URLSearchParams(location.search);
    const msg = q.get("msg");
    if (msg) {
      const text = I18N.tOr("auth.msg." + msg, I18N.tOr("state." + msg, msg));
      toast(text, msg === "registered" || msg === "complaint_registered" ? "success" : "info");
    }
    if (q.get("signedout") === "1") toast(I18N.t("account.signed_out"), "info");
    // The login page shows its own inline notice, so it keeps the marker.
    const onAuthPage = global.Auth && Auth.AUTH_PAGES.indexOf(currentPage()) !== -1;
    const denied = !onAuthPage && global.Auth ? Auth.takeDenied() : null;
    if (denied) toast(I18N.t("err.insufficient_role"), "error", 6000);
  }

  /* The browser tab is part of the interface, so it switches language too. */
  function applyDocTitle() {
    const key = document.body && document.body.dataset.pageTitle;
    if (key) document.title = I18N.t(key);
  }

  /* The bar's content width depends on the rendered labels and on the Tamil web
     font, so the scroll affordances are re-checked after every relayout rather
     than guessed from a fixed link count. */
  function refreshChrome() {
    if (syncNavArrows) syncNavArrows();
    else measureHeader();
  }

  function init() {
    renderHeader();
    renderFooter();
    I18N.apply();
    applyDocTitle();
    refreshChrome();
    window.addEventListener("resize", refreshChrome);
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(refreshChrome);
    document.addEventListener("ns:langchange", () => {
      renderHeader();
      I18N.apply();
      applyDocTitle();
      refreshChrome();
      document.dispatchEvent(new CustomEvent("ns:rerender"));
    });
    flashFromQuery();
  }

  global.NS = {
    toast, confirm: confirmDialog, sevBadge, statusBadge, statusClass,
    fmtDate, fmtDateTime, esc, init, currentPage, signOut,
    renderHeader, flashFromQuery,
    slug, issueLabel, aiLabel, reasonLabel, authorityLabel, remarkLabel,
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})(window);
