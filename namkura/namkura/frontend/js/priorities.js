/* Locality-level complaint priority voting. */
(function () {
  const $ = (id) => document.getElementById(id);
  let loading = false;

  function showMessage(key, error) {
    const box = $("priorityMessage");
    box.textContent = key ? I18N.t(key) : "";
    box.className = error ? "alert alert-error" : "small muted";
  }

  function render(rows) {
    const myVote = rows.find((row) => row.has_voted);
    $("priorityList").innerHTML = rows.map((row, index) => {
      const voted = row.has_voted;
      const location = row.address ||
        `${Number(row.latitude).toFixed(5)}, ${Number(row.longitude).toFixed(5)}`;
      const label = voted
        ? I18N.t("priority.your_vote")
        : myVote
          ? I18N.t("priority.move_vote")
          : I18N.t("priority.vote");
      return `<article class="card priority-card">
        <div class="row1">
          <h2 class="priority-title">${NS.esc(I18N.tOr("cat." + row.category, row.category))} · ${NS.esc(row.complaint_code)}</h2>
          <span class="badge ${index === 0 && row.priority_vote_count ? "sev-High" : "badge-blue"}">
            ${NS.esc(I18N.tf("priority.vote_count", { count: row.priority_vote_count }))}
          </span>
        </div>
        <p>${NS.esc(row.description || row.ai_detected_issue || "—")}</p>
        <p class="small muted">${NS.esc(I18N.t("report.label.locality"))}: ${NS.esc(row.locality || "—")}</p>
        <p class="small muted">${NS.esc(I18N.t("report.label.address"))}: ${NS.esc(location)}</p>
        <p class="small muted">${NS.esc(I18N.tOr("status." + row.status.replace(/\s+/g, ""), row.status))} · ${NS.esc(NS.fmtDate(row.created_at))}</p>
        <div class="row-actions">
          <a class="btn btn-sm btn-outline" href="track.html?code=${encodeURIComponent(row.complaint_code)}">${NS.esc(I18N.t("priority.track"))}</a>
          <button type="button" class="btn btn-sm ${voted ? "btn-outline" : "btn-primary"}"
            data-vote-code="${NS.esc(row.complaint_code)}" ${voted || loading ? "disabled" : ""}>
            ${NS.esc(label)}
          </button>
        </div>
      </article>`;
    }).join("");
    $("priorityEmpty").classList.toggle("hidden", rows.length > 0);
    $("priorityList").querySelectorAll("[data-vote-code]").forEach((button) =>
      button.addEventListener("click", () => vote(button.dataset.voteCode))
    );
  }

  async function loadRows() {
    const locality = $("priorityLocality").value;
    if (!locality) {
      $("priorityList").innerHTML = "";
      $("priorityEmpty").classList.add("hidden");
      return;
    }
    loading = true;
    showMessage("state.loading");
    try {
      const rows = await API.priorityComplaints(locality);
      loading = false;
      render(rows);
      showMessage("");
    } catch (error) {
      $("priorityList").innerHTML = "";
      showMessage(error.message || "state.error.text", true);
    } finally {
      loading = false;
    }
  }

  async function vote(code) {
    if (!Auth.isLoggedIn()) {
      showMessage("priority.sign_in");
      location.href = Auth.loginUrl("priorities.html");
      return;
    }
    loading = true;
    try {
      await API.voteComplaintPriority(code);
      showMessage("priority.vote_saved");
      await loadRows();
    } catch (error) {
      showMessage(error.message || "state.error.text", true);
    } finally {
      loading = false;
    }
  }

  async function init() {
    $("priorityLocality").addEventListener("change", loadRows);
    try {
      const [complaintAreas, reference] = await Promise.all([
        API.priorityAreas(),
        API.localities(),
      ]);
      const choices = new Map();
      (reference.localities || []).forEach((item) => {
        const area = (item.locality || "").trim();
        if (area) choices.set(area.toLocaleLowerCase(), area);
      });
      complaintAreas.forEach((value) => {
        const area = value.trim();
        if (area) choices.set(area.toLocaleLowerCase(), area);
      });
      const areas = Array.from(choices.values());
      $("priorityLocality").innerHTML =
        `<option value="">${NS.esc(I18N.t("priority.choose_area"))}</option>` +
        areas.map((area) => `<option value="${NS.esc(area)}">${NS.esc(area)}</option>`).join("");
      const requested = new URLSearchParams(location.search).get("locality");
      const matchingArea = areas.find(
        (area) => area.toLocaleLowerCase() === (requested || "").trim().toLocaleLowerCase()
      );
      if (matchingArea) {
        $("priorityLocality").value = matchingArea;
        await loadRows();
      } else if (!areas.length) {
        $("priorityEmpty").classList.remove("hidden");
      }
    } catch (error) {
      showMessage(error.message || "state.error.text", true);
    }
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
