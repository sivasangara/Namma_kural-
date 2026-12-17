/* Namma Kural — API client.

   API origin resolution:
   - Served by the FastAPI app itself (normal case, http://…:8000) → same-origin.
   - Opened from disk (file://) or a port-less preview → backend on localhost:8000.
   - Served by a static dev server (e.g. VS Code Live Server on :5500), which
     cannot answer /api/* requests → backend on localhost:8000.

   Errors: the backend answers every failure with a stable code
   (`invalid_credentials`, `password_too_short`, …). This client turns that code
   into translated text through `err.<code>` keys, so Tamil/English users read a
   message instead of a Python repr, and keeps the raw code on `error.code` for
   form-specific handling. */
(function (global) {
  const STATIC_HOST_PORTS = ["3000", "5000", "5500", "5501", "8080", "8765"];
  const API_BASE =
    location.protocol === "file:" ||
    location.port === "" ||
    STATIC_HOST_PORTS.indexOf(location.port) !== -1
      ? "http://localhost:8000"
      : "";

  const JSON_HEADERS = { "Content-Type": "application/json" };

  /* Requests whose failure must never bounce the user to the login page —
     a wrong password on the login form is an ordinary form error. */
  const AUTH_ENDPOINTS = [
    "/api/auth/login",
    "/api/auth/register",
    "/api/auth/verify",
    "/api/auth/logout",
    "/api/auth/password/change",
    "/api/auth/password/forgot",
    "/api/auth/password/reset",
  ];

  function translate(detail, status) {
    const code = String(detail || "").split(",")[0].trim();
    if (code && global.I18N) {
      const text = global.I18N.t("err." + code);
      if (text) return text;
    }
    if (status === 401) return global.I18N ? global.I18N.t("err.login_required") : null;
    if (status === 403) return global.I18N ? global.I18N.t("err.insufficient_role") : null;
    if (status === 429) return global.I18N ? global.I18N.t("err.too_many_requests") : null;
    return String(detail || "");
  }

  async function request(path, options = {}) {
    const url = API_BASE + path;
    const headers = new Headers(options.headers || {});
    const redirectOnUnauthorized = options.redirectOnUnauthorized !== false;
    const fetchOptions = { ...options };
    delete fetchOptions.redirectOnUnauthorized;
    // Attach the session token when present; the authority endpoints
    // (/api/admin/*, /api/analytics, status updates) require it.
    if (global.Auth && global.Auth.getToken()) {
      headers.set("X-Admin-Token", global.Auth.getToken());
    }
    let res;
    try {
      res = await fetch(url, { ...fetchOptions, headers });
    } catch (err) {
      const e = new Error(
        global.I18N ? global.I18N.t("err.server_unreachable") : "Cannot reach the server"
      );
      e.code = "server_unreachable";
      e.status = 0;
      throw e;
    }

    const isAuthCall = AUTH_ENDPOINTS.indexOf(path) !== -1;
    const onAuthPage =
      global.Auth && global.Auth.AUTH_PAGES.indexOf(global.Auth.currentPage()) !== -1;

    if (res.status === 401 && redirectOnUnauthorized && global.Auth && !isAuthCall && !onAuthPage) {
      // Expired or revoked session: drop it and ask for a login again.
      global.Auth.clearSession();
      if (!location.pathname.endsWith(global.Auth.LOGIN_PAGE)) {
        location.replace(global.Auth.loginUrl());
      }
    }

    const isJson = (res.headers.get("content-type") || "").includes("application/json");
    const body = isJson ? await res.json() : await res.text();
    if (!res.ok) {
      const detail = body && body.detail ? body.detail : res.statusText;
      const raw = typeof detail === "string" ? detail : JSON.stringify(detail);
      const e = new Error(translate(raw, res.status) || raw);
      e.status = res.status;
      e.code = raw.split(",")[0].trim();
      e.codes = raw.split(",").map((c) => c.trim()).filter(Boolean);
      throw e;
    }
    return body;
  }

  const post = (path, payload) =>
    request(path, { method: "POST", headers: JSON_HEADERS, body: JSON.stringify(payload) });
  const put = (path, payload) =>
    request(path, { method: "PUT", headers: JSON_HEADERS, body: JSON.stringify(payload) });
  const patch = (path, payload) =>
    request(path, { method: "PATCH", headers: JSON_HEADERS, body: JSON.stringify(payload) });

  const API = {
    base: API_BASE,
    request,
    health: () => request("/api/health"),

    // --- accounts / session ---
    register: (payload) => post("/api/auth/register", payload),
    login: (payload) => post("/api/auth/login", payload),
    logout: () => post("/api/auth/logout", {}),
    me: () => request("/api/auth/me"),
    updateMe: (payload) => patch("/api/auth/me", payload),
    changePassword: (payload) => post("/api/auth/password/change", payload),
    forgotPassword: (payload) => post("/api/auth/password/forgot", payload),
    resetPassword: (payload) => post("/api/auth/password/reset", payload),
    verify: (token) => post("/api/auth/verify", { token }),
    myComplaints: () => request("/api/complaints/mine"),

    // --- citizens (open) ---
    analyze: (formData) =>
      request("/api/ai/analyze", { method: "POST", body: formData }),
    uploadImage: (formData) =>
      request("/api/upload/image", { method: "POST", body: formData }),
    reverseGeocode: (lat, lon) =>
      request(`/api/location/reverse?lat=${lat}&lon=${lon}`),
    searchLocation: (query) =>
      request(`/api/location/search?${new URLSearchParams({ q: query })}`),
    localities: () => request("/api/location/localities"),
    createComplaint: (payload) => post("/api/complaints", payload),
    getComplaint: (code) => request(`/api/complaints/${encodeURIComponent(code)}`),
    complaintNotifications: (code) =>
      request(`/api/complaints/${encodeURIComponent(code)}/notifications`, {
        redirectOnUnauthorized: false,
      }),
    getComplaintAdmin: (code) =>
      request(`/api/complaints/admin/${encodeURIComponent(code)}`),
    listComplaints: (params = {}) =>
      request("/api/complaints?" + new URLSearchParams(params)),
    priorityAreas: () => request("/api/complaints/priority-areas"),
    priorityComplaints: (locality) =>
      request("/api/complaints/priorities?" + new URLSearchParams({ locality })),
    voteComplaintPriority: (code) =>
      post(`/api/complaints/${encodeURIComponent(code)}/priority-vote`, {}),
    mapMarkers: (params = {}) =>
      request("/api/complaints/map?" + new URLSearchParams(params)),
    roadQuality: (params = {}) =>
      request("/api/complaints/road-quality?" + new URLSearchParams(params)),
    roadDna: (params = {}) =>
      request("/api/complaints/road-dna?" + new URLSearchParams(params)),
    waterAvailability: () => request("/api/water/availability"),
    waterPredictions: () => request("/api/water/predictions"),
    waterAlerts: () => request("/api/water/alerts"),
    waterConsumption: () => request("/api/water/consumption"),
    waterRecommendations: () => request("/api/water/recommendations"),
    waterReports: (locality) =>
      request("/api/water/reports?" + new URLSearchParams(locality ? { locality } : {})),
    jobs: (params = {}) =>
      request("/api/jobs?" + new URLSearchParams(params)),
    jobProfile: () => request("/api/jobs/profile"),
    saveJobProfile: (payload) => put("/api/jobs/profile", payload),
    adminCreateJob: (payload) => post("/api/admin/jobs", payload),
    adminJobProfiles: () => request("/api/admin/jobs/profiles"),
    adminVerifyJobProfile: (id) =>
      post(`/api/admin/jobs/profiles/${id}/verify`, {}),
    routeHazards: () => request("/api/route-planner/hazards"),
    createRouteHazard: (payload) => post("/api/route-planner/hazards", payload),
    updateStatus: (code, payload) =>
      put(`/api/complaints/${encodeURIComponent(code)}/status`, payload),

    // --- repair verification (feature 1) ---
    /* The server decides what each viewer may see and do; these calls only
         carry ids, so a tampered page cannot ask for another person's proof. */
    repairView: (code) => request(`/api/repair/${encodeURIComponent(code)}`),
    repairAssign: (code, payload) =>
      post(`/api/repair/${encodeURIComponent(code)}/assign`, payload),
    repairEvidence: (code, formData) =>
      request(`/api/repair/${encodeURIComponent(code)}/evidence`,
        { method: "POST", body: formData }),
    repairEvidenceOcr: (code, evidenceId) =>
      request(`/api/repair/${encodeURIComponent(code)}/evidence/${evidenceId}/ocr`,
        { method: "POST" }),
    repairFeedback: (code, payload) =>
      post(`/api/repair/${encodeURIComponent(code)}/feedback`, payload),
    repairReviewAccept: (id, payload) =>
      post(`/api/repair-review/${id}/accept`, payload),
    repairReviewReject: (id, payload) =>
      post(`/api/repair-review/${id}/reject`, payload),
    repairEvidenceUrl: (code, evidenceId) =>
      API_BASE + `/api/repair/${encodeURIComponent(code)}/evidence/${evidenceId}/file`,
    /* Evidence files are not public URLs: the session token has to travel with
         the request, so the image is fetched as a blob and shown from there.
         Returns an object URL the caller must release with revokeObjectURL. */
    loadPrivateImage: async (path) => {
      const headers = {};
      if (global.Auth && global.Auth.getToken()) {
        headers["X-Admin-Token"] = global.Auth.getToken();
      }
      const res = await fetch(API_BASE + path, { headers });
      if (!res.ok) {
        const e = new Error(res.status === 403 ? "evidence_forbidden" : "evidence_missing");
        e.status = res.status;
        e.code = e.message;
        throw e;
      }
      return URL.createObjectURL(await res.blob());
    },
    loadEvidenceImage: (code, evidenceId) =>
      API.loadPrivateImage(
        `/api/repair/${encodeURIComponent(code)}/evidence/${evidenceId}/file`
      ),
    loadRapidBeforeImage: (code) =>
      API.loadPrivateImage(
        `/api/rapid-reports/${encodeURIComponent(code)}/before-image`
      ),

    // --- Deadlines and escalations (feature 2) ---
    /* Every figure is computed by the server from stored columns; this page only
         formats the seconds it is given, so no browser timer decides what is
         overdue. */
    deadlineOverview: (params = {}) =>
      request("/api/deadlines?" + new URLSearchParams(params)),
    deadlineItem: (code) => request(`/api/deadlines/${encodeURIComponent(code)}`),
    deadlineRules: () => request("/api/deadlines/rules"),
    createDeadlineRule: (payload) => post("/api/deadlines/rules", payload),
    updateDeadlineRule: (id, payload) => put(`/api/deadlines/rules/${id}`, payload),
    runDeadlineSweep: () => post("/api/deadlines/sweep", {}),

    // --- Public transparency scorecard (feature 3) ---
    /* Aggregates only: the response is counts grouped by status, category,
       severity, department and locality. The page never receives a complaint
       record, so there is nothing here that could leak a citizen's details. */
    transparency: () => request("/api/transparency"),
    transparencySettings: () => request("/api/admin/transparency"),
    saveTransparencySettings: (payload) => put("/api/admin/transparency", payload),

    // --- authority / admin ---
    analytics: () => request("/api/analytics"),
    adminComplaints: (params = {}) =>
      request("/api/admin/complaints?" + new URLSearchParams(params)),
    listDepartments: () => request("/api/admin/departments"),
    upsertDepartment: (id, payload) =>
      id ? put(`/api/admin/departments/${id}`, payload) : post("/api/admin/departments", payload),
    deleteDepartment: (id) =>
      request(`/api/admin/departments/${id}`, { method: "DELETE" }),
    listLocations: () => request("/api/admin/locations"),
    upsertLocation: (id, payload) =>
      id ? put(`/api/admin/locations/${id}`, payload) : post("/api/admin/locations", payload),
    deleteLocation: (id) => request(`/api/admin/locations/${id}`, { method: "DELETE" }),
    listAccounts: () => request("/api/admin/accounts"),
    updateAccount: (id, payload) => patch(`/api/admin/accounts/${id}`, payload),
    auditLogs: (params = {}) =>
      request("/api/admin/audit-logs?" + new URLSearchParams(params)),

    // --- Namma AI assistant ---
    assistantChat: (question, language, history) =>
      post("/api/assistant/chat", {
        question: question, language: language, history: history || [],
      }),

    // --- urgent public-order reports + volunteers ---
    createRapidReport: (payload) => post("/api/rapid-reports", payload),
    uploadRapidBefore: (code, file) => {
      const form = new FormData();
      form.append("file", file, file.name);
      return request(
        `/api/rapid-reports/${encodeURIComponent(code)}/before-image`,
        { method: "POST", body: form }
      );
    },
    myRapidReports: () => request("/api/rapid-reports/mine"),
    getRapidReport: (code) => request(`/api/rapid-reports/${encodeURIComponent(code)}`),
    cancelRapidReport: (code, note) =>
      post(`/api/rapid-reports/${encodeURIComponent(code)}/cancel`, { note: note }),
    acknowledgeRapidReport: (code, note) =>
      post(`/api/rapid-reports/${encodeURIComponent(code)}/acknowledge`, { note: note }),
    arrivedRapidReport: (code, note) =>
      post(`/api/rapid-reports/${encodeURIComponent(code)}/arrived`, { note: note }),
    clearRapidReport: (code, note) =>
      post(`/api/rapid-reports/${encodeURIComponent(code)}/clear`, { note: note }),
    escalateRapidReport: (code, note) =>
      post(`/api/rapid-reports/${encodeURIComponent(code)}/escalate`, { note: note }),
    adminRapidReports: (params = {}) =>
      request("/api/admin/rapid-reports?" + new URLSearchParams(params)),
    volunteerMe: () => request("/api/volunteer/me"),
    volunteerComplaints: () => request("/api/volunteer/complaints"),
    volunteerDuty: (payload) => put("/api/volunteer/me/duty", payload),
    volunteerIncidents: (params = {}) =>
      request("/api/volunteer/incidents?" + new URLSearchParams(params)),
    volunteerTasks: () => request("/api/volunteer/my-tasks"),
    applyVolunteer: (payload) => post("/api/volunteer-applications", payload),
    myVolunteerApplication: () => request("/api/volunteer-applications/mine"),
    adminVolunteerApplications: (status) =>
      request(`/api/admin/volunteer-applications?status=${encodeURIComponent(status || "pending")}`),
    reviewVolunteerApplication: (id, action, note) =>
      post(`/api/admin/volunteer-applications/${id}/${action}`, { note: note }),
    adminVolunteers: () => request("/api/admin/volunteers"),
    verifyVolunteer: (accountId, note) =>
      post(`/api/admin/volunteers/${accountId}/verify`, { note: note }),

    // --- Public works / budget ---
    listProjects: (params = {}) =>
      request("/api/projects?" + new URLSearchParams(params)),
    getProject: (id) => request(`/api/projects/${id}`),
    upsertProject: (id, payload) =>
      id ? put(`/api/admin/projects/${id}`, payload) : post("/api/admin/projects", payload),
    deleteProject: (id) => request(`/api/admin/projects/${id}`, { method: "DELETE" }),
  };

  global.API = API;
})(window);
