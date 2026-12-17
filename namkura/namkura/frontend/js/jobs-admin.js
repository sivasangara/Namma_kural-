(function () {
  const $ = (id) => document.getElementById(id);
  const escape = (value) => NS.esc(String(value == null ? "" : value));
  const areas = (value) => value.split(",").map((item) => item.trim()).filter(Boolean);

  function renderProfiles(profiles) {
    $("jobProfiles").innerHTML = profiles.length
      ? profiles.map((profile) => `<article class="list-item">
          <div class="row1"><strong>${escape(profile.display_name)}</strong>
            <span class="badge ${profile.is_verified ? "badge-green" : "badge-grey"}">${escape(profile.is_verified ? I18N.t("jobs.verified") : I18N.t("jobs.pending"))}</span></div>
          <p class="small">${escape(profile.email || profile.mobile || "")}</p>
          <p><strong>${escape(I18N.t("jobs.preferred_areas"))}:</strong> ${escape(profile.preferred_areas.join(", "))}</p>
          <p><strong>${escape(I18N.t("jobs.skills"))}:</strong> ${escape(profile.skills)}</p>
          ${profile.education ? `<p>${escape(I18N.t("jobs.education"))}: ${escape(profile.education)}</p>` : ""}
          ${profile.experience ? `<p>${escape(I18N.t("jobs.experience"))}: ${escape(profile.experience)}</p>` : ""}
          ${!profile.is_verified ? `<button class="btn btn-outline btn-sm" type="button" data-verify="${profile.id}">${escape(I18N.t("jobs.verify_profile"))}</button>` : ""}
        </article>`).join("")
      : `<p class="small muted">${escape(I18N.t("jobs.no_profiles"))}</p>`;
    $("jobProfiles").querySelectorAll("[data-verify]").forEach((button) =>
      button.addEventListener("click", () => verifyProfile(Number(button.dataset.verify))));
  }

  async function loadProfiles() {
    try {
      renderProfiles(await API.adminJobProfiles());
    } catch (error) {
      $("jobsAdminStatus").textContent = error.message;
    }
  }

  async function verifyProfile(id) {
    try {
      await API.adminVerifyJobProfile(id);
      $("jobsAdminStatus").textContent = I18N.t("jobs.profile_verified");
      await loadProfiles();
    } catch (error) {
      $("jobsAdminStatus").textContent = error.message;
    }
  }

  async function publish(event) {
    event.preventDefault();
    const payload = {
      title: $("jobTitle").value.trim(),
      organisation: $("jobOrganisation").value.trim(),
      description: $("jobDescription").value.trim(),
      employment_type: $("jobEmploymentType").value,
      work_mode: $("jobWorkMode").value,
      locality: $("jobLocality").value.trim(),
      areas: areas($("jobAreas").value),
      salary_min: $("jobSalaryMin").value ? Number($("jobSalaryMin").value) : null,
      salary_max: $("jobSalaryMax").value ? Number($("jobSalaryMax").value) : null,
      application_url: $("jobApplicationUrl").value.trim() || null,
      application_contact: $("jobApplicationContact").value.trim() || null,
      closing_date: $("jobClosingDate").value ? new Date(`${$("jobClosingDate").value}T23:59:59Z`).toISOString() : null,
    };
    if (!payload.areas.length || (!payload.application_url && !payload.application_contact)) {
      $("jobsAdminStatus").textContent = I18N.t("jobs.publish_validation");
      return;
    }
    try {
      await API.adminCreateJob(payload);
      $("jobPublishForm").reset();
      $("jobsAdminStatus").textContent = I18N.t("jobs.published");
    } catch (error) {
      $("jobsAdminStatus").textContent = error.message;
    }
  }

  $("jobPublishForm").addEventListener("submit", publish);
  loadProfiles();
})();
