/* Namma Kural — password recovery.

   Two steps on one page: ask for a reset code, then use it. The backend never
   returns the code over HTTP and answers unknown identifiers identically, so
   this page cannot tell (or show) whether an account exists. */
(function () {
  const $ = (id) => document.getElementById(id);

  function alertBox(msg, kind) {
    const box = $("resetAlert");
    box.className = "alert " + (kind === "error" ? "alert-error" : "alert-success");
    box.textContent = msg;
    box.classList.remove("hidden");
  }

  function showStep(showReset) {
    $("requestForm").classList.toggle("hidden", showReset);
    $("resetForm").classList.toggle("hidden", !showReset);
    $("showReset").classList.toggle("hidden", showReset);
    if (showReset) $("token").focus();
  }

  function setBusy(btn, busy, label) {
    btn.disabled = busy;
    btn.innerHTML = busy
      ? `<span class="spinner"></span> ${I18N.t("common.saving")}`
      : I18N.t(label);
  }

  function init() {
    const urlToken = new URLSearchParams(location.search).get("token");
    if (urlToken) {
      $("token").value = urlToken;
      showStep(true);
    }

    $("showReset").addEventListener("click", (e) => {
      e.preventDefault();
      showStep(true);
    });
    $("backToRequest").addEventListener("click", (e) => {
      e.preventDefault();
      $("resetAlert").classList.add("hidden");
      showStep(false);
    });

    document.querySelectorAll(".pw-toggle").forEach((btn) =>
      btn.addEventListener("click", () => {
        const input = $(btn.dataset.target);
        const show = input.type === "password";
        input.type = show ? "text" : "password";
        btn.textContent = I18N.t(show ? "register.hide" : "register.show");
      })
    );

    $("requestForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const btn = $("requestBtn");
      const identifier = $("identifier").value.trim();
      if (!identifier) {
        alertBox(I18N.t("err.identifier_required"), "error");
        return;
      }
      setBusy(btn, true, "reset.request");
      try {
        const res = await API.forgotPassword({ identifier });
        // Say what actually happened: requested, and whether an email left.
        const minutes = res.expires_in_minutes;
        const base = minutes
          ? I18N.tf("reset.requested", { minutes })
          : I18N.t("reset.requested_plain");
        const mail =
          res.email_delivery === "sent"
            ? ""
            : res.email_delivery
            ? " " + I18N.t("reset.mail_unavailable")
            : "";
        alertBox(base + mail, "success");
      } catch (err) {
        alertBox(err.message || I18N.t("err.unknown"), "error");
      } finally {
        setBusy(btn, false, "reset.request");
      }
    });

    $("resetForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const btn = $("resetBtn");
      const payload = {
        token: $("token").value.trim(),
        new_password: $("newPw").value,
        confirm_password: $("confirmPw").value,
      };
      if (!payload.token) {
        alertBox(I18N.t("err.token_required"), "error");
        return;
      }
      if (payload.new_password !== payload.confirm_password) {
        alertBox(I18N.t("err.passwords_do_not_match"), "error");
        return;
      }
      setBusy(btn, true, "reset.btn");
      try {
        await API.resetPassword(payload);
        $("resetForm").classList.add("hidden");
        $("showReset").classList.add("hidden");
        alertBox(I18N.t("reset.done"), "success");
      } catch (err) {
        alertBox(err.message || I18N.t("err.invalid_reset_token"), "error");
      } finally {
        setBusy(btn, false, "reset.btn");
      }
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
