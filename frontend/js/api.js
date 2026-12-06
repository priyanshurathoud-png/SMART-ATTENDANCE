const API = {
  getToken() {
    return localStorage.getItem("sa_token");
  },

  setSession(token, user) {
    localStorage.setItem("sa_token", token);
    localStorage.setItem("sa_user", JSON.stringify(user));
  },

  getUser() {
    try {
      const raw = localStorage.getItem("sa_user");
      return raw ? JSON.parse(raw) : null;
    } catch {
      return null;
    }
  },

  clearSession() {
    localStorage.removeItem("sa_token");
    localStorage.removeItem("sa_user");
  },

  async request(path, options = {}) {
    const headers = { ...(options.headers || {}) };
    const token = this.getToken();
    if (token) {
      headers["Authorization"] = `Bearer ${token}`;
    }
    if (options.body && !(options.body instanceof FormData) && !headers["Content-Type"]) {
      headers["Content-Type"] = "application/json";
    }

    const showLoader = options.loader !== false;
    if (showLoader && window.UI) UI.showLoader(true);

    try {
      const res = await fetch(path, {
        ...options,
        headers,
        body:
          options.body && !(options.body instanceof FormData) && typeof options.body !== "string"
            ? JSON.stringify(options.body)
            : options.body,
      });

      if (res.status === 401 && !options.skipAuthRedirect) {
        this.clearSession();
        window.location.href = "/";
        throw new Error("Session expired. Please sign in again.");
      }

      const contentType = res.headers.get("content-type") || "";
      const data = contentType.includes("application/json") ? await res.json() : await res.text();

      if (!res.ok) {
        const msg =
          typeof data === "object" && data !== null
            ? data.detail || data.message || "Request failed"
            : data || "Request failed";
        throw new Error(Array.isArray(msg) ? msg.map((m) => m.msg || m).join(", ") : msg);
      }

      return data;
    } finally {
      if (showLoader && window.UI) UI.showLoader(false);
    }
  },

  get(path, opts = {}) {
    return this.request(path, { ...opts, method: "GET" });
  },

  post(path, body, opts = {}) {
    return this.request(path, { ...opts, method: "POST", body });
  },

  put(path, body, opts = {}) {
    return this.request(path, { ...opts, method: "PUT", body });
  },

  del(path, opts = {}) {
    return this.request(path, { ...opts, method: "DELETE" });
  },

  async downloadFile(path, fallbackFilename) {
    if (window.UI) UI.showLoader(true);
    try {
      const res = await fetch(path, {
        headers: { Authorization: `Bearer ${this.getToken()}` },
      });
      if (!res.ok) {
        let msg = "Download failed";
        try {
          const err = await res.json();
          msg = err.detail || msg;
        } catch {}
        throw new Error(msg);
      }
      const blob = await res.blob();
      const disp = res.headers.get("Content-Disposition") || "";
      const match = disp.match(/filename="([^"]+)"/);
      const filename = match ? match[1] : fallbackFilename;

      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } finally {
      if (window.UI) UI.showLoader(false);
    }
  },
};

window.API = API;
