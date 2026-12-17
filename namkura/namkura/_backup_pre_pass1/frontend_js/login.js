/* NammaSolution — admin login page controller.
   Exchanges the admin password for a signed token (backend /api/auth/login)
   and stores it for the authority pages. */
(function () {
  const $ = (id) => document.getElementById(id);

  /* Only allow redirects to the protected authority pages. */
  function nextPage() {
    const next = new URLSearchParams(location.search).get("next");
    return next && Auth.ADMIN_PAGES.indexOf(next) !== -1 ? next : "dashboard.html";
  }

  function showError(msg) {
    const box = $("loginError");
    box.textContent = msg;
    box.classList.remove("hidden");
  }

  function init() {
    // Already signed in: go straight to the requested page.
    if (Auth.isLoggedIn()) {
      location.replace(nextPage());
      return;
    }

    $("loginForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const btn = $("loginBtn");
      const box = $("loginError");
      box.classList.add("hidden");
      btn.disabled = true;
      btn.innerHTML = `<span class="spinner"></span> ${I18N.t("login.btn")}`;
      try {
        // Trim the input so accidental spaces (mobile keyboard, copy-paste)
        // cannot reject the correct password.
        const res = await API.login($("password").value.trim());
        Auth.setSession(res.token, res.expires_at);
        location.replace(nextPage());
      } catch (err) {
        let msg;
        if (err.status === 401) {
          msg = I18N.t("login.error");
        } else if (err.status === 404) {
          // The backend is running an old version without /api/auth/login.
          msg = I18N.t("login.noservice");
        } else {
          msg = err.message || I18N.t("login.error");
        }
        showError(msg);
        $("password").value = "";
        btn.disabled = false;
        btn.textContent = I18N.t("login.btn");
      }
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
