/* Namma Kural — citizen registration.
   The role a new account gets is decided by the backend (always `citizen`);
   this page never sends one. Privileged roles are assigned by an
   administrator on the admin page. */
(function () {
  const $ = (id) => document.getElementById(id);

  function boxError(msg) {
    const box = $("registerError");
    box.textContent = msg;
    box.classList.remove("hidden");
    $("registerDone").classList.add("hidden");
  }

  function clearError() {
    $("registerError").classList.add("hidden");
  }

  /* Cheap pre-flight so an obviously broken form never hits the network.
     The backend re-checks everything — this is not a trust boundary. */
  function clientCheck(payload) {
    if (!payload.display_name || payload.display_name.trim().length < 2) {
      return I18N.t("err.display_name_required");
    }
    if (!payload.email && !payload.mobile) return I18N.t("err.email_or_mobile_required");
    if (payload.password !== payload.confirm_password) return I18N.t("err.passwords_do_not_match");
    if (payload.password.length < 10) return I18N.t("err.password_too_short");
    if (!payload.consent_terms) return I18N.t("err.consent_required");
    return null;
  }

  function init() {
    // Signed in already: an account page is the honest destination.
    if (Auth.isLoggedIn()) {
      location.replace("account.html");
      return;
    }

    document.querySelectorAll(".pw-toggle").forEach((btn) =>
      btn.addEventListener("click", () => {
        const input = $(btn.dataset.target);
        const show = input.type === "password";
        input.type = show ? "text" : "password";
        btn.textContent = I18N.t(show ? "register.hide" : "register.show");
      })
    );

    // Default the form to the language the visitor is reading in.
    $("language").value = I18N.lang;
    $("language").addEventListener("change", (e) => I18N.setLang(e.target.value));

    $("registerForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      clearError();
      const payload = {
        display_name: $("name").value.trim(),
        email: $("email").value.trim() || null,
        mobile: $("mobile").value.trim() || null,
        password: $("password").value,
        confirm_password: $("confirm").value,
        preferred_language: $("language").value,
        consent_terms: $("consent").checked,
      };

      const problem = clientCheck(payload);
      if (problem) {
        boxError(problem);
        return;
      }

      const btn = $("registerBtn");
      btn.disabled = true;
      btn.innerHTML = `<span class="spinner"></span> ${I18N.t("register.creating")}`;
      try {
        const res = await API.register(payload);
        $("registerForm").classList.add("hidden");
        const done = $("registerDone");
        let text = I18N.t("auth.msg.registered");
        // Report mail delivery exactly as the server said — no fake "check
        // your inbox" when nothing was sent.
        if (res.email_delivery === "sent") text += " " + I18N.t("register.verified_sent");
        else if (res.email_delivery === "disabled") text += " " + I18N.t("register.verify_unavailable");
        else if (res.email_delivery === "failed") text += " " + I18N.t("register.verify_unavailable");
        done.textContent = text;
        done.classList.remove("hidden");
        done.insertAdjacentHTML(
          "beforeend",
          `<p style="margin-top:10px"><a class="btn btn-primary btn-sm" href="login.html">${I18N.t(
            "register.signin"
          )}</a></p>`
        );
        done.scrollIntoView({ behavior: "smooth", block: "center" });
      } catch (err) {
        boxError(err.message || I18N.t("err.unknown"));
        btn.disabled = false;
        btn.textContent = I18N.t("register.btn");
      }
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
