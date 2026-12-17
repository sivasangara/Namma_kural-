/* NammaSolution — API client.

   API origin resolution:
   - Served by the FastAPI app itself (normal case, http://…:8000) → same-origin.
   - Opened from disk (file://) or a port-less preview → backend on localhost:8000.
   - Served by a static dev server (e.g. VS Code Live Server on :5500), which
     cannot answer /api/* requests → backend on localhost:8000. */
(function (global) {
  const STATIC_HOST_PORTS = ["3000", "5000", "5500", "5501", "8080"];
  const API_BASE =
    location.protocol === "file:" ||
    location.port === "" ||
    STATIC_HOST_PORTS.indexOf(location.port) !== -1
      ? "http://localhost:8000"
      : "";

  async function request(path, options = {}) {
    const url = API_BASE + path;
    const headers = new Headers(options.headers || {});
    // Attach the admin session token when present; the authority endpoints
    // (/api/admin/*, /api/analytics, status updates) require it.
    if (global.Auth && global.Auth.getToken()) {
      headers.set("X-Admin-Token", global.Auth.getToken());
    }
    let res;
    try {
      res = await fetch(url, { ...options, headers });
    } catch (err) {
      throw new Error(
        "Cannot reach the NammaSolution server. Is the backend running on port 8000?"
      );
    }
    // Missing/expired admin session: clear it and go to the login page
    // (never redirect while already on the login page).
    if (res.status === 401 && global.Auth && !location.pathname.endsWith(global.Auth.LOGIN_PAGE)) {
      global.Auth.logout();
      location.replace(global.Auth.loginUrl());
    }
    const isJson = (res.headers.get("content-type") || "").includes("application/json");
    const body = isJson ? await res.json() : await res.text();
    if (!res.ok) {
      const detail = body && body.detail ? body.detail : res.statusText;
      const e = new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
      e.status = res.status;
      throw e;
    }
    return body;
  }

  const API = {
    base: API_BASE,
    health: () => request("/api/health"),
    login: (password) =>
      request("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ password }),
      }),
    analyze: (formData) =>
      request("/api/ai/analyze", { method: "POST", body: formData }),
    reverseGeocode: (lat, lon) =>
      request(`/api/location/reverse?lat=${lat}&lon=${lon}`),
    localities: () => request("/api/location/localities"),
    createComplaint: (payload) =>
      request("/api/complaints", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }),
    getComplaint: (code) => request(`/api/complaints/${encodeURIComponent(code)}`),
    getComplaintAdmin: (code) =>
      request(`/api/complaints/admin/${encodeURIComponent(code)}`),
    listComplaints: (params = {}) =>
      request("/api/complaints?" + new URLSearchParams(params)),
    mapMarkers: (params = {}) =>
      request("/api/complaints/map?" + new URLSearchParams(params)),
    updateStatus: (code, payload) =>
      request(`/api/complaints/${encodeURIComponent(code)}/status`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }),
    adminComplaints: (params = {}) =>
      request("/api/admin/complaints?" + new URLSearchParams(params)),
    analytics: () => request("/api/analytics"),
    listDepartments: () => request("/api/admin/departments"),
    upsertDepartment: (id, payload) =>
      request(id ? `/api/admin/departments/${id}` : "/api/admin/departments", {
        method: id ? "PUT" : "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }),
    deleteDepartment: (id) =>
      request(`/api/admin/departments/${id}`, { method: "DELETE" }),
    listLocations: () => request("/api/admin/locations"),
    upsertLocation: (id, payload) =>
      request(id ? `/api/admin/locations/${id}` : "/api/admin/locations", {
        method: id ? "PUT" : "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }),
    deleteLocation: (id) =>
      request(`/api/admin/locations/${id}`, { method: "DELETE" }),
  };

  global.API = API;
})(window);
