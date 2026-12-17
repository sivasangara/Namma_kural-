(function () {
  const $ = (id) => document.getElementById(id);
  let allAreas = [];

  function escape(value) {
    return NS.esc(String(value == null ? "" : value));
  }

  function statusText(profile) {
    return profile.is_verified
      ? I18N.t("jobs.profile_verified")
      : I18N.t("jobs.profile_pending");
  }

  function jobCard(job) {
    const salary = job.salary_min != null || job.salary_max != null
      ? `${job.salary_min != null ? "₹" + Number(job.salary_min).toLocaleString("en-IN") : "—"} – ${job.salary_max != null ? "₹" + Number(job.salary_max).toLocaleString("en-IN") : "—"}`
      : I18N.t("jobs.salary_not_given");
    const apply = job.application_url
      ? `<a class="btn btn-primary btn-sm" href="${escape(job.application_url)}" target="_blank" rel="noopener noreferrer">${escape(I18N.t("jobs.apply"))}</a>`
      : job.application_contact
        ? `<span class="small">${escape(I18N.t("jobs.contact"))}: ${escape(job.application_contact)}</span>`
        : "";
    return `<article class="card job-card">
      <div class="jobs-card-head"><h2>${escape(job.title)}</h2><span class="badge badge-green">${escape(I18N.t("jobs.verified"))}</span></div>
      <p><strong>${escape(job.organisation)}</strong> · ${escape(job.locality)}</p>
      <div class="job-meta"><span class="badge badge-info">${escape(job.employment_type)}</span><span class="badge badge-info">${escape(job.work_mode)}</span><span class="small">${escape(salary)}</span></div>
      <p class="job-description">${escape(job.description)}</p>
      <p class="job-areas"><strong>${escape(I18N.t("jobs.areas"))}:</strong> ${escape(job.areas.join(", "))}</p>
      ${job.closing_date ? `<p class="small muted">${escape(I18N.t("jobs.closing"))}: ${escape(NS.fmtDate(job.closing_date))}</p>` : ""}
      ${apply}
    </article>`;
  }

  async function loadJobs() {
    const params = {};
    ["jobQuery", "jobArea", "jobType", "jobMode"].forEach((id) => {
      const value = $(id).value.trim();
      if (value) params[id === "jobQuery" ? "q" : id === "jobArea" ? "locality" : id === "jobType" ? "employment_type" : "work_mode"] = value;
    });
    $("jobResults").innerHTML = `<div class="jobs-empty">${escape(I18N.t("jobs.loading"))}</div>`;
    try {
      const data = await API.jobs(params);
      $("jobCount").textContent = I18N.tf("jobs.count", { count: data.count });
      $("jobResults").innerHTML = data.jobs.length
        ? data.jobs.map(jobCard).join("")
        : `<div class="card jobs-empty">${escape(I18N.t("jobs.empty"))}</div>`;
      allAreas = [...new Set([
        ...allAreas,
        ...data.jobs.flatMap((job) => job.areas),
      ])].sort();
      renderAreaOptions();
    } catch (error) {
      $("jobResults").innerHTML = `<div class="alert alert-error" role="alert">${escape(error.message)}</div>`;
    }

  }

  async function loadAreas() {
    try {
      const data = await API.localities();
      allAreas = [...new Set([
        ...allAreas,
        ...data.localities.map((item) => item.locality),
      ])].sort();
      renderAreaOptions();
    } catch (error) {
      /* Job-area options are also populated from returned listings. */
    }
  }

  function renderAreaOptions() {
    const current = $("jobArea").value;
    $("jobArea").innerHTML = `<option value="">${escape(I18N.t("jobs.all_areas"))}</option>` +
      allAreas.map((area) => `<option value="${escape(area)}">${escape(area)}</option>`).join("");
    if (allAreas.includes(current)) $("jobArea").value = current;
  }

  function parseAreas() {
    return $("preferredAreas").value.split(",").map((item) => item.trim()).filter(Boolean);
  }

  async function loadProfile() {
    if (!Auth.isLoggedIn()) {
      $("jobProfileLink").href = Auth.loginUrl();
      $("jobProfileLink").textContent = I18N.t("jobs.sign_in_profile");
      return;
    }
    try {
      const profile = await API.jobProfile();
      if (!profile) return;
      $("preferredAreas").value = profile.preferred_areas.join(", ");
      $("jobSkills").value = profile.skills;
      $("jobEducation").value = profile.education || "";
      $("jobExperience").value = profile.experience || "";
      $("jobStatus").value = profile.employment_status;
      $("jobProfileStatus").textContent = statusText(profile);
    } catch (error) {
      $("jobProfileStatus").textContent = error.message;
    }
  }

  async function saveProfile(event) {
    event.preventDefault();
    const areas = parseAreas();
    if (!areas.length) {
      $("jobProfileStatus").textContent = I18N.t("jobs.areas_required");
      return;
    }
    const button = $("jobProfileSave");
    button.disabled = true;
    try {
      const profile = await API.saveJobProfile({
        preferred_areas: areas,
        skills: $("jobSkills").value.trim(),
        education: $("jobEducation").value.trim() || null,
        experience: $("jobExperience").value.trim() || null,
        employment_status: $("jobStatus").value,
      });
      $("jobProfileStatus").textContent = statusText(profile);
    } catch (error) {
      $("jobProfileStatus").textContent = error.message;
    } finally {
      button.disabled = false;
    }
  }

  async function init() {
    $("job-profile").classList.toggle("hidden", !Auth.isLoggedIn());
    $("jobSearch").addEventListener("click", loadJobs);
    $("jobQuery").addEventListener("keydown", (event) => {
      if (event.key === "Enter") loadJobs();
    });
    [$("jobArea"), $("jobType"), $("jobMode")].forEach((select) =>
      select.addEventListener("change", loadJobs));
    $("jobProfileForm").addEventListener("submit", saveProfile);
    document.addEventListener("ns:rerender", async () => {
      await loadAreas();
      await loadJobs();
      loadProfile();
    });
    await loadAreas();
    await loadJobs();
    loadProfile();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
