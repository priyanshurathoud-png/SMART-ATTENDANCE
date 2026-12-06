(async () => {
  const me = await UI.initShell("student");
  if (!me) return;

  if (me.student) {
    document.getElementById("side-stu-enr").textContent = me.student.enrollment_number;
    document.getElementById("side-stu-cohort").textContent = `${me.student.branch_code} • ${me.student.semester_name} • Sec ${me.student.section_name}`;
  }

  let subjChart = null;
  let monthChart = null;
  let calMonth = new Date().toISOString().slice(0, 7);
  let dashCache = null;

  const viewTitles = {
    dashboard: ["Student Dashboard", "Your personal attendance standing & threshold analytics"],
    subjects: ["Subject-Wise Attendance", "Detailed breakdown across every enrolled subject"],
    calendar: ["Attendance Calendar", "Daily presence, absences, and institutional holidays"],
    history: ["Attendance History", "Complete searchable log of your attendance records"],
    reports: ["Download Report", "Export your official attendance report in PDF or Excel"],
    profile: ["Update Profile", "Manage your contact details and account password"],
  };

  const navBtns = document.querySelectorAll("#student-nav .nav-item-btn");
  async function switchView(view) {
    navBtns.forEach((b) => b.classList.toggle("active", b.dataset.view === view));
    document.querySelectorAll(".view-section").forEach((s) => s.classList.toggle("active", s.id === `view-${view}`));
    const [t, sub] = viewTitles[view] || ["Student", ""];
    document.getElementById("page-title").textContent = t;
    document.getElementById("page-subtitle").textContent = sub;

    if (view === "dashboard") await loadDashboard();
    if (view === "subjects") renderSubjectsView();
    if (view === "calendar") await loadCalendar();
    if (view === "history") await loadHistory(1);
    if (view === "reports") await loadReport();
    if (view === "profile") loadProfileForm();
  }
  navBtns.forEach((b) => b.addEventListener("click", () => switchView(b.dataset.view)));

  async function loadDashboard() {
    const data = await API.get("/api/student/dashboard");
    dashCache = data;
    const o = data.overall;

    const kpis = [
      { label: "Overall Percentage", val: `${o.percentage}%`, sub: `${o.status_label} (Min ${o.threshold}%)`, icon: "bi-pie-chart-fill", cls: o.indicator === "neutral" ? "blue" : o.indicator },
      { label: "Present Days", val: o.present, sub: "Classes attended", icon: "bi-check-circle-fill", cls: "green" },
      { label: "Absent Days", val: o.absent, sub: "Classes missed", icon: "bi-x-circle-fill", cls: "red" },
      { label: "Total Conducted", val: o.total, sub: `Across ${data.subject_wise.length} subject(s)`, icon: "bi-journal-check", cls: "navy" },
    ];
    document.getElementById("student-kpi-grid").innerHTML = kpis
      .map((c) => `<div class="kpi-card"><div><div class="kpi-label">${c.label}</div><div class="kpi-value">${UI.esc(c.val)}</div><div class="kpi-sub">${UI.esc(c.sub)}</div></div><div class="kpi-icon ${c.cls}"><i class="bi ${c.icon}"></i></div></div>`)
      .join("");

    // Subject dropdown in history
    const shSel = document.getElementById("sh-subject");
    if (shSel) {
      shSel.innerHTML = `<option value="">All Subjects</option>` +
        data.subject_wise.map((s) => `<option value="${s.subject_id}">${UI.esc(s.subject_code)} - ${UI.esc(s.subject_name)}</option>`).join("");
    }

    const colorHex = { green: "#16a34a", yellow: "#d97706", red: "#dc2626", neutral: "#64748b" };
    const sCtx = document.getElementById("studentSubjectChart").getContext("2d");
    if (subjChart) subjChart.destroy();
    subjChart = new Chart(sCtx, {
      type: "bar",
      data: {
        labels: data.subject_wise.map((s) => s.subject_code),
        datasets: [
          {
            label: "Attendance %",
            data: data.subject_wise.map((s) => s.percentage),
            backgroundColor: data.subject_wise.map((s) => colorHex[s.indicator] || "#2563eb"),
            borderRadius: 6,
          },
        ],
      },
      options: { responsive: true, scales: { y: { min: 0, max: 100 } }, plugins: { legend: { display: false } } },
    });

    const mCtx = document.getElementById("studentMonthlyChart").getContext("2d");
    if (monthChart) monthChart.destroy();
    monthChart = new Chart(mCtx, {
      type: "line",
      data: {
        labels: data.monthly_attendance.map((m) => m.label),
        datasets: [
          {
            label: "Monthly %",
            data: data.monthly_attendance.map((m) => m.percentage),
            borderColor: "#2563eb",
            backgroundColor: "rgba(37, 99, 235, 0.14)",
            fill: true,
            tension: 0.35,
          },
        ],
      },
      options: { responsive: true, scales: { y: { min: 0, max: 100 } }, plugins: { legend: { display: false } } },
    });

    document.getElementById("student-recent-table").innerHTML =
      `<thead><tr><th>Date</th><th>Subject</th><th>Class</th><th>Status</th></tr></thead><tbody>` +
      (data.recent_history.length
        ? data.recent_history.map((r) => `<tr><td>${UI.esc(r.date)}</td><td><strong>${UI.esc(r.subject_code)}</strong> - ${UI.esc(r.subject_name)}</td><td>${UI.esc(r.class_name)}</td><td>${UI.indicatorPill(r.status === "present" ? "green" : "red", r.status.toUpperCase())}</td></tr>`).join("")
        : UI.emptyState(4, "No attendance recorded yet")) +
      `</tbody>`;
  }

  function renderSubjectsView() {
    const container = document.getElementById("student-subject-cards");
    const list = dashCache ? dashCache.subject_wise : [];
    if (!list.length) {
      container.innerHTML = `<div class="col-12"><div class="saas-card empty-state"><i class="bi bi-book"></i><div>No subject attendance records yet</div></div></div>`;
      return;
    }
    const barCls = { green: "bg-success", yellow: "bg-warning", red: "bg-danger", neutral: "bg-secondary" };
    container.innerHTML = list
      .map(
        (s) => `
      <div class="col-4">
        <div class="saas-card h-100">
          <div class="d-flex justify-content-between align-items-start mb-2">
            <div>
              <div class="small text-primary fw-bold">${UI.esc(s.subject_code)}</div>
              <h6 class="fw-bold mb-0">${UI.esc(s.subject_name)}</h6>
            </div>
            ${UI.indicatorPill(s.indicator, `${s.percentage}%`)}
          </div>
          <div class="progress my-3" style="height: 8px;">
            <div class="progress-bar ${barCls[s.indicator] || "bg-primary"}" style="width: ${s.percentage}%"></div>
          </div>
          <div class="d-flex justify-content-between small text-muted">
            <span>Present: <strong>${s.present}</strong></span>
            <span>Absent: <strong>${s.absent}</strong></span>
            <span>Total: <strong>${s.total}</strong></span>
          </div>
        </div>
      </div>`
      )
      .join("");
  }

  async function loadCalendar() {
    const data = await API.get(`/api/student/calendar?month=${calMonth}`);
    document.getElementById("s-cal-title").textContent = `My Attendance Calendar (${data.month})`;
    UI.renderCalendar("student-calendar-grid", data.month, data.days, data.holidays, "student");
  }
  const shiftMonth = (delta) => {
    const [y, m] = calMonth.split("-").map(Number);
    const d = new Date(y, m - 1 + delta, 1);
    calMonth = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
    loadCalendar();
  };
  document.getElementById("s-cal-prev").addEventListener("click", () => shiftMonth(-1));
  document.getElementById("s-cal-next").addEventListener("click", () => shiftMonth(1));

  async function loadHistory(page = 1) {
    const p = new URLSearchParams({ page, page_size: 15 });
    const s = document.getElementById("sh-subject").value;
    const st = document.getElementById("sh-status").value;
    const sd = document.getElementById("sh-start").value;
    const ed = document.getElementById("sh-end").value;
    if (s) p.set("subject_id", s);
    if (st) p.set("status_filter", st);
    if (sd) p.set("start_date", sd);
    if (ed) p.set("end_date", ed);

    const data = await API.get(`/api/student/attendance?${p.toString()}`);
    document.getElementById("student-history-table").innerHTML =
      `<thead><tr><th>Date</th><th>Subject Code</th><th>Subject Name</th><th>Class</th><th>Status</th><th>Remarks</th></tr></thead><tbody>` +
      (data.items.length
        ? data.items.map((r) => `<tr><td>${UI.esc(r.date)}</td><td><code>${UI.esc(r.subject_code)}</code></td><td class="fw-semibold">${UI.esc(r.subject_name)}</td><td>${UI.esc(r.class_name)}</td><td>${UI.indicatorPill(r.status === "present" ? "green" : "red", r.status.toUpperCase())}</td><td>${UI.esc(r.remarks || "-")}</td></tr>`).join("")
        : UI.emptyState(6, "No attendance history found")) +
      `</tbody>`;
    UI.renderPagination("sh-pagination", data.page, data.page_size, data.total, loadHistory);
  }
  document.getElementById("sh-apply-btn").addEventListener("click", () => loadHistory(1));

  function getRepQuery() {
    const p = new URLSearchParams({ report_type: document.getElementById("srep-type").value });
    const sd = document.getElementById("srep-start").value;
    const ed = document.getElementById("srep-end").value;
    if (sd) p.set("start_date", sd);
    if (ed) p.set("end_date", ed);
    return p.toString();
  }
  async function loadReport() {
    const data = await API.get(`/api/reports/data?${getRepQuery()}`);
    const tbl = document.getElementById("srep-table");
    if (!data.columns.length || !data.rows.length) {
      tbl.innerHTML = `<tbody>${UI.emptyState(4, "No attendance data in this period")}</tbody>`;
      return;
    }
    tbl.innerHTML =
      `<thead><tr>${data.columns.map((c) => `<th>${UI.esc(c.label)}</th>`).join("")}</tr></thead><tbody>` +
      data.rows.map((r) => `<tr>${data.columns.map((c) => `<td>${UI.esc(r[c.key])}</td>`).join("")}</tr>`).join("") +
      `</tbody>`;
  }
  document.getElementById("srep-gen-btn").addEventListener("click", loadReport);
  document.getElementById("srep-pdf-btn").addEventListener("click", () => API.downloadFile(`/api/reports/pdf?${getRepQuery()}`, "my_attendance_report.pdf").catch((e) => UI.toast(e.message, "error")));
  document.getElementById("srep-excel-btn").addEventListener("click", () => API.downloadFile(`/api/reports/excel?${getRepQuery()}`, "my_attendance_report.xlsx").catch((e) => UI.toast(e.message, "error")));

  function loadProfileForm() {
    document.getElementById("sp-name").value = me.full_name || "";
    document.getElementById("sp-phone").value = me.phone || "";
  }
  document.getElementById("student-profile-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const updated = await API.put("/api/auth/profile", {
        full_name: document.getElementById("sp-name").value.trim(),
        phone: document.getElementById("sp-phone").value.trim(),
      });
      Object.assign(me, updated);
      API.setSession(API.getToken(), me);
      document.getElementById("user-name").textContent = me.full_name;
      UI.toast("Profile updated.");
    } catch (err) { UI.toast(err.message, "error"); }
  });
  document.getElementById("student-password-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await API.post("/api/auth/change-password", {
        current_password: document.getElementById("sp-cur-pass").value,
        new_password: document.getElementById("sp-new-pass").value,
        confirm_password: document.getElementById("sp-conf-pass").value,
      });
      UI.toast(res.message);
      e.target.reset();
    } catch (err) { UI.toast(err.message, "error"); }
  });

  await loadDashboard();
})();
