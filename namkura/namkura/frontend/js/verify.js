/* Namma Kural — email confirmation.
   The link in the confirmation mail carries the code; this page posts it to
   /api/auth/verify. The code is only ever hashed server-side. */
(function () {
  const $ = (id) => document.getElementById(id);

  function alertBox(msg, kind) {
    const box = $("verifyAlert");
    box.className = "alert " + (kind === "error" ? "alert-error" : "alert-success");
    box.textContent = msg;
    box.classList.remove("hidden");
  }

  async function confirmCode(token) {
    const btn = $("verifyBtn");
    btn.disabled = true;
    btn.innerHTML = `<span class="spinner"></span> ${I18N.t("verify.doing")}`;
    try {
      await API.verify(token);
      $("token").disabled = true;
      btn.classList.add("hidden");
      alertBox(I18N.t("verify.done"), "success");
    } catch (err) {
      alertBox(err.message || I18N.t("err.invalid_verification_token"), "error");
    } finally {
      btn.disabled = false;
      btn.textContent = I18N.t("verify.btn");
    }
  }

  function init() {
    const token = new URLSearchParams(location.search).get("token");
    if (token) {
      // The link is the user action — confirming it does not need a second
      // click, and no code is ever stored.
      $("token").value = token;
      confirmCode(token);
      return;
    }
    alertBox(I18N.t("verify.no_token"), "error");
    $("verifyBtn").addEventListener("click", () => {
      const code = $("token").value.trim();
      if (code) confirmCode(code);
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
