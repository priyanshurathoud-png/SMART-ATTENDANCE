const UI = {
  esc(val) {
    if (val === null || val === undefined) return "";
    return String(val)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  },

  showLoader(show) {
    const el = document.getElementById("global-loader");
    if (el) el.classList.toggle("show", !!show);
  },

  toast(message, type = "success") {
    const container = document.getElementById("toast-container");
    if (!container) return;
    const bgMap = {
      success: "text-bg-success",
      error: "text-bg-danger",
      warning: "text-bg-warning",
      info: "text-bg-primary",
    };
    const toastEl = document.createElement("div");
    toastEl.className = `toast align-items-center ${bgMap[type] || "text-bg-primary"} border-0 shadow`;
    toastEl.setAttribute("role", "alert");
    toastEl.innerHTML = `
      <div class="d-flex">
        <div class="toast-body fw-semibold">${this.esc(message)}</div>
        <button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast"></button>
      </div>`;
    container.appendChild(toastEl);
    const t = new bootstrap.Toast(toastEl, { delay: 3600 });
    t.show();
    toastEl.addEventListener("hidden.bs.toast", () => toastEl.remove());
  },

  confirm(title, body, yesLabel = "Confirm", yesClass = "btn-danger") {
    return new Promise((resolve) => {
      const modalEl = document.getElementById("confirmModal");
      if (!modalEl) return resolve(true);
      document.getElementById("confirmModalTitle").textContent = title;
      document.getElementById("confirmModalBody").textContent = body;
      const yesBtn = document.getElementById("confirmModalYes");
      yesBtn.textContent = yesLabel;
      yesBtn.className = `btn ${yesClass}`;

      const modal = new bootstrap.Modal(modalEl);
      let settled = false;
      const onYes = () => {
        settled = true;
        modal.hide();
        resolve(true);
      };
      const onHide = () => {
        yesBtn.removeEventListener("click", onYes);
        modalEl.removeEventListener("hidden.bs.modal", onHide);
        if (!settled) resolve(false);
      };
      yesBtn.addEventListener("click", onYes);
      modalEl.addEventListener("hidden.bs.modal", onHide);
      modal.show();
    });
  },

  indicatorPill(indicator, text) {
    const map = { green: "green", yellow: "yellow", red: "red", neutral: "neutral" };
    return `<span class="status-pill ${map[indicator] || "neutral"}">${this.esc(text)}</span>`;
  },

  emptyState(colspan, message, icon = "bi-inbox") {
    return `<tr><td colspan="${colspan}"><div class="empty-state"><i class="bi ${icon}"></i><div class="fw-semibold">${this.esc(message)}</div></div></td></tr>`;
  },

  renderPagination(containerId, page, pageSize, total, onPageChange) {
    const el = document.getElementById(containerId);
    if (!el) return;
    const totalPages = Math.max(1, Math.ceil(total / pageSize));
    el.innerHTML = `
      <div class="small text-muted">Showing page <strong>${page}</strong> of <strong>${totalPages}</strong> (${total} total records)</div>
      <div class="btn-group btn-group-sm">
        <button class="btn btn-outline-secondary" ${page <= 1 ? "disabled" : ""} data-p="${page - 1}">Previous</button>
        <button class="btn btn-outline-secondary" ${page >= totalPages ? "disabled" : ""} data-p="${page + 1}">Next</button>
      </div>`;
    el.querySelectorAll("button[data-p]").forEach((btn) => {
      btn.addEventListener("click", () => onPageChange(Number(btn.dataset.p)));
    });
  },

  renderCalendar(containerId, monthStr, daysMap, holidaysList, mode = "student") {
    const container = document.getElementById(containerId);
    if (!container) return;
    const [year, month] = monthStr.split("-").map(Number);
    const firstDay = new Date(year, month - 1, 1);
    const totalDays = new Date(year, month, 0).getDate();
    const startWeekday = firstDay.getDay(); // 0=Sun
    const holidayMap = {};
    (holidaysList || []).forEach((h) => {
      holidayMap[h.date] = h;
    });
    const todayStr = new Date().toISOString().slice(0, 10);

    const weekdays = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
    let html = `<div class="calendar-grid">`;
    weekdays.forEach((w) => {
      html += `<div class="calendar-weekday">${w}</div>`;
    });

    for (let i = 0; i < startWeekday; i++) {
      html += `<div class="calendar-cell empty"></div>`;
    }

    for (let d = 1; d <= totalDays; d++) {
      const dateStr = `${year}-${String(month).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
      const holiday = holidayMap[dateStr];
      const info = daysMap ? daysMap[dateStr] : null;
      const isToday = dateStr === todayStr;

      let badges = "";
      if (holiday) {
        badges += `<span class="badge bg-warning text-dark text-truncate" title="${this.esc(holiday.title)}">Holiday: ${this.esc(holiday.title)}</span>`;
      }
      if (info) {
        if (mode === "student" && info.entries) {
          info.entries.slice(0, 3).forEach((e) => {
            const cls = e.status === "present" ? "bg-success" : "bg-danger";
            badges += `<span class="badge ${cls} text-truncate">${this.esc(e.subject_code)}: ${e.status === "present" ? "P" : "A"}</span>`;
          });
        } else {
          if (info.present) badges += `<span class="badge bg-success">Present: ${info.present}</span>`;
          if (info.absent) badges += `<span class="badge bg-danger">Absent: ${info.absent}</span>`;
        }
      }

      html += `
        <div class="calendar-cell ${holiday ? "holiday" : ""} ${isToday ? "today" : ""}">
          <div class="d-flex justify-content-between align-items-center">
            <span class="calendar-day-num">${d}</span>
            ${isToday ? '<span class="badge bg-primary" style="font-size:0.62rem">Today</span>' : ""}
          </div>
          <div class="d-flex flex-column gap-1 mt-1">${badges}</div>
        </div>`;
    }
    html += `</div>`;
    container.innerHTML = html;
  },

  async initShell(expectedRole) {
    const token = API.getToken();
    const cached = API.getUser();
    if (!token || !cached) {
      window.location.href = "/";
      return null;
    }

    let me;
    try {
      me = await API.get("/api/auth/me", { loader: false });
      API.setSession(token, me);
    } catch {
      API.clearSession();
      window.location.href = "/";
      return null;
    }

    if (me.role !== expectedRole) {
      window.location.href = `/pages/${me.role}.html`;
      return null;
    }

    const nameEl = document.getElementById("user-name");
    const emailEl = document.getElementById("user-email");
    const avatarEl = document.getElementById("user-avatar");
    if (nameEl) nameEl.textContent = me.full_name;
    if (emailEl) emailEl.textContent = me.email;
    if (avatarEl) avatarEl.textContent = (me.full_name || "U").charAt(0).toUpperCase();

    const logoutBtn = document.getElementById("logout-btn");
    if (logoutBtn) {
      logoutBtn.addEventListener("click", () => {
        API.clearSession();
        window.location.href = "/";
      });
    }

    // Notifications bell
    const bellBtn = document.getElementById("notif-bell-btn");
    const dropdown = document.getElementById("notif-dropdown");
    if (bellBtn && dropdown) {
      bellBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        dropdown.classList.toggle("open");
        if (dropdown.classList.contains("open")) UI.loadNotifications();
      });
      document.addEventListener("click", (e) => {
        if (!dropdown.contains(e.target) && !bellBtn.contains(e.target)) {
          dropdown.classList.remove("open");
        }
      });
      const markAll = document.getElementById("notif-mark-all");
      if (markAll) {
        markAll.addEventListener("click", async () => {
          await API.post("/api/notifications/read-all", {}, { loader: false });
          UI.loadNotifications();
        });
      }
      UI.loadNotifications();
    }

    return me;
  },

  async loadNotifications() {
    try {
      const data = await API.get("/api/notifications", { loader: false });
      const badge = document.getElementById("notif-unread-badge");
      if (badge) {
        badge.textContent = data.unread_count;
        badge.classList.toggle("d-none", data.unread_count === 0);
      }
      const list = document.getElementById("notif-list");
      if (!list) return;
      if (!data.items.length) {
        list.innerHTML = `<div class="p-4 text-center text-muted small">No notifications yet.</div>`;
        return;
      }
      list.innerHTML = data.items
        .map(
          (n) => `
          <div class="notif-item ${n.is_read ? "" : "unread"}" data-nid="${n.id}">
            <div class="d-flex justify-content-between align-items-start">
              <strong class="small">${this.esc(n.title)}</strong>
              <span class="badge bg-light text-secondary border" style="font-size:0.65rem">${this.esc(n.category.replace("_", " "))}</span>
            </div>
            <div class="small text-secondary mt-1">${this.esc(n.message)}</div>
          </div>`
        )
        .join("");

      list.querySelectorAll(".notif-item").forEach((item) => {
        item.addEventListener("click", async () => {
          await API.post(`/api/notifications/${item.dataset.nid}/read`, {}, { loader: false });
          UI.loadNotifications();
        });
      });
    } catch {}
  },
};

window.UI = UI;
