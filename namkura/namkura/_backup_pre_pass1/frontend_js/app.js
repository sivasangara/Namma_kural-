/* NammaSolution — shared app shell: header, nav, footer, toasts, helpers.
   Every page includes <div id="site-header"></div> and <div id="site-footer"></div>. */
(function (global) {
  const NAV = [
    { href: "index.html", key: "nav.home" },
    { href: "report.html", key: "nav.report" },
    { href: "track.html", key: "nav.track" },
    { href: "map.html", key: "nav.map" },
    { href: "dashboard.html", key: "nav.dashboard" },
    { href: "analytics.html", key: "nav.analytics" },
    { href: "admin.html", key: "nav.admin" },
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

  function renderHeader() {
    const host = document.getElementById("site-header");
    if (!host) return;
    const cur = currentPage();
    // On the authority pages, a signed-in admin also gets a Logout control.
    const showLogout = global.Auth && Auth.isLoggedIn() && Auth.isAdminPage(cur);
    host.innerHTML = `
      <header class="site-header">
        <div class="header-inner">
          <a class="brand" href="index.html">
            <img src="assets/logo.svg" alt="NammaSolution logo" />
            <span class="brand-text">
              <span class="brand-name">NammaSolution</span>
              <span class="brand-tag" data-i18n="brand.tagline">From Citizen Report to Local Solution</span>
            </span>
          </a>
          <button class="nav-toggle" id="navToggle" aria-label="Menu">☰</button>
          <nav class="main-nav" id="mainNav">
            ${NAV.map(
              (n) =>
                `<a href="${n.href}" data-i18n="${n.key}" class="${
                  cur === n.href ? "active" : ""
                }">${n.key}</a>`
            ).join("")}
            ${showLogout ? `<a href="#" id="logoutLink" data-i18n="nav.logout">Logout</a>` : ""}
            <div class="lang-switch" role="group" aria-label="Language">
              <button data-lang="en" class="${I18N.lang === "en" ? "active" : ""}">English</button>
              <button data-lang="ta" class="${I18N.lang === "ta" ? "active" : ""}">தமிழ்</button>
            </div>
          </nav>
        </div>
      </header>`;

    const toggle = document.getElementById("navToggle");
    const nav = document.getElementById("mainNav");
    toggle && toggle.addEventListener("click", () => nav.classList.toggle("open"));
    nav.querySelectorAll(".lang-switch button").forEach((b) =>
      b.addEventListener("click", () => I18N.setLang(b.dataset.lang))
    );

    const logout = document.getElementById("logoutLink");
    logout &&
      logout.addEventListener("click", (e) => {
        e.preventDefault();
        Auth.logout();
        location.href = "index.html";
      });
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
                <img src="assets/logo.svg" alt="" />
                <strong>NammaSolution</strong>
              </div>
              <p class="small" style="color:#9fb2cf;margin-top:10px;">
                Sholinganallur Pilot · Chennai, Tamil Nadu<br/>
                Greater Chennai Corporation — Zone XV (Sholinganallur)
              </p>
              <p class="small" style="color:#9fb2cf;">
                <span class="tag-proto">Prototype</span>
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
              <h4>NammaSolution</h4>
              <ul>
                <li><a href="report.html" data-i18n="nav.report">Report</a></li>
                <li><a href="track.html" data-i18n="nav.track">Track</a></li>
                <li><a href="map.html" data-i18n="nav.map">Map</a></li>
                <li><a href="dashboard.html" data-i18n="nav.dashboard">Dashboard</a></li>
              </ul>
            </div>
          </div>
          <div class="footer-bottom">
            <span>© 2026 NammaSolution — Prototype. <span data-i18n="footer.rights"></span></span>
            <span>Demo Routing · Suggested Authority only</span>
          </div>
        </div>
      </footer>`;
  }

  function toast(msg, type = "info", ms = 3600) {
    let root = document.getElementById("toast-root");
    if (!root) {
      root = document.createElement("div");
      root.id = "toast-root";
      document.body.appendChild(root);
    }
    const el = document.createElement("div");
    el.className = "toast " + (type || "");
    el.textContent = msg;
    root.appendChild(el);
    setTimeout(() => el.remove(), ms);
  }

  function statusClass(status) {
    return "st-" + String(status || "").replace(/\s+/g, "");
  }

  function sevBadge(sev) {
    return `<span class="badge sev-${sev}">${I18N.t("sev." + sev) || sev}</span>`;
  }
  function statusBadge(status) {
    return `<span class="badge ${statusClass(status)}">${status}</span>`;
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

  function init() {
    renderHeader();
    renderFooter();
    I18N.apply();
    document.addEventListener("ns:langchange", () => {
      I18N.apply();
      document.dispatchEvent(new CustomEvent("ns:rerender"));
    });
  }

  global.NS = {
    toast, sevBadge, statusBadge, statusClass,
    fmtDate, fmtDateTime, esc, init, currentPage,
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})(window);
