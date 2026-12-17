/* Namma Kural — login controller.
   Exchanges an identifier + password for a session token (backend
   /api/auth/login) and stores what the server says about the account.
   The role comes from the server, never from this page. */
(function () {
  const $ = (id) => document.getElementById(id);

  /* Only ever return to a page this app knows about, so `?next=` cannot be
     used to bounce a signed-in user somewhere else. */
  function nextPage() {
    const next = new URLSearchParams(location.search).get("next");
    const known = [
      "dashboard.html",
      "volunteer-dashboard.html",
      "analytics.html",
      "admin.html",
      "account.html",
      "priorities.html",
      "report.html",
      "track.html",
      "map.html",
    ];
    return next && known.indexOf(next) !== -1 ? next : null;
  }

  function showError(msg) {
    const box = $("loginError");
    box.textContent = msg;
    box.classList.remove("hidden");
    box.focus && box.focus();
  }

  function init() {
    // Already signed in: go straight where this account is allowed to work.
    if (Auth.isLoggedIn()) {
      location.replace(Auth.landingForRole(nextPage()));
      return;
    }

    // Arriving here after a blocked page is an access-denied state, not a
    // failed password — say so precisely.
    const denied = Auth.takeDenied();
    if (denied) showError(I18N.t("err.insufficient_role"));

    $("togglePw").addEventListener("click", () => {
      const input = $("password");
      const show = input.type === "password";
      input.type = show ? "text" : "password";
      $("togglePw").textContent = I18N.t(show ? "register.hide" : "register.show");
    });

    $("loginForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const box = $("loginError");
      const btn = $("loginBtn");
      box.classList.add("hidden");
      btn.disabled = true;
      btn.innerHTML = `<span class="spinner"></span> ${I18N.t("login.signing")}`;
      try {
        // Trim so accidental spaces (mobile keyboard, copy-paste) cannot
        // reject the correct credentials.
        const res = await API.login({
          identifier: $("identifier").value.trim(),
          password: $("password").value,
          remember: $("remember").checked,
        });
        Auth.setSession(res.token, res.expires_at, res.account);
        // The account's saved language takes over from here on.
        if (res.account && res.account.preferred_language && I18N.lang !== res.account.preferred_language) {
          I18N.setLang(res.account.preferred_language);
        }
        location.replace(Auth.landingForRole(nextPage()));
      } catch (err) {
        showError(err.message || I18N.t("err.invalid_credentials"));
        $("password").value = "";
        btn.disabled = false;
        btn.textContent = I18N.t("login.btn");
        $("password").focus();
      }
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
