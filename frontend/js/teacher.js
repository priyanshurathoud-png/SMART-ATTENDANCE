(async () => {
  const me = await UI.initShell("teacher");
  if (!me) return;

  if (me.teacher) {
    document.getElementById("side-teacher-dept").textContent = me.teacher.department;
    document.getElementById("side-teacher-emp").textContent = `ID: ${me.teacher.employee_id}`;
  }

  let perfChart = null;
  let assignmentsBundle = { assignments: [], classes: [], subjects: [] };
  let calMonth = new Date().toISOString().slice(0, 7);
  let histPage = 1;
  let currentSheetMarked = false;
  let currentSheetStudents = [];

  document.getElementById("mark-date").value = new Date().toISOString().slice(0, 10);

  const viewTitles = {
    dashboard: ["Teacher Dashboard", "Overview of your assigned classes, subjects & attendance"],
    mark: ["Mark Attendance", "Record or update attendance for assigned classes & subjects"],
    assignments: ["Classes & Subjects", "View your active teaching assignments"],
    students: ["Student Lists", "Students enrolled in your assigned classes"],
    history: ["Attendance History", "Search and filter past attendance records"],
    calendar: ["Attendance Calendar", "Monthly attendance sessions and holiday schedule"],
    reports: ["Reports & PDF", "Generate & download Daily, Weekly, Monthly, Student & Subject reports"],
    profile: ["My Profile", "Manage your faculty profile and security settings"],
  };

  async function refreshAssignments() {
    assignmentsBundle = await API.get("/api/teacher/assignments", { loader: false });
    const fill = (id, items, labelFn, placeholder) => {
      const el = document.getElementById(id);
      if (!el) return;
      el.innerHTML = (placeholder ? `<option value="">${placeholder}</option>` : "") +
        items.map((i) => `<option value="${i.id}">${UI.esc(labelFn(i))}</option>`).join("");
    };
    fill("mark-class", assignmentsBundle.classes, (c) => c.name, "");
    fill("mark-subject", assignmentsBundle.subjects, (s) => `${s.code} - ${s.name}`, "");
    fill("t-stu-class", assignmentsBundle.classes, (c) => c.name, "All Assigned Classes");
    fill("th-class", assignmentsBundle.classes, (c) => c.name, "All Classes");
    fill("th-subject", assignmentsBundle.subjects, (s) => `${s.code} - ${s.name}`, "All Subjects");
    fill("t-cal-class", assignmentsBundle.classes, (c) => c.name, "All Assigned Classes");
    fill("trep-class", assignmentsBundle.classes, (c) => c.name, "All Assigned");
    fill("trep-subject", assignmentsBundle.subjects, (s) => `${s.code} - ${s.name}`, "All Assigned");
  }

  const navBtns = document.querySelectorAll("#teacher-nav .nav-item-btn");
  async function switchView(view) {
    navBtns.forEach((b) => b.classList.toggle("active", b.dataset.view === view));
    document.querySelectorAll(".view-section").forEach((s) => s.classList.toggle("active", s.id === `view-${view}`));
    const [t, sub] = viewTitles[view] || ["Teacher", ""];
    document.getElementById("page-title").textContent = t;
    document.getElementById("page-subtitle").textContent = sub;

    if (view === "dashboard") await loadDashboard();
    if (view === "assignments") renderAssignmentsTable();
    if (view === "students") await loadStudents();
    if (view === "history") await loadHistory(1);
    if (view === "calendar") await loadCalendar();
    if (view === "reports") await loadReport();
    if (view === "profile") loadProfileForm();
  }
  navBtns.forEach((b) => b.addEventListener("click", () => switchView(b.dataset.view)));

  async function loadDashboard() {
    const data = await API.get("/api/teacher/dashboard");
    const k = data.kpis;
    const cards = [
      { label: "Assigned Classes", val: k.assigned_classes, sub: "Authorized cohorts", icon: "bi-building", cls: "blue" },
      { label: "Assigned Subjects", val: k.assigned_subjects, sub: "Active courses", icon: "bi-book-half", cls: "navy" },
      { label: "My Students", val: k.total_students, sub: "Enrolled across classes", icon: "bi-people-fill", cls: "blue" },
      { label: "Today's Attendance", val: `${k.present_today} P / ${k.absent_today} A`, sub: "Marked today", icon: "bi-check2-circle", cls: "green" },
    ];
    document.getElementById("teacher-kpi-grid").innerHTML = cards
      .map((c) => `<div class="kpi-card"><div><div class="kpi-label">${c.label}</div><div class="kpi-value">${UI.esc(c.val)}</div><div class="kpi-sub">${UI.esc(c.sub)}</div></div><div class="kpi-icon ${c.cls}"><i class="bi ${c.icon}"></i></div></div>`)
      .join("");

    const ctx = document.getElementById("teacherPerfChart").getContext("2d");
    if (perfChart) perfChart.destroy();
    perfChart = new Chart(ctx, {
      type: "bar",
      data: {
        labels: data.assignment_summaries.map((a) => `${a.class_name} (${a.subject_code})`),
        datasets: [{ label: "Attendance %", data: data.assignment_summaries.map((a) => a.percentage), backgroundColor: "#2563eb", borderRadius: 6 }],
      },
      options: { responsive: true, scales: { y: { min: 0, max: 100 } }, plugins: { legend: { display: false } } },
    });

    document.getElementById("teacher-recent-sessions").innerHTML =
      `<thead><tr><th>Date</th><th>Class &amp; Subject</th><th>Present</th></tr></thead><tbody>` +
      (data.recent_sessions.length
        ? data.recent_sessions.map((s) => `<tr><td>${UI.esc(s.date)}</td><td><div class="fw-semibold">${UI.esc(s.class_name)}</div><div class="small text-muted">${UI.esc(s.subject_name)}</div></td><td><span class="status-pill blue">${s.present}/${s.total} (${s.percentage}%)</span></td></tr>`).join("")
        : UI.emptyState(3, "No attendance sessions marked yet")) +
      `</tbody>`;
  }

  function renderAssignmentsTable() {
    document.getElementById("teacher-assignments-table").innerHTML =
      `<thead><tr><th>Class</th><th>Subject Code</th><th>Subject Name</th></tr></thead><tbody>` +
      (assignmentsBundle.assignments.length
        ? assignmentsBundle.assignments.map((a) => `<tr><td class="fw-semibold">${UI.esc(a.class_name)}</td><td><code>${UI.esc(a.subject_code)}</code></td><td>${UI.esc(a.subject_name)}</td></tr>`).join("")
        : UI.emptyState(3, "No classes or subjects assigned yet. Contact Admin.")) +
      `</tbody>`;
  }

  async function loadStudents() {
    const p = new URLSearchParams();
    const cid = document.getElementById("t-stu-class").value;
    const s = document.getElementById("t-stu-search").value.trim();
    if (cid) p.set("class_id", cid);
    if (s) p.set("search", s);
    const items = await API.get(`/api/teacher/students?${p.toString()}`);
    document.getElementById("teacher-students-table").innerHTML =
      `<thead><tr><th>Roll No.</th><th>Student Name</th><th>Enrollment No.</th><th>Class</th><th>Email</th></tr></thead><tbody>` +
      (items.length
        ? items.map((st) => `<tr><td class="fw-bold">${UI.esc(st.roll_number)}</td><td class="fw-semibold">${UI.esc(st.full_name)}</td><td>${UI.esc(st.enrollment_number)}</td><td>${UI.esc(st.class_name)}</td><td>${UI.esc(st.email)}</td></tr>`).join("")
        : UI.emptyState(5, "No students found in assigned classes")) +
      `</tbody>`;
  }
  document.getElementById("t-stu-filter-btn").addEventListener("click", loadStudents);

  // -------------------- MARK / EDIT ATTENDANCE --------------------
  function renderSheetRows() {
    const tbl = document.getElementById("mark-sheet-table");
    tbl.innerHTML =
      `<thead><tr><th>Roll No.</th><th>Enrollment</th><th>Student Name</th><th>Status</th><th>Remarks</th></tr></thead><tbody>` +
      (currentSheetStudents.length
        ? currentSheetStudents
            .map(
              (s, idx) => `<tr>
                <td class="fw-bold">${UI.esc(s.roll_number)}</td>
                <td>${UI.esc(s.enrollment_number)}</td>
                <td class="fw-semibold">${UI.esc(s.full_name)}</td>
                <td>
                  <div class="btn-group attendance-toggle-group" role="group">
                    <button type="button" class="btn btn-sm ${s.status === "present" ? "btn-success" : "btn-outline-success"}" data-idx="${idx}" data-st="present">Present</button>
                    <button type="button" class="btn btn-sm ${s.status === "absent" ? "btn-danger" : "btn-outline-danger"}" data-idx="${idx}" data-st="absent">Absent</button>
                  </div>
                </td>
                <td><input type="text" class="form-control form-control-sm" data-rem-idx="${idx}" value="${UI.esc(s.remarks || "")}" placeholder="Optional note" /></td>
              </tr>`
            )
            .join("")
        : UI.emptyState(5, "No students enrolled in this class")) +
      `</tbody>`;

    tbl.querySelectorAll("button[data-st]").forEach((btn) =>
      btn.addEventListener("click", () => {
        currentSheetStudents[Number(btn.dataset.idx)].status = btn.dataset.st;
        renderSheetRows();
      })
    );
    tbl.querySelectorAll("input[data-rem-idx]").forEach((inp) =>
      inp.addEventListener("input", () => {
        currentSheetStudents[Number(inp.dataset.remIdx)].remarks = inp.value;
      })
    );
  }

  document.getElementById("mark-load-btn").addEventListener("click", async () => {
    const classId = document.getElementById("mark-class").value;
    const subjectId = document.getElementById("mark-subject").value;
    const dateVal = document.getElementById("mark-date").value;
    const alertEl = document.getElementById("mark-sheet-alert");
    alertEl.classList.add("d-none");

    if (!classId || !subjectId || !dateVal) {
      return UI.toast("Please select Class, Subject, and Date.", "warning");
    }

    try {
      const sheet = await API.get(`/api/teacher/attendance/sheet?class_id=${classId}&subject_id=${subjectId}&date=${dateVal}`);
      currentSheetMarked = sheet.already_marked;
      currentSheetStudents = sheet.students;

      if (sheet.holiday) {
        alertEl.className = "alert alert-warning";
        alertEl.textContent = `Holiday notice: ${sheet.holiday.title} (${sheet.date}).`;
        alertEl.classList.remove("d-none");
      } else if (sheet.already_marked) {
        alertEl.className = "alert alert-info";
        alertEl.textContent = `Attendance for ${sheet.date} is already saved. Modifying below will update the existing records.`;
        alertEl.classList.remove("d-none");
      }

      document.getElementById("mark-sheet-card").classList.remove("d-none");
      const saveBtn = document.getElementById("mark-save-btn");
      saveBtn.innerHTML = sheet.already_marked
        ? `<i class="bi bi-pencil-square me-1"></i>Update Attendance`
        : `<i class="bi bi-cloud-check-fill me-1"></i>Save Attendance`;
      document.getElementById("mark-sheet-subtitle").textContent = `${sheet.students.length} enrolled students • ${sheet.date}`;
      renderSheetRows();
    } catch (err) {
      document.getElementById("mark-sheet-card").classList.add("d-none");
      UI.toast(err.message, "error");
    }
  });

  document.getElementById("mark-all-present-btn").addEventListener("click", () => {
    currentSheetStudents.forEach((s) => (s.status = "present"));
    renderSheetRows();
  });
  document.getElementById("mark-all-absent-btn").addEventListener("click", () => {
    currentSheetStudents.forEach((s) => (s.status = "absent"));
    renderSheetRows();
  });

  document.getElementById("mark-save-btn").addEventListener("click", async () => {
    if (!currentSheetStudents.length) return UI.toast("No students to save.", "warning");
    const presentCnt = currentSheetStudents.filter((s) => s.status === "present").length;
    const absentCnt = currentSheetStudents.length - presentCnt;

    const ok = await UI.confirm(
      currentSheetMarked ? "Confirm Attendance Update" : "Confirm Attendance Submission",
      `${currentSheetMarked ? "Update" : "Save"} attendance for ${currentSheetStudents.length} students (${presentCnt} Present, ${absentCnt} Absent)?`,
      currentSheetMarked ? "Update Attendance" : "Save Attendance",
      "btn-primary"
    );
    if (!ok) return;

    const payload = {
      class_id: Number(document.getElementById("mark-class").value),
      subject_id: Number(document.getElementById("mark-subject").value),
      date: document.getElementById("mark-date").value,
      records: currentSheetStudents.map((s) => ({ student_id: s.student_id, status: s.status, remarks: s.remarks || null })),
    };

    try {
      const res = currentSheetMarked
        ? await API.put("/api/teacher/attendance", payload)
        : await API.post("/api/teacher/attendance", payload);
      UI.toast(res.message);
      currentSheetMarked = true;
      document.getElementById("mark-save-btn").innerHTML = `<i class="bi bi-pencil-square me-1"></i>Update Attendance`;
    } catch (err) {
      UI.toast(err.message, "error");
    }
  });

  // -------------------- HISTORY --------------------
  async function loadHistory(page = 1) {
    histPage = page;
    const p = new URLSearchParams({ page, page_size: 15 });
    const c = document.getElementById("th-class").value;
    const s = document.getElementById("th-subject").value;
    const sd = document.getElementById("th-start").value;
    const ed = document.getElementById("th-end").value;
    if (c) p.set("class_id", c);
    if (s) p.set("subject_id", s);
    if (sd) p.set("start_date", sd);
    if (ed) p.set("end_date", ed);
    const data = await API.get(`/api/teacher/attendance/history?${p.toString()}`);
    document.getElementById("teacher-history-table").innerHTML =
      `<thead><tr><th>Date</th><th>Class</th><th>Subject</th><th>Roll</th><th>Student</th><th>Status</th></tr></thead><tbody>` +
      (data.items.length
        ? data.items.map((r) => `<tr><td>${UI.esc(r.date)}</td><td>${UI.esc(r.class_name)}</td><td>${UI.esc(r.subject_name)}</td><td>${UI.esc(r.roll_number)}</td><td class="fw-semibold">${UI.esc(r.student_name)}</td><td>${UI.indicatorPill(r.status === "present" ? "green" : "red", r.status.toUpperCase())}</td></tr>`).join("")
        : UI.emptyState(6, "No attendance history found")) +
      `</tbody>`;
    UI.renderPagination("th-pagination", data.page, data.page_size, data.total, loadHistory);
  }
  document.getElementById("th-apply-btn").addEventListener("click", () => loadHistory(1));

  // -------------------- CALENDAR --------------------
  async function loadCalendar() {
    const cid = document.getElementById("t-cal-class").value;
    const p = new URLSearchParams({ month: calMonth });
    if (cid) p.set("class_id", cid);
    const data = await API.get(`/api/teacher/calendar?${p.toString()}`);
    document.getElementById("t-cal-title").textContent = `Attendance Calendar (${data.month})`;
    UI.renderCalendar("teacher-calendar-grid", data.month, data.days, data.holidays, "teacher");
  }
  const shiftMonth = (delta) => {
    const [y, m] = calMonth.split("-").map(Number);
    const d = new Date(y, m - 1 + delta, 1);
    calMonth = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
    loadCalendar();
  };
  document.getElementById("t-cal-prev").addEventListener("click", () => shiftMonth(-1));
  document.getElementById("t-cal-next").addEventListener("click", () => shiftMonth(1));
  document.getElementById("t-cal-class").addEventListener("change", loadCalendar);

  // -------------------- REPORTS --------------------
  function getRepQuery() {
    const p = new URLSearchParams({ report_type: document.getElementById("trep-type").value });
    const c = document.getElementById("trep-class").value;
    const s = document.getElementById("trep-subject").value;
    const sd = document.getElementById("trep-start").value;
    const ed = document.getElementById("trep-end").value;
    if (c) p.set("class_id", c);
    if (s) p.set("subject_id", s);
    if (sd) p.set("start_date", sd);
    if (ed) p.set("end_date", ed);
    return p.toString();
  }
  async function loadReport() {
    const data = await API.get(`/api/reports/data?${getRepQuery()}`);
    document.getElementById("trep-summary").innerHTML = `
      <span class="status-pill blue">Records: ${data.summary.total_records}</span>
      <span class="status-pill green">Present: ${data.summary.present}</span>
      <span class="status-pill red">Absent: ${data.summary.absent}</span>`;
    const tbl = document.getElementById("trep-table");
    if (!data.columns.length || !data.rows.length) {
      tbl.innerHTML = `<tbody>${UI.emptyState(5, "No records matched")}</tbody>`;
      return;
    }
    tbl.innerHTML =
      `<thead><tr>${data.columns.map((c) => `<th>${UI.esc(c.label)}</th>`).join("")}</tr></thead><tbody>` +
      data.rows.map((r) => `<tr>${data.columns.map((c) => `<td>${UI.esc(r[c.key])}</td>`).join("")}</tr>`).join("") +
      `</tbody>`;
  }
  document.getElementById("trep-gen-btn").addEventListener("click", loadReport);
  document.getElementById("trep-pdf-btn").addEventListener("click", () => API.downloadFile(`/api/reports/pdf?${getRepQuery()}`, "teacher_report.pdf").catch((e) => UI.toast(e.message, "error")));
  document.getElementById("trep-excel-btn").addEventListener("click", () => API.downloadFile(`/api/reports/excel?${getRepQuery()}`, "teacher_report.xlsx").catch((e) => UI.toast(e.message, "error")));

  // -------------------- PROFILE --------------------
  function loadProfileForm() {
    document.getElementById("tp-name").value = me.full_name || "";
    document.getElementById("tp-phone").value = me.phone || "";
    document.getElementById("tp-dept").value = me.teacher?.department || "";
    document.getElementById("tp-desig").value = me.teacher?.designation || "";
  }
  document.getElementById("teacher-profile-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const updated = await API.put("/api/auth/profile", {
        full_name: document.getElementById("tp-name").value.trim(),
        phone: document.getElementById("tp-phone").value.trim(),
        department: document.getElementById("tp-dept").value.trim(),
        designation: document.getElementById("tp-desig").value.trim(),
      });
      Object.assign(me, updated);
      API.setSession(API.getToken(), me);
      document.getElementById("user-name").textContent = me.full_name;
      UI.toast("Profile updated.");
    } catch (err) { UI.toast(err.message, "error"); }
  });
  document.getElementById("teacher-password-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await API.post("/api/auth/change-password", {
        current_password: document.getElementById("tp-cur-pass").value,
        new_password: document.getElementById("tp-new-pass").value,
        confirm_password: document.getElementById("tp-conf-pass").value,
      });
      UI.toast(res.message);
      e.target.reset();
    } catch (err) { UI.toast(err.message, "error"); }
  });

  await refreshAssignments();
  await loadDashboard();
})();
