/* NammaSolution — admin session helpers.

The authority pages (Authority Dashboard, Analytics, Admin configuration)
require an admin login. The same signed token is enforced by the backend on
the admin/analytics APIs, so the gate cannot be bypassed by calling the API
directly — without a valid login every protected request returns 401 and the
user is sent back to the login page. */
(function (global) {
  const TOKEN_KEY = "ns_admin_token";
  const EXP_KEY = "ns_admin_exp";
  const ADMIN_PAGES = ["dashboard.html", "analytics.html", "admin.html"];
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

  function setSession(token, expiresAt) {
    setItem(TOKEN_KEY, token);
    setItem(EXP_KEY, String(expiresAt || 0));
  }

  function clear() {
    removeItem(TOKEN_KEY);
    removeItem(EXP_KEY);
  }

  function isAdminPage(page) {
    return ADMIN_PAGES.indexOf(page || currentPage()) !== -1;
  }

  function loginUrl(next) {
    return LOGIN_PAGE + "?next=" + encodeURIComponent(next || currentPage());
  }

  /* Redirect to the login page unless an admin session is present. */
  function requireAdmin() {
    if (isLoggedIn()) return true;
    location.replace(loginUrl());
    return false;
  }

  global.Auth = {
    ADMIN_PAGES,
    LOGIN_PAGE,
    currentPage,
    getToken,
    isLoggedIn,
    setSession,
    logout: clear,
    isAdminPage,
    loginUrl,
    requireAdmin,
  };
})(window);
