/* Namma Kural — account session helpers.

The authority pages (Authority Dashboard, Analytics, Admin configuration) and
"My account" require a signed-in account. The same signed token is enforced by
the backend on every protected API, so the gate cannot be bypassed by calling
the API directly, by editing browser storage, or by choosing a role during
registration — the server decides the role and returns 401/403 without it.

The browser only ever caches what the server said about the account
(id, name, role, language). Passwords and tokens are never stored here. */
(function (global) {
  const TOKEN_KEY = "ns_admin_token";
  const EXP_KEY = "ns_admin_exp";
  const ACCOUNT_KEY = "ns_account";
  const DENIED_KEY = "ns_access_denied";

  /* Pages and the minimum role each one needs. `admin` satisfies `staff`,
     and `staff` roles are assigned by an administrator, never by signup. */
  const STAFF_ROLES = ["gov_staff", "project_manager", "admin"];
  const PAGE_ROLES = {
    "dashboard.html": STAFF_ROLES,
    "analytics.html": STAFF_ROLES,
    "deadlines.html": STAFF_ROLES,
    "jobs-admin.html": STAFF_ROLES,
    "admin.html": ["admin"],
    "volunteer-dashboard.html": ["volunteer"],
  };
  const ACCOUNT_PAGES = ["account.html", "my-activity.html", "respond.html", "volunteer.html", "priorities.html"];
  const AUTH_PAGES = ["login.html", "register.html", "reset.html", "verify.html"];
  const ADMIN_PAGES = ["dashboard.html", "analytics.html", "deadlines.html", "admin.html"];
  const LOGIN_PAGE = "login.html";

  function currentPage() {
    const p = location.pathname.split("/").pop();
    return p && p.length ? p : "index.html";
  }

  /* Storage that degrades gracefully: localStorage → sessionStorage → memory.
     Some browsers (private mode, blocked site data) throw on localStorage;
     without a fallback the session would silently vanish and the authority
     pages would bounce back to the login page right after a correct login. */
  const memoryStore = {};

  function storage() {
    for (const s of [window.localStorage, window.sessionStorage]) {
      try {
        const k = "__ns_probe__";
        s.setItem(k, "1");
        s.removeItem(k);
        return s;
      } catch (e) {
        /* try the next candidate */
      }
    }
    return null;
  }

  function getItem(key) {
    const s = storage();
    if (s) {
      try {
        const v = s.getItem(key);
        if (v !== null) return v;
      } catch (e) {}
    }
    return Object.prototype.hasOwnProperty.call(memoryStore, key)
      ? memoryStore[key]
      : null;
  }

  function setItem(key, value) {
    const s = storage();
    if (s) {
      try {
        s.setItem(key, value);
        return;
      } catch (e) {}
    }
    memoryStore[key] = value;
  }

  function removeItem(key) {
    const s = storage();
    if (s) {
      try {
        s.removeItem(key);
      } catch (e) {}
    }
    delete memoryStore[key];
  }

  function getToken() {
    const token = getItem(TOKEN_KEY);
    if (!token) return null;
    const exp = parseInt(getItem(EXP_KEY) || "0", 10);
    if (exp && Math.floor(Date.now() / 1000) > exp) {
      clear(); // expired locally — treat as logged out
      return null;
    }
    return token;
  }

  function isLoggedIn() {
    return !!getToken();
  }

  function setSession(token, expiresAt, account) {
    setItem(TOKEN_KEY, token);
    setItem(EXP_KEY, String(expiresAt || 0));
    if (account) setAccount(account);
  }

  function setAccount(account) {
    if (!account) {
      removeItem(ACCOUNT_KEY);
      return;
    }
    // Only the fields the backend already treats as public are cached.
    setItem(
      ACCOUNT_KEY,
      JSON.stringify({
        id: account.id,
        display_name: account.display_name,
        role: account.role,
        preferred_language: account.preferred_language,
        is_verified: !!account.is_verified,
        email: account.email || null,
        mobile: account.mobile || null,
        username: account.username || null,
        // The account's own messaging consent, so the account page paints the
        // switches correctly before /me answers.
        notify_email: !!account.notify_email,
        sms_consent_at: account.sms_consent_at || null,
      })
    );
  }

  function account() {
    const raw = getItem(ACCOUNT_KEY);
    if (!raw) return null;
    try {
      return JSON.parse(raw);
    } catch (e) {
      return null;
    }
  }

  function role() {
    const a = account();
    return a && a.role ? a.role : null;
  }

  function isStaff() {
    return STAFF_ROLES.indexOf(role()) !== -1 && isLoggedIn();
  }

  function isAdmin() {
    return role() === "admin" && isLoggedIn();
  }

  function clear() {
    removeItem(TOKEN_KEY);
    removeItem(EXP_KEY);
    removeItem(ACCOUNT_KEY);
  }

  function allowedFor(page) {
    const needed = PAGE_ROLES[page || currentPage()];
    if (!needed) return true;
    return needed.indexOf(role()) !== -1;
  }

  function isAdminPage(page) {
    return ADMIN_PAGES.indexOf(page || currentPage()) !== -1;
  }

  function loginUrl(next) {
    return LOGIN_PAGE + "?next=" + encodeURIComponent(next || currentPage());
  }

  /* Where a signed-in user belongs after login: an authority page for staff,
     their own dashboard for citizens and volunteers, unless the page asked for
     something else. */
  function landingForRole(requested) {
    const page = requested && (PAGE_ROLES[requested] || ACCOUNT_PAGES.indexOf(requested) !== -1)
      ? requested
      : null;
    if (page && allowedFor(page)) return page;
    if (isStaff()) return "dashboard.html";
    return role() === "volunteer" ? "volunteer-dashboard.html" : "my-activity.html";
  }

  function rememberDenied(page) {
    setItem(DENIED_KEY, JSON.stringify({ page: page || currentPage(), at: Date.now() }));
  }

  function takeDenied() {
    const raw = getItem(DENIED_KEY);
    if (!raw) return null;
    removeItem(DENIED_KEY);
    try {
      const info = JSON.parse(raw);
      // A stale marker from an earlier visit must not pop up on an unrelated page.
      if (!info || Date.now() - (info.at || 0) > 60000) return null;
      return info;
    } catch (e) {
      return null;
    }
  }

  /* Block a page that the current role may not see. Runs before the page
     script, from the HTML head, so nothing protected is ever rendered first. */
  function requirePage(page) {
    const target = page || currentPage();
    if (AUTH_PAGES.indexOf(target) !== -1) return true;
    if (!isLoggedIn()) {
      location.replace(loginUrl(target));
      return false;
    }
    if (!allowedFor(target)) {
      rememberDenied(target);
      location.replace(loginUrl(target));
      return false;
    }
    return true;
  }

  function requireAdmin() {
    return requirePage(currentPage());
  }

  function requireStaff() {
    return requirePage(currentPage());
  }

  function requireAccount() {
    if (!isLoggedIn()) {
      location.replace(loginUrl("account.html"));
      return false;
    }
    return true;
  }

  global.Auth = {
    STAFF_ROLES,
    PAGE_ROLES,
    ADMIN_PAGES,
    AUTH_PAGES,
    LOGIN_PAGE,
    currentPage,
    getToken,
    isLoggedIn,
    setSession,
    setAccount,
    account,
    role,
    isStaff,
    isAdmin,
    logout: clear,
    clearSession: clear,
    isAdminPage,
    allowedFor,
    loginUrl,
    landingForRole,
    rememberDenied,
    takeDenied,
    requirePage,
    requireAdmin,
    requireStaff,
    requireAccount,
  };
})(window);
