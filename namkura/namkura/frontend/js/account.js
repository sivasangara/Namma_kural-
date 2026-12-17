/* Namma Kural — "My account": identity as the server reports it, language
   preference, password change, this account's complaints, and sign out.

   Nothing here is a permission decision — the API re-checks the session and the
   role on every call, so a hand-edited browser copy changes nothing. */
(function () {
  const $ = (id) => document.getElementById(id);

  function renderDetails(a) {
    const box = $("accountDetails");
    if (!a) {
      $("accountState").textContent = I18N.t("err.login_required");
      return;
    }
    $("accountState").classList.add("hidden");
    const dash = (v) => v || I18N.t("common.not_available");
    const verify = a.is_verified
      ? `<span class="badge st-Resolved">${NS.esc(I18N.t("account.verified"))}</span>`
      : `<span class="badge sev-Medium">${NS.esc(I18N.t("account.unverified"))}</span>`;
    box.innerHTML = `
      <div class="k" data-i18n="account.hello">${NS.esc(I18N.t("account.hello"))}</div>
      <div class="v">${NS.esc(a.display_name)}</div>
      <div class="k" data-i18n="account.role">${NS.esc(I18N.t("account.role"))}</div>
      <div class="v">${NS.esc(I18N.t("role." + a.role))}</div>
      <div class="k" data-i18n="account.email">${NS.esc(I18N.t("account.email"))}</div>
      <div class="v">${NS.esc(dash(a.email))} ${a.email ? verify : ""}</div>
      <div class="k" data-i18n="account.mobile">${NS.esc(I18N.t("account.mobile"))}</div>
      <div class="v">${NS.esc(dash(a.mobile))}</div>
      <div class="k" data-i18n="nav.section.staff">${NS.esc(I18N.t("nav.section.staff"))}</div>
      <div class="v">${
        Auth.STAFF_ROLES.indexOf(a.role) !== -1
          ? `<a href="dashboard.html">${NS.esc(I18N.t("nav.dashboard"))}</a>`
          : NS.esc(I18N.t("common.none"))
      }</div>`;
    box.classList.remove("hidden");
    $("language").value = a.preferred_language || "en";
  }

  async function loadAccount() {
    try {
      const res = await API.me();
      Auth.setAccount(res.account);
      renderDetails(res.account);
      renderNotify(res.account);
      if (res.account.preferred_language && I18N.lang !== res.account.preferred_language) {
        // The account's saved language wins over an older browser choice.
        I18N.setLang(res.account.preferred_language);
      }
    } catch (err) {
      $("accountState").textContent = err.message || I18N.t("state.error.text");
    }
  }

  function renderComplaints(rows) {
    const state = $("mineState");
    const table = $("mineTable");
    if (!rows.length) {
      table.classList.add("hidden");
      state.innerHTML = `<div class="alert alert-info">${NS.esc(I18N.t("account.nocomplaints"))}</div>`;
      return;
    }
    state.innerHTML = "";
    table.classList.remove("hidden");
    table.innerHTML = `
      <table>
        <thead><tr>
          <th>${NS.esc(I18N.t("tbl.id"))}</th>
          <th>${NS.esc(I18N.t("tbl.date"))}</th>
          <th>${NS.esc(I18N.t("tbl.cat"))}</th>
          <th>${NS.esc(I18N.t("tbl.problem"))}</th>
          <th>${NS.esc(I18N.t("tbl.sev"))}</th>
          <th>${NS.esc(I18N.t("tbl.status"))}</th>
          <th>${NS.esc(I18N.t("tbl.actions"))}</th>
        </tr></thead>
        <tbody>
          ${rows
            .map(
              (c) => `<tr>
            <td><strong>${NS.esc(c.complaint_code)}</strong>${
                c.is_demo
                  ? ` <span class="tag-demo">${NS.esc(I18N.t("common.demo"))}</span>`
                  : ""
              }</td>
            <td>${NS.esc(NS.fmtDate(c.created_at))}</td>
            <td>${NS.esc(I18N.tOr("cat." + c.category, c.category))}</td>
            <td>${NS.esc(c.ai_detected_issue ? NS.issueLabel(c.ai_detected_issue) : c.description || "—")}</td>
            <td>${NS.sevBadge(c.severity)}</td>
            <td>${NS.statusBadge(c.status)}</td>
            <td><a class="btn btn-outline btn-sm" href="track.html?id=${encodeURIComponent(
              c.complaint_code
            )}">${NS.esc(I18N.t("act.view"))}</a></td>
          </tr>`
            )
            .join("")}
        </tbody>
      </table>`;
  }

  async function loadComplaints() {
    const state = $("mineState");
    state.innerHTML = `<div class="muted small">${NS.esc(I18N.t("state.loading"))}</div>`;
    try {
      renderComplaints(await API.myComplaints());
    } catch (err) {
      state.innerHTML = `<div class="alert alert-error">${NS.esc(
        err.message || I18N.t("state.error.text")
      )}</div>`;
    }
  }

  /* --------------------------- notification consent --------------------------- */
  /* These checkboxes change what the server is allowed to send to THIS account.
     The provider line below is the server's own configuration state, so the
     page can say "not configured" instead of implying a message went out. */
  let providers = null;

  function renderProviders() {
    const box = $("notifyProviders");
    if (!providers) {
      box.textContent = I18N.t("state.loading");
      return;
    }
    if (!providers.enabled) {
      box.textContent = I18N.t("account.notify_disabled");
      return;
    }
    const part = (k) =>
      I18N.tf("account.notify_part", {
        channel: I18N.t(k === "email" ? "account.notify_channel_email" : "account.notify_channel_sms"),
        state: providers[k] === "configured"
          ? I18N.t("account.notify_ready")
          : I18N.t("account.notify_not_ready"),
      });
    // The two channel states come from the server; the sentence that keeps them
    // honest is from the page dictionary, so nothing here is English-only.
    box.textContent = `${part("email")} · ${part("sms")} · ${I18N.t("account.notify_note")}`;
  }

  function renderNotify(a) {
    if (!a) return;
    $("notifyEmail").checked = !!a.notify_email;
    $("notifySms").checked = !!a.sms_consent_at;
    $("notifyEmailAddr").textContent = a.email || I18N.t("common.not_available");
    $("notifySmsAddr").textContent = a.mobile || I18N.t("common.not_available");
    $("notifySmsStamp").textContent = a.sms_consent_at
      ? " · " + I18N.tf("account.notify_sms_since", { when: NS.fmtDateTime(a.sms_consent_at) })
      : "";
    $("notifyEmail").disabled = !a.email;
    $("notifySms").disabled = !a.mobile;
    renderProviders();
  }

  async function loadProviders() {
    try {
      const h = await API.health();
      providers = h.notifications || null;
    } catch (e) {
      providers = null;
    }
    renderProviders();
  }

  async function saveNotify() {
    const btn = $("saveNotify");
    const msg = $("notifyMsg");
    const payload = {
      notify_email: $("notifyEmail").checked,
      sms_consent: $("notifySms").checked,
    };
    if (payload.sms_consent) {
      const ok = await NS.confirm({
        title: I18N.t("account.notify_sms"),
        message: I18N.t("account.notify_sms_confirm"),
        confirmText: I18N.t("account.notify_confirm"),
      });
      if (!ok) {
        // Nothing was saved, so the switch must not stay in the position the
        // user just moved it to — repaint it from the account as stored.
        renderNotify(Auth.account());
        msg.textContent = "";
        return;
      }
    }
    btn.disabled = true;
    msg.textContent = I18N.t("common.saving");
    try {
      const res = await API.updateMe(payload);
      Auth.setAccount(res.account);
      renderNotify(res.account);
      msg.textContent = I18N.t("account.notify_saved");
    } catch (err) {
      renderNotify(Auth.account());
      msg.textContent = err.message || I18N.t("state.something_wrong");
    } finally {
      btn.disabled = false;
    }
  }

  function pwAlert(msg, kind) {
    const box = $("pwAlert");
    box.className = "alert " + (kind === "error" ? "alert-error" : "alert-success");
    box.textContent = msg;
    box.classList.remove("hidden");
  }

  async function saveLanguage() {
    const btn = $("saveLang");
    const msg = $("langMsg");
    btn.disabled = true;
    msg.textContent = I18N.t("common.saving");
    try {
      const res = await API.updateMe({ preferred_language: $("language").value });
      Auth.setAccount(res.account);
      msg.textContent = I18N.t("account.saved");
      I18N.setLang(res.account.preferred_language);
    } catch (err) {
      msg.textContent = err.message || I18N.t("state.something_wrong");
    } finally {
      btn.disabled = false;
    }
  }

  function init() {
    loadAccount();
    loadComplaints();
    loadProviders();
    document.addEventListener("ns:rerender", () => {
      renderDetails(Auth.account());
      renderNotify(Auth.account());
      renderProviders();
      loadComplaints();
    });

    $("saveLang").addEventListener("click", saveLanguage);
    $("saveNotify").addEventListener("click", saveNotify);
    $("language").addEventListener("change", (e) => I18N.setLang(e.target.value));
    $("signout").addEventListener("click", (e) => {
      const btn = e.currentTarget;
      btn.disabled = true;
      btn.textContent = I18N.t("account.signing_out");
      NS.signOut();
    });

    document.querySelectorAll(".pw-toggle").forEach((btn) =>
      btn.addEventListener("click", () => {
        const input = $(btn.dataset.target);
        const show = input.type === "password";
        input.type = show ? "text" : "password";
        btn.textContent = I18N.t(show ? "register.hide" : "register.show");
      })
    );

    $("pwForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const btn = $("pwBtn");
      const payload = {
        current_password: $("currentPw").value,
        new_password: $("newPw").value,
        confirm_password: $("confirmPw").value,
      };
      if (payload.new_password !== payload.confirm_password) {
        pwAlert(I18N.t("err.passwords_do_not_match"), "error");
        return;
      }
      btn.disabled = true;
      btn.innerHTML = `<span class="spinner"></span> ${I18N.t("common.saving")}`;
      try {
        await API.changePassword(payload);
        // The server rotated the session on success, so this device must sign
        // in again — say so instead of pretending the user stays logged in.
        Auth.clearSession();
        $("pwForm").reset();
        location.href = "login.html?msg=password_changed";
      } catch (err) {
        pwAlert(err.message || I18N.t("state.something_wrong"), "error");
        btn.disabled = false;
        btn.textContent = I18N.t("account.save_password");
      }
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
