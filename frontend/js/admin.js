(async () => {
  const me = await UI.initShell("admin");
  if (!me) return;

  let overviewChart = null;
  let monthlyChart = null;
  let cache = { branches: [], semesters: [], sections: [], classes: [], subjects: [], teachers: [] };
  let stuPage = 1;
  let attPage = 1;
  let logPage = 1;
  let currentAcademicSubtab = "classes";
  let repSortBy = "";
  let repSortDir = "desc";

  const adminModal = new bootstrap.Modal(document.getElementById("adminModal"));
  const openModal = (title, html) => {
    document.getElementById("adminModalTitle").textContent = title;
    document.getElementById("adminModalBody").innerHTML = html;
    adminModal.show();
  };

  const viewTitles = {
    dashboard: ["Admin Dashboard", "Real-time institutional attendance overview"],
    students: ["Student Management", "Manage records, registrations, Excel imports & enrollments"],
    teachers: ["Teacher Management", "Approve faculty accounts, manage profiles & assign subjects"],
    academics: ["Classes & Subjects", "Configure branches, semesters, sections, classes, subjects & holidays"],
    attendance: ["All Attendance", "Institution-wide attendance audit log"],
    reports: ["Reports & Exports", "Generate Daily, Weekly, Monthly, Student, Subject, Class & Teacher reports"],
    announcements: ["Announcements", "Broadcast official notices to teachers and students"],
    logs: ["Activity Logs", "Security and operational audit trail"],
    settings: ["System Settings", "Configure shortage thresholds, institution details & security"],
  };

  async function refreshAcademicCache() {
    const [branches, semesters, sections, classes, subjects] = await Promise.all([
      API.get("/api/admin/branches", { loader: false }),
      API.get("/api/admin/semesters", { loader: false }),
      API.get("/api/admin/sections", { loader: false }),
      API.get("/api/admin/classes", { loader: false }),
      API.get("/api/admin/subjects", { loader: false }),
    ]);
    cache.branches = branches;
    cache.semesters = semesters;
    cache.sections = sections;
    cache.classes = classes;
    cache.subjects = subjects;

    const fill = (id, items, labelFn, defaultText) => {
      const el = document.getElementById(id);
      if (!el) return;
      const cur = el.value;
      el.innerHTML = `<option value="">${defaultText}</option>` +
        items.map((x) => `<option value="${x.id}">${UI.esc(labelFn(x))}</option>`).join("");
      if (cur) el.value = cur;
    };

    fill("stu-filter-branch", branches, (b) => `${b.code} - ${b.name}`, "All Branches");
    fill("stu-filter-sem", semesters, (s) => s.name, "All Semesters");
    fill("att-filter-class", classes, (c) => c.name, "All Classes");
    fill("att-filter-subject", subjects, (s) => `${s.code} - ${s.name}`, "All Subjects");
    fill("rep-class", classes, (c) => c.name, "All Classes");
    fill("rep-subject", subjects, (s) => `${s.code} - ${s.name}`, "All Subjects");
  }

  // -------------------- NAVIGATION --------------------
  const navBtns = document.querySelectorAll("#admin-nav .nav-item-btn");
  async function switchView(view) {
    navBtns.forEach((b) => b.classList.toggle("active", b.dataset.view === view));
    document.querySelectorAll(".view-section").forEach((sec) => {
      sec.classList.toggle("active", sec.id === `view-${view}`);
    });
    const [t, sub] = viewTitles[view] || ["Admin", ""];
    document.getElementById("page-title").textContent = t;
    document.getElementById("page-subtitle").textContent = sub;

    if (view === "dashboard") await loadDashboard();
    if (view === "students") await loadStudents(1);
    if (view === "teachers") await loadTeachers();
    if (view === "academics") await loadAcademicSubtab(currentAcademicSubtab);
    if (view === "attendance") await loadAllAttendance(1);
    if (view === "reports") await loadReportPreview();
    if (view === "announcements") await loadAnnouncementsFeed();
    if (view === "logs") await loadActivityLogs(1);
    if (view === "settings") await loadSettings();
  }

  navBtns.forEach((btn) => btn.addEventListener("click", () => switchView(btn.dataset.view)));

  // -------------------- DASHBOARD --------------------
  async function loadDashboard() {
    const data = await API.get("/api/admin/dashboard");
    const k = data.kpis;

    const pStuBadge = document.getElementById("badge-pending-students");
    pStuBadge.textContent = k.pending_students;
    pStuBadge.classList.toggle("d-none", k.pending_students === 0);

    const pTeachBadge = document.getElementById("badge-pending-teachers");
    pTeachBadge.textContent = k.pending_teachers;
    pTeachBadge.classList.toggle("d-none", k.pending_teachers === 0);

    const kpiCards = [
      { label: "Total Students", val: k.total_students, sub: `${k.pending_students} pending verification`, icon: "bi-people-fill", cls: "blue" },
      { label: "Total Teachers", val: k.total_teachers, sub: `${k.pending_teachers} awaiting approval`, icon: "bi-person-workspace", cls: "navy" },
      { label: "Classes & Subjects", val: `${k.total_classes} / ${k.total_subjects}`, sub: "Active classes / subjects", icon: "bi-building", cls: "blue" },
      { label: "Overall Attendance", val: `${k.overall_percentage}%`, sub: `Present Today: ${k.present_today} | Absent: ${k.absent_today}`, icon: "bi-graph-up-arrow", cls: k.overall_indicator },
    ];
    document.getElementById("admin-kpi-grid").innerHTML = kpiCards
      .map(
        (c) => `
      <div class="kpi-card">
        <div>
          <div class="kpi-label">${c.label}</div>
          <div class="kpi-value">${UI.esc(c.val)}</div>
          <div class="kpi-sub">${UI.esc(c.sub)}</div>
        </div>
        <div class="kpi-icon ${c.cls}"><i class="bi ${c.icon}"></i></div>
      </div>`
      )
      .join("");

    // Overview Chart
    const ovCtx = document.getElementById("adminOverviewChart").getContext("2d");
    if (overviewChart) overviewChart.destroy();
    overviewChart = new Chart(ovCtx, {
      type: "line",
      data: {
        labels: data.attendance_overview_graph.map((d) => d.label),
        datasets: [
          {
            label: "Present",
            data: data.attendance_overview_graph.map((d) => d.present),
            borderColor: "#2563eb",
            backgroundColor: "rgba(37, 99, 235, 0.12)",
            fill: true,
            tension: 0.35,
          },
          {
            label: "Absent",
            data: data.attendance_overview_graph.map((d) => d.absent),
            borderColor: "#dc2626",
            backgroundColor: "rgba(220, 38, 38, 0.08)",
            fill: true,
            tension: 0.35,
          },
        ],
      },
      options: { responsive: true, plugins: { legend: { position: "bottom" } } },
    });

    // Monthly Chart
    const moCtx = document.getElementById("adminMonthlyChart").getContext("2d");
    if (monthlyChart) monthlyChart.destroy();
    monthlyChart = new Chart(moCtx, {
      type: "bar",
      data: {
        labels: data.monthly_chart.map((m) => m.label),
        datasets: [
          {
            label: "Attendance %",
            data: data.monthly_chart.map((m) => m.percentage),
            backgroundColor: "#0f172a",
            borderRadius: 6,
          },
        ],
      },
      options: {
        responsive: true,
        scales: { y: { min: 0, max: 100 } },
        plugins: { legend: { display: false } },
      },
    });

    // Class Summary
    const clsTbl = document.getElementById("admin-class-summary-table");
    clsTbl.innerHTML =
      `<thead><tr><th>Class</th><th>Students</th><th>Records</th><th>Attendance</th></tr></thead><tbody>` +
      (data.attendance_summary.length
        ? data.attendance_summary
            .map(
              (c) => `<tr>
                <td class="fw-semibold">${UI.esc(c.name)}</td>
                <td>${c.student_count}</td>
                <td>${c.present}/${c.total}</td>
                <td>${UI.indicatorPill(c.indicator, `${c.percentage}%`)}</td>
              </tr>`
            )
            .join("")
        : UI.emptyState(4, "No classes configured yet")) +
      `</tbody>`;

    // Teacher Overview
    const tTbl = document.getElementById("admin-teacher-overview-table");
    tTbl.innerHTML =
      `<thead><tr><th>Faculty</th><th>Dept</th><th>Assigned</th><th>Status</th></tr></thead><tbody>` +
      (data.teacher_overview.length
        ? data.teacher_overview
            .map(
              (t) => `<tr>
                <td><div class="fw-semibold">${UI.esc(t.full_name)}</div><div class="small text-muted">${UI.esc(t.employee_id)}</div></td>
                <td>${UI.esc(t.department)}</td>
                <td>${t.assigned_count}</td>
                <td>${UI.indicatorPill(t.approval_status === "approved" ? "green" : "yellow", t.approval_status)}</td>
              </tr>`
            )
            .join("")
        : UI.emptyState(4, "No teachers registered yet")) +
      `</tbody>`;

    // Recent Students
    const rsTbl = document.getElementById("admin-recent-students-table");
    rsTbl.innerHTML =
      `<thead><tr><th>Student</th><th>Enrollment</th><th>Cohort</th><th>Status</th></tr></thead><tbody>` +
      (data.recent_students.length
        ? data.recent_students
            .map(
              (s) => `<tr>
                <td class="fw-semibold">${UI.esc(s.full_name)}</td>
                <td>${UI.esc(s.enrollment_number)}</td>
                <td>${UI.esc(s.branch)} S${UI.esc(s.semester)}-${UI.esc(s.section)}</td>
                <td>${UI.indicatorPill(s.approval_status === "approved" ? "green" : s.approval_status === "pending" ? "yellow" : "neutral", s.approval_status)}</td>
              </tr>`
            )
            .join("")
        : UI.emptyState(4, "No students added yet")) +
      `</tbody>`;

    // Recent Activities
    const actEl = document.getElementById("admin-recent-activities");
    actEl.innerHTML = data.recent_activities.length
      ? data.recent_activities
          .map(
            (a) => `
          <div class="d-flex justify-content-between align-items-start py-2 border-bottom">
            <div>
              <div class="fw-semibold small">${UI.esc(a.action)} <span class="badge bg-light text-dark border ms-1">${UI.esc(a.actor_name)}</span></div>
              <div class="small text-muted">${UI.esc(a.details || "")}</div>
            </div>
            <div class="small text-muted text-nowrap">${UI.esc((a.created_at || "").slice(0, 16).replace("T", " "))}</div>
          </div>`
          )
          .join("")
      : `<div class="empty-state py-4"><i class="bi bi-activity"></i><div>No activities recorded yet</div></div>`;
  }

  // -------------------- STUDENTS --------------------
  async function loadStudents(page = 1) {
    stuPage = page;
    const params = new URLSearchParams({ page, page_size: 12 });
    const s = document.getElementById("stu-search").value.trim();
    const b = document.getElementById("stu-filter-branch").value;
    const sem = document.getElementById("stu-filter-sem").value;
    const st = document.getElementById("stu-filter-status").value;
    if (s) params.set("search", s);
    if (b) params.set("branch_id", b);
    if (sem) params.set("semester_id", sem);
    if (st) params.set("approval_status", st);

    const data = await API.get(`/api/admin/students?${params.toString()}`);
    const tbl = document.getElementById("admin-students-table");
    tbl.innerHTML =
      `<thead><tr>
        <th>Student</th><th>Enrollment / Roll</th><th>Cohort</th><th>Attendance</th><th>Account Status</th><th class="text-end">Actions</th>
      </tr></thead><tbody>` +
      (data.items.length
        ? data.items
            .map((stu) => {
              const statusColor =
                stu.approval_status === "approved"
                  ? stu.is_active
                    ? "green"
                    : "red"
                  : stu.approval_status === "pending"
                  ? "yellow"
                  : "neutral";
              const statusLabel =
                stu.approval_status === "approved"
                  ? stu.is_active
                    ? "Active"
                    : "Deactivated"
                  : stu.approval_status;
              return `<tr>
                <td><div class="fw-semibold">${UI.esc(stu.full_name)}</div><div class="small text-muted">${UI.esc(stu.email)}</div></td>
                <td><div class="fw-semibold">${UI.esc(stu.enrollment_number)}</div><div class="small text-muted">Roll: ${UI.esc(stu.roll_number)}</div></td>
                <td>${UI.esc(stu.branch_code)} &bull; Sem ${UI.esc(stu.semester_number)} &bull; Sec ${UI.esc(stu.section_name)}</td>
                <td>${UI.indicatorPill(stu.attendance_indicator, `${stu.attendance_percentage}%`)}</td>
                <td>${UI.indicatorPill(statusColor, statusLabel)}</td>
                <td class="text-end text-nowrap">
                  <button class="btn btn-sm btn-outline-primary me-1" data-stu-view="${stu.id}" title="View Profile"><i class="bi bi-eye"></i></button>
                  <button class="btn btn-sm btn-outline-secondary me-1" data-stu-edit="${stu.id}" title="Edit"><i class="bi bi-pencil"></i></button>
                  ${
                    stu.approval_status === "pending"
                      ? `<button class="btn btn-sm btn-success me-1" data-stu-approve="${stu.id}" title="Approve"><i class="bi bi-check-lg"></i></button>
                         <button class="btn btn-sm btn-warning me-1" data-stu-reject="${stu.id}" title="Reject"><i class="bi bi-x-lg"></i></button>`
                      : stu.user_id
                      ? `<button class="btn btn-sm btn-outline-warning me-1" data-stu-toggle="${stu.id}" title="Toggle Active"><i class="bi bi-power"></i></button>`
                      : ""
                  }
                  <button class="btn btn-sm btn-outline-danger" data-stu-del="${stu.id}" title="Delete"><i class="bi bi-trash"></i></button>
                </td>
              </tr>`;
            })
            .join("")
        : UI.emptyState(6, "No students found matching your filters")) +
      `</tbody>`;

    UI.renderPagination("stu-pagination", data.page, data.page_size, data.total, loadStudents);

    // Wire row actions
    tbl.querySelectorAll("[data-stu-view]").forEach((btn) =>
      btn.addEventListener("click", async () => {
        const p = await API.get(`/api/admin/students/${btn.dataset.stuView}`);
        openModal(
          `Student Profile — ${p.full_name}`,
          `<div class="row g-3">
            <div class="col-6"><strong>Enrollment:</strong> ${UI.esc(p.enrollment_number)}</div>
            <div class="col-6"><strong>Roll No:</strong> ${UI.esc(p.roll_number)}</div>
            <div class="col-6"><strong>Email:</strong> ${UI.esc(p.email)}</div>
            <div class="col-6"><strong>Phone:</strong> ${UI.esc(p.phone || "-")}</div>
            <div class="col-4"><strong>Branch:</strong> ${UI.esc(p.branch_name)}</div>
            <div class="col-4"><strong>Semester:</strong> ${UI.esc(p.semester_name)}</div>
            <div class="col-4"><strong>Section:</strong> ${UI.esc(p.section_name)}</div>
            <div class="col-12 border-top pt-3 mt-3">
              <strong>Attendance Summary:</strong> ${p.overall.present}/${p.overall.total} classes (${p.overall.percentage}%) — ${UI.indicatorPill(p.overall.indicator, p.overall.status_label)}
            </div>
          </div>`
        );
      })
    );

    tbl.querySelectorAll("[data-stu-edit]").forEach((btn) =>
      btn.addEventListener("click", () => openStudentFormModal(data.items.find((x) => x.id === Number(btn.dataset.stuEdit))))
    );
    tbl.querySelectorAll("[data-stu-approve]").forEach((btn) =>
      btn.addEventListener("click", async () => {
        await API.post(`/api/admin/students/${btn.dataset.stuApprove}/approve`, {});
        UI.toast("Student registration approved.");
        loadStudents(stuPage);
      })
    );
    tbl.querySelectorAll("[data-stu-reject]").forEach((btn) =>
      btn.addEventListener("click", async () => {
        if (await UI.confirm("Reject Student", "Reject this student's registration request?")) {
          await API.post(`/api/admin/students/${btn.dataset.stuReject}/reject`, { reason: "Rejected by Admin" });
          UI.toast("Student rejected.", "warning");
          loadStudents(stuPage);
        }
      })
    );
    tbl.querySelectorAll("[data-stu-toggle]").forEach((btn) =>
      btn.addEventListener("click", async () => {
        const res = await API.post(`/api/admin/students/${btn.dataset.stuToggle}/toggle-active`, {});
        UI.toast(res.message);
        loadStudents(stuPage);
      })
    );
    tbl.querySelectorAll("[data-stu-del]").forEach((btn) =>
      btn.addEventListener("click", async () => {
        if (await UI.confirm("Delete Student", "This permanently removes the student record and attendance history.")) {
          await API.del(`/api/admin/students/${btn.dataset.stuDel}`);
          UI.toast("Student deleted.");
          loadStudents(stuPage);
        }
      })
    );
  }

  function openStudentFormModal(existing = null) {
    const branchList = cache.branches.map((b) => `<option value="${UI.esc(b.code)}">${UI.esc(b.name)}</option>`).join("");
    const semList = cache.semesters.map((s) => `<option value="${s.number}">${UI.esc(s.name)}</option>`).join("");
    const secList = cache.sections.map((s) => `<option value="${UI.esc(s.name)}"></option>`).join("");
    const clsOpts = `<option value="">Auto-match by Branch/Sem/Sec</option>` + cache.classes.map((c) => `<option value="${c.id}">${UI.esc(c.name)}</option>`).join("");

    openModal(
      existing ? "Edit Student" : "Add Student Record",
      `<form id="modal-student-form">
        <div class="row g-3">
          <div class="col-6"><label class="form-label small fw-semibold">Full Name</label><input class="form-control" id="ms-name" value="${UI.esc(existing?.full_name || "")}" required /></div>
          <div class="col-6"><label class="form-label small fw-semibold">Email (Optional)</label><input type="email" class="form-control" id="ms-email" value="${UI.esc(existing?.email || "")}" placeholder="Optional" /></div>
          <div class="col-4"><label class="form-label small fw-semibold">Enrollment No.</label><input class="form-control" id="ms-enr" value="${UI.esc(existing?.enrollment_number || "")}" required /></div>
          <div class="col-4"><label class="form-label small fw-semibold">Roll No.</label><input class="form-control" id="ms-roll" value="${UI.esc(existing?.roll_number || "")}" required /></div>
          <div class="col-4"><label class="form-label small fw-semibold">Phone</label><input class="form-control" id="ms-phone" value="${UI.esc(existing?.phone || "")}" /></div>
          <div class="col-4"><label class="form-label small fw-semibold">Branch</label><input class="form-control" id="ms-branch" list="ms-branch-list" value="${UI.esc(existing?.branch_code || "")}" placeholder="e.g. CSE" required /><datalist id="ms-branch-list">${branchList}</datalist></div>
          <div class="col-4"><label class="form-label small fw-semibold">Semester</label><input class="form-control" id="ms-sem" list="ms-sem-list" value="${UI.esc(existing ? String(existing.semester_number) : "")}" placeholder="e.g. 5" required /><datalist id="ms-sem-list">${semList}</datalist></div>
          <div class="col-4"><label class="form-label small fw-semibold">Section</label><input class="form-control" id="ms-sec" list="ms-sec-list" value="${UI.esc(existing?.section_name || "")}" placeholder="e.g. A" required /><datalist id="ms-sec-list">${secList}</datalist></div>
          <div class="col-12"><label class="form-label small fw-semibold">Assign Class</label><select class="form-select" id="ms-class">${clsOpts}</select></div>
          ${
            existing
              ? `${existing.user_id ? `<div class="col-12"><label class="form-label small fw-semibold">Reset Password (Optional — leave blank to keep current)</label><input type="password" class="form-control" id="ms-reset-pass" minlength="6" placeholder="Min 6 characters" /></div>` : ""}`
              : `<div class="col-12">
                  <div class="form-check">
                    <input class="form-check-input" type="checkbox" id="ms-create-login" />
                    <label class="form-check-label small fw-semibold" for="ms-create-login">Also create active login account immediately (leave unchecked if student will self-register &amp; verify)</label>
                  </div>
                </div>
                <div class="col-6 d-none" id="ms-pass-wrap"><label class="form-label small fw-semibold">Initial Password</label><input type="password" class="form-control" id="ms-pass" minlength="6" /></div>`
          }
        </div>
        <div class="text-end mt-4"><button type="submit" class="btn btn-primary fw-semibold">${existing ? "Save Changes" : "Create Student"}</button></div>
      </form>`
    );

    const chk = document.getElementById("ms-create-login");
    if (chk) {
      chk.addEventListener("change", () => {
        document.getElementById("ms-pass-wrap").classList.toggle("d-none", !chk.checked);
      });
    }

    document.getElementById("modal-student-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const emailVal = document.getElementById("ms-email").value.trim();
      const bVal = document.getElementById("ms-branch").value.trim();
      const semVal = document.getElementById("ms-sem").value.trim();
      const secVal = document.getElementById("ms-sec").value.trim();
      const body = {
        full_name: document.getElementById("ms-name").value.trim(),
        email: emailVal || null,
        enrollment_number: document.getElementById("ms-enr").value.trim(),
        roll_number: document.getElementById("ms-roll").value.trim(),
        phone: document.getElementById("ms-phone").value.trim() || null,
        class_id: document.getElementById("ms-class").value ? Number(document.getElementById("ms-class").value) : null,
      };
      try {
        if (existing) {
          const matchedB = cache.branches.find((b) => b.code.toLowerCase() === bVal.toLowerCase() || b.name.toLowerCase() === bVal.toLowerCase());
          const matchedSem = cache.semesters.find((s) => String(s.number) === semVal || s.name.toLowerCase() === semVal.toLowerCase());
          const matchedSec = cache.sections.find((s) => s.name.toLowerCase() === secVal.toLowerCase());
          if (matchedB) body.branch_id = matchedB.id;
          if (matchedSem) body.semester_id = matchedSem.id;
          if (matchedSec) body.section_id = matchedSec.id;
          const rp = document.getElementById("ms-reset-pass");
          if (rp && rp.value) body.password = rp.value;
          await API.put(`/api/admin/students/${existing.id}`, body);
          UI.toast("Student updated successfully.");
        } else {
          body.branch = bVal;
          body.semester = semVal;
          body.section = secVal;
          body.create_login_account = chk ? chk.checked : false;
          if (body.create_login_account) body.password = document.getElementById("ms-pass").value;
          await API.post("/api/admin/students", body);
          await refreshAcademicCache();
          UI.toast("Student created successfully.");
        }
        adminModal.hide();
        loadStudents(stuPage);
      } catch (err) {
        UI.toast(err.message, "error");
      }
    });
  }

  document.getElementById("stu-add-btn").addEventListener("click", () => openStudentFormModal(null));
  document.getElementById("stu-export-btn").addEventListener("click", () =>
    API.downloadFile("/api/admin/students/export", "students_export.xlsx").catch((e) => UI.toast(e.message, "error"))
  );
  document.getElementById("stu-import-input").addEventListener("change", async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    try {
      const res = await API.post("/api/admin/students/import", fd);
      UI.toast(`Imported ${res.imported} student(s), skipped ${res.skipped}.`, res.errors?.length ? "warning" : "success");
      if (res.errors?.length) openModal("Excel Import Notes", `<ul class="small text-danger">${res.errors.map((x) => `<li>${UI.esc(x)}</li>`).join("")}</ul>`);
      loadStudents(1);
    } catch (err) {
      UI.toast(err.message, "error");
    } finally {
      e.target.value = "";
    }
  });
  ["stu-search", "stu-filter-branch", "stu-filter-sem", "stu-filter-status"].forEach((id) => {
    const el = document.getElementById(id);
    el.addEventListener(id === "stu-search" ? "input" : "change", () => loadStudents(1));
  });

  // -------------------- TEACHERS --------------------
  async function loadTeachers() {
    const params = new URLSearchParams();
    const s = document.getElementById("teach-search").value.trim();
    const st = document.getElementById("teach-filter-status").value;
    if (s) params.set("search", s);
    if (st) params.set("approval_status", st);
    const items = await API.get(`/api/admin/teachers?${params.toString()}`);
    cache.teachers = items;

    const tbl = document.getElementById("admin-teachers-table");
    tbl.innerHTML =
      `<thead><tr>
        <th>Teacher</th><th>Employee ID</th><th>Department</th><th>Assignments</th><th>Status</th><th class="text-end">Actions</th>
      </tr></thead><tbody>` +
      (items.length
        ? items
            .map((t) => {
              const color = t.approval_status === "approved" ? (t.is_active ? "green" : "red") : t.approval_status === "pending" ? "yellow" : "red";
              const label = t.approval_status === "approved" ? (t.is_active ? "Active" : "Deactivated") : t.approval_status;
              const assignHtml = t.assignments.length
                ? t.assignments
                    .map(
                      (a) => `<span class="badge bg-light text-dark border me-1 mb-1">${UI.esc(a.class_name)} (${UI.esc(a.subject_code)}) <i class="bi bi-x text-danger ms-1" style="cursor:pointer" data-unassign="${a.id}"></i></span>`
                    )
                    .join("")
                : `<span class="text-muted small">None</span>`;
              return `<tr>
                <td><div class="fw-semibold">${UI.esc(t.full_name)}</div><div class="small text-muted">${UI.esc(t.email)}</div></td>
                <td class="fw-semibold">${UI.esc(t.employee_id)}</td>
                <td>${UI.esc(t.department)}</td>
                <td>${assignHtml}</td>
                <td>${UI.indicatorPill(color, label)}</td>
                <td class="text-end text-nowrap">
                  <button class="btn btn-sm btn-outline-primary me-1" data-t-view="${t.id}" title="Profile"><i class="bi bi-eye"></i></button>
                  <button class="btn btn-sm btn-outline-secondary me-1" data-t-edit="${t.id}" title="Edit"><i class="bi bi-pencil"></i></button>
                  ${
                    t.approval_status === "pending"
                      ? `<button class="btn btn-sm btn-success me-1" data-t-approve="${t.id}" title="Approve"><i class="bi bi-check-lg"></i></button>
                         <button class="btn btn-sm btn-warning me-1" data-t-reject="${t.id}" title="Reject"><i class="bi bi-x-lg"></i></button>`
                      : `<button class="btn btn-sm btn-outline-warning me-1" data-t-toggle="${t.id}" title="Activate/Deactivate"><i class="bi bi-power"></i></button>`
                  }
                  <button class="btn btn-sm btn-outline-danger" data-t-del="${t.id}" title="Delete"><i class="bi bi-trash"></i></button>
                </td>
              </tr>`;
            })
            .join("")
        : UI.emptyState(6, "No teachers found")) +
      `</tbody>`;

    tbl.querySelectorAll("[data-unassign]").forEach((x) =>
      x.addEventListener("click", async () => {
        await API.del(`/api/admin/assignments/${x.dataset.unassign}`);
        UI.toast("Assignment removed.");
        loadTeachers();
      })
    );
    tbl.querySelectorAll("[data-t-view]").forEach((btn) =>
      btn.addEventListener("click", async () => {
        const p = await API.get(`/api/admin/teachers/${btn.dataset.tView}`);
        openModal(
          `Teacher Profile — ${p.full_name}`,
          `<div class="row g-3">
            <div class="col-6"><strong>Employee ID:</strong> ${UI.esc(p.employee_id)}</div>
            <div class="col-6"><strong>Department:</strong> ${UI.esc(p.department)}</div>
            <div class="col-6"><strong>Email:</strong> ${UI.esc(p.email)}</div>
            <div class="col-6"><strong>Phone:</strong> ${UI.esc(p.phone || "-")}</div>
            <div class="col-6"><strong>Sessions Conducted:</strong> ${p.sessions_conducted}</div>
            <div class="col-6"><strong>Attendance Records Marked:</strong> ${p.records_marked}</div>
          </div>`
        );
      })
    );
    tbl.querySelectorAll("[data-t-edit]").forEach((btn) =>
      btn.addEventListener("click", () => openTeacherModal(items.find((x) => x.id === Number(btn.dataset.tEdit))))
    );
    tbl.querySelectorAll("[data-t-approve]").forEach((btn) =>
      btn.addEventListener("click", async () => {
        await API.post(`/api/admin/teachers/${btn.dataset.tApprove}/approve`, {});
        UI.toast("Teacher approved successfully.");
        loadTeachers();
      })
    );
    tbl.querySelectorAll("[data-t-reject]").forEach((btn) =>
      btn.addEventListener("click", async () => {
        if (await UI.confirm("Reject Teacher", "Reject this teacher's registration request?")) {
          await API.post(`/api/admin/teachers/${btn.dataset.tReject}/reject`, { reason: "Rejected by Admin" });
          UI.toast("Teacher rejected.", "warning");
          loadTeachers();
        }
      })
    );
    tbl.querySelectorAll("[data-t-toggle]").forEach((btn) =>
      btn.addEventListener("click", async () => {
        const res = await API.post(`/api/admin/teachers/${btn.dataset.tToggle}/toggle-active`, {});
        UI.toast(res.message);
        loadTeachers();
      })
    );
    tbl.querySelectorAll("[data-t-del]").forEach((btn) =>
      btn.addEventListener("click", async () => {
        if (await UI.confirm("Delete Teacher", "Permanently delete this teacher account?")) {
          await API.del(`/api/admin/teachers/${btn.dataset.tDel}`);
          UI.toast("Teacher deleted.");
          loadTeachers();
        }
      })
    );
  }

  function openTeacherModal(existing = null) {
    openModal(
      existing ? "Edit Teacher" : "Add Teacher",
      `<form id="modal-teacher-form">
        <div class="row g-3">
          <div class="col-6"><label class="form-label small fw-semibold">Full Name</label><input class="form-control" id="mt-name" value="${UI.esc(existing?.full_name || "")}" required /></div>
          <div class="col-6"><label class="form-label small fw-semibold">Employee ID</label><input class="form-control" id="mt-emp" value="${UI.esc(existing?.employee_id || "")}" required /></div>
          <div class="col-6"><label class="form-label small fw-semibold">Email</label><input type="email" class="form-control" id="mt-email" value="${UI.esc(existing?.email || "")}" required /></div>
          <div class="col-6"><label class="form-label small fw-semibold">Phone</label><input class="form-control" id="mt-phone" value="${UI.esc(existing?.phone || "")}" /></div>
          <div class="col-6"><label class="form-label small fw-semibold">Department</label><input class="form-control" id="mt-dept" value="${UI.esc(existing?.department || "")}" required /></div>
          <div class="col-6"><label class="form-label small fw-semibold">Designation</label><input class="form-control" id="mt-desig" value="${UI.esc(existing?.designation || "Assistant Professor")}" /></div>
          ${existing
            ? `<div class="col-12"><label class="form-label small fw-semibold">New Password (Optional — leave blank to keep current)</label><input type="password" class="form-control" id="mt-pass" minlength="6" placeholder="Enter new password to reset" /></div>`
            : `<div class="col-12"><label class="form-label small fw-semibold">Password</label><input type="password" class="form-control" id="mt-pass" minlength="6" required /></div>`}
        </div>
        <div class="text-end mt-4"><button type="submit" class="btn btn-primary fw-semibold">${existing ? "Save Changes" : "Add Teacher"}</button></div>
      </form>`
    );

    document.getElementById("modal-teacher-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const body = {
        full_name: document.getElementById("mt-name").value.trim(),
        employee_id: document.getElementById("mt-emp").value.trim(),
        email: document.getElementById("mt-email").value.trim(),
        phone: document.getElementById("mt-phone").value.trim() || null,
        department: document.getElementById("mt-dept").value.trim(),
        designation: document.getElementById("mt-desig").value.trim(),
      };
      try {
        if (existing) {
          const np = document.getElementById("mt-pass").value;
          if (np) body.password = np;
          await API.put(`/api/admin/teachers/${existing.id}`, body);
          UI.toast("Teacher updated.");
        } else {
          body.password = document.getElementById("mt-pass").value;
          await API.post("/api/admin/teachers", body);
          UI.toast("Teacher created.");
        }
        adminModal.hide();
        loadTeachers();
      } catch (err) {
        UI.toast(err.message, "error");
      }
    });
  }

  document.getElementById("teach-add-btn").addEventListener("click", () => openTeacherModal(null));
  document.getElementById("teach-assign-btn").addEventListener("click", async () => {
    const teachers = await API.get("/api/admin/teachers?approval_status=approved");
    openModal(
      "Assign Class & Subject to Teacher",
      `<form id="modal-assign-form">
        <div class="mb-3"><label class="form-label small fw-semibold">Teacher</label>
          <select class="form-select" id="ma-teacher" required>${teachers.map((t) => `<option value="${t.id}">${UI.esc(t.full_name)} (${UI.esc(t.employee_id)})</option>`).join("")}</select>
        </div>
        <div class="mb-3"><label class="form-label small fw-semibold">Class</label>
          <select class="form-select" id="ma-class" required>${cache.classes.map((c) => `<option value="${c.id}">${UI.esc(c.name)}</option>`).join("")}</select>
        </div>
        <div class="mb-3"><label class="form-label small fw-semibold">Subject</label>
          <select class="form-select" id="ma-subject" required>${cache.subjects.map((s) => `<option value="${s.id}">${UI.esc(s.code)} - ${UI.esc(s.name)}</option>`).join("")}</select>
        </div>
        <div class="text-end"><button type="submit" class="btn btn-primary fw-semibold">Assign</button></div>
      </form>`
    );
    document.getElementById("modal-assign-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await API.post("/api/admin/assignments", {
          teacher_id: Number(document.getElementById("ma-teacher").value),
          class_id: Number(document.getElementById("ma-class").value),
          subject_id: Number(document.getElementById("ma-subject").value),
        });
        UI.toast("Teacher assigned successfully.");
        adminModal.hide();
        loadTeachers();
      } catch (err) {
        UI.toast(err.message, "error");
      }
    });
  });
  document.getElementById("teach-search").addEventListener("input", loadTeachers);
  document.getElementById("teach-filter-status").addEventListener("change", loadTeachers);

  // -------------------- ACADEMICS --------------------
  document.querySelectorAll("#academics-subtabs button").forEach((b) =>
    b.addEventListener("click", () => {
      document.querySelectorAll("#academics-subtabs button").forEach((x) => x.classList.remove("active"));
      b.classList.add("active");
      loadAcademicSubtab(b.dataset.sub);
    })
  );

  async function loadAcademicSubtab(sub) {
    currentAcademicSubtab = sub;
    await refreshAcademicCache();
    const panel = document.getElementById("academics-panel");

    if (sub === "classes") {
      panel.innerHTML = `
        <div class="saas-card-header"><h5 class="saas-card-title">Classes</h5><button class="btn btn-primary btn-sm" id="add-class-btn"><i class="bi bi-plus-lg me-1"></i>Add Class</button></div>
        <table class="table-modern"><thead><tr><th>Class Name</th><th>Branch</th><th>Semester</th><th>Section</th><th>Students</th><th>Year</th><th class="text-end">Action</th></tr></thead><tbody>
          ${cache.classes.length ? cache.classes.map((c) => `<tr><td class="fw-semibold">${UI.esc(c.name)}</td><td>${UI.esc(c.branch_code)}</td><td>${UI.esc(c.semester_name)}</td><td>${UI.esc(c.section_name)}</td><td>${c.student_count}</td><td>${UI.esc(c.academic_year)}</td><td class="text-end"><button class="btn btn-sm btn-outline-danger" data-del-class="${c.id}"><i class="bi bi-trash"></i></button></td></tr>`).join("") : UI.emptyState(7, "No classes created yet")}
        </tbody></table>`;
      document.getElementById("add-class-btn").addEventListener("click", () => {
        openModal("Create Class", `<form id="f-cls">
          <div class="mb-3"><label class="form-label small fw-semibold">Branch</label><select class="form-select" id="fc-b" required>${cache.branches.map((b) => `<option value="${b.id}">${UI.esc(b.name)}</option>`).join("")}</select></div>
          <div class="mb-3"><label class="form-label small fw-semibold">Semester</label><select class="form-select" id="fc-sem" required>${cache.semesters.map((s) => `<option value="${s.id}">${UI.esc(s.name)}</option>`).join("")}</select></div>
          <div class="mb-3"><label class="form-label small fw-semibold">Section</label><select class="form-select" id="fc-sec" required>${cache.sections.map((s) => `<option value="${s.id}">${UI.esc(s.name)}</option>`).join("")}</select></div>
          <div class="mb-3"><label class="form-label small fw-semibold">Academic Year</label><input class="form-control" id="fc-yr" value="2026-27" required /></div>
          <div class="mb-3"><label class="form-label small fw-semibold">Custom Class Name (Optional)</label><input class="form-control" id="fc-name" placeholder="Auto-generated if blank" /></div>
          <button class="btn btn-primary w-100" type="submit">Create Class</button></form>`);
        document.getElementById("f-cls").addEventListener("submit", async (e) => {
          e.preventDefault();
          try {
            await API.post("/api/admin/classes", {
              branch_id: Number(document.getElementById("fc-b").value),
              semester_id: Number(document.getElementById("fc-sem").value),
              section_id: Number(document.getElementById("fc-sec").value),
              academic_year: document.getElementById("fc-yr").value.trim(),
              name: document.getElementById("fc-name").value.trim() || null,
            });
            adminModal.hide();
            UI.toast("Class created.");
            loadAcademicSubtab("classes");
          } catch (err) { UI.toast(err.message, "error"); }
        });
      });
      panel.querySelectorAll("[data-del-class]").forEach((b) => b.addEventListener("click", async () => {
        if (await UI.confirm("Delete Class", "Delete this class and its enrollments?")) {
          await API.del(`/api/admin/classes/${b.dataset.delClass}`);
          loadAcademicSubtab("classes");
        }
      }));
    } else if (sub === "subjects") {
      panel.innerHTML = `
        <div class="saas-card-header"><h5 class="saas-card-title">Subjects</h5><button class="btn btn-primary btn-sm" id="add-subj-btn"><i class="bi bi-plus-lg me-1"></i>Add Subject</button></div>
        <table class="table-modern"><thead><tr><th>Code</th><th>Subject Name</th><th>Branch</th><th>Semester</th><th>Credits</th><th class="text-end">Action</th></tr></thead><tbody>
          ${cache.subjects.length ? cache.subjects.map((s) => `<tr><td class="fw-semibold">${UI.esc(s.code)}</td><td>${UI.esc(s.name)}</td><td>${UI.esc(s.branch_code)}</td><td>${UI.esc(s.semester_name)}</td><td>${s.credits}</td><td class="text-end"><button class="btn btn-sm btn-outline-danger" data-del-subj="${s.id}"><i class="bi bi-trash"></i></button></td></tr>`).join("") : UI.emptyState(6, "No subjects created yet")}
        </tbody></table>`;
      document.getElementById("add-subj-btn").addEventListener("click", () => {
        openModal("Add Subject", `<form id="f-subj">
          <div class="row g-3">
            <div class="col-4"><label class="form-label small fw-semibold">Code</label><input class="form-control" id="fs-code" placeholder="CS301" required /></div>
            <div class="col-8"><label class="form-label small fw-semibold">Subject Name</label><input class="form-control" id="fs-name" required /></div>
            <div class="col-5"><label class="form-label small fw-semibold">Branch</label><select class="form-select" id="fs-b" required>${cache.branches.map((b) => `<option value="${b.id}">${UI.esc(b.name)}</option>`).join("")}</select></div>
            <div class="col-5"><label class="form-label small fw-semibold">Semester</label><select class="form-select" id="fs-sem" required>${cache.semesters.map((s) => `<option value="${s.id}">${UI.esc(s.name)}</option>`).join("")}</select></div>
            <div class="col-2"><label class="form-label small fw-semibold">Credits</label><input type="number" class="form-control" id="fs-cred" value="4" min="1" max="10" required /></div>
          </div><button class="btn btn-primary w-100 mt-3" type="submit">Save Subject</button></form>`);
        document.getElementById("f-subj").addEventListener("submit", async (e) => {
          e.preventDefault();
          try {
            await API.post("/api/admin/subjects", {
              code: document.getElementById("fs-code").value.trim(),
              name: document.getElementById("fs-name").value.trim(),
              branch_id: Number(document.getElementById("fs-b").value),
              semester_id: Number(document.getElementById("fs-sem").value),
              credits: Number(document.getElementById("fs-cred").value),
            });
            adminModal.hide();
            UI.toast("Subject added.");
            loadAcademicSubtab("subjects");
          } catch (err) { UI.toast(err.message, "error"); }
        });
      });
      panel.querySelectorAll("[data-del-subj]").forEach((b) => b.addEventListener("click", async () => {
        if (await UI.confirm("Delete Subject", "Delete this subject?")) {
          await API.del(`/api/admin/subjects/${b.dataset.delSubj}`);
          loadAcademicSubtab("subjects");
        }
      }));
    } else if (sub === "branches") {
      panel.innerHTML = `
        <div class="saas-card-header"><h5 class="saas-card-title">Branches</h5><button class="btn btn-primary btn-sm" id="add-branch-btn"><i class="bi bi-plus-lg me-1"></i>Add Branch</button></div>
        <table class="table-modern"><thead><tr><th>Code</th><th>Branch Name</th><th>Description</th><th class="text-end">Action</th></tr></thead><tbody>
          ${cache.branches.length ? cache.branches.map((b) => `<tr><td class="fw-semibold">${UI.esc(b.code)}</td><td>${UI.esc(b.name)}</td><td>${UI.esc(b.description || "-")}</td><td class="text-end"><button class="btn btn-sm btn-outline-danger" data-del-br="${b.id}"><i class="bi bi-trash"></i></button></td></tr>`).join("") : UI.emptyState(4, "No branches added")}
        </tbody></table>`;
      document.getElementById("add-branch-btn").addEventListener("click", () => {
        openModal("Add Branch", `<form id="f-br">
          <div class="mb-3"><label class="form-label small fw-semibold">Code</label><input class="form-control" id="fb-code" placeholder="CSE" required /></div>
          <div class="mb-3"><label class="form-label small fw-semibold">Name</label><input class="form-control" id="fb-name" placeholder="Computer Science & Engineering" required /></div>
          <div class="mb-3"><label class="form-label small fw-semibold">Description</label><input class="form-control" id="fb-desc" /></div>
          <button class="btn btn-primary w-100" type="submit">Create Branch</button></form>`);
        document.getElementById("f-br").addEventListener("submit", async (e) => {
          e.preventDefault();
          try {
            await API.post("/api/admin/branches", {
              code: document.getElementById("fb-code").value.trim(),
              name: document.getElementById("fb-name").value.trim(),
              description: document.getElementById("fb-desc").value.trim() || null,
            });
            adminModal.hide();
            UI.toast("Branch added.");
            loadAcademicSubtab("branches");
          } catch (err) { UI.toast(err.message, "error"); }
        });
      });
      panel.querySelectorAll("[data-del-br]").forEach((b) => b.addEventListener("click", async () => {
        try {
          await API.del(`/api/admin/branches/${b.dataset.delBr}`);
          loadAcademicSubtab("branches");
        } catch (err) { UI.toast(err.message, "error"); }
      }));
    } else if (sub === "semesters") {
      panel.innerHTML = `
        <div class="row g-4">
          <div class="col-6">
            <div class="d-flex justify-content-between mb-2"><h6 class="fw-bold">Semesters</h6><button class="btn btn-sm btn-primary" id="add-sem-btn">+ Add Semester</button></div>
            <table class="table-modern"><thead><tr><th>#</th><th>Name</th><th class="text-end">Del</th></tr></thead><tbody>
              ${cache.semesters.length ? cache.semesters.map((s) => `<tr><td>${s.number}</td><td>${UI.esc(s.name)}</td><td class="text-end"><button class="btn btn-sm btn-outline-danger" data-del-sem="${s.id}"><i class="bi bi-trash"></i></button></td></tr>`).join("") : UI.emptyState(3, "No semesters")}
            </tbody></table>
          </div>
          <div class="col-6">
            <div class="d-flex justify-content-between mb-2"><h6 class="fw-bold">Sections</h6><button class="btn btn-sm btn-primary" id="add-sec-btn">+ Add Section</button></div>
            <table class="table-modern"><thead><tr><th>Section</th><th class="text-end">Del</th></tr></thead><tbody>
              ${cache.sections.length ? cache.sections.map((s) => `<tr><td class="fw-semibold">${UI.esc(s.name)}</td><td class="text-end"><button class="btn btn-sm btn-outline-danger" data-del-sec="${s.id}"><i class="bi bi-trash"></i></button></td></tr>`).join("") : UI.emptyState(2, "No sections")}
            </tbody></table>
          </div>
        </div>`;
      document.getElementById("add-sem-btn").addEventListener("click", () => {
        openModal("Add Semester", `<form id="f-sem"><div class="mb-3"><label class="form-label small fw-semibold">Number</label><input type="number" class="form-control" id="fsem-num" min="1" max="12" required /></div><div class="mb-3"><label class="form-label small fw-semibold">Name</label><input class="form-control" id="fsem-name" placeholder="Semester 1" required /></div><button class="btn btn-primary w-100">Save</button></form>`);
        document.getElementById("f-sem").addEventListener("submit", async (e) => {
          e.preventDefault();
          try {
            await API.post("/api/admin/semesters", { number: Number(document.getElementById("fsem-num").value), name: document.getElementById("fsem-name").value.trim() });
            adminModal.hide();
            loadAcademicSubtab("semesters");
          } catch (err) { UI.toast(err.message, "error"); }
        });
      });
      document.getElementById("add-sec-btn").addEventListener("click", () => {
        openModal("Add Section", `<form id="f-sec"><div class="mb-3"><label class="form-label small fw-semibold">Section Name</label><input class="form-control" id="fsec-name" placeholder="A" required /></div><button class="btn btn-primary w-100">Save</button></form>`);
        document.getElementById("f-sec").addEventListener("submit", async (e) => {
          e.preventDefault();
          try {
            await API.post("/api/admin/sections", { name: document.getElementById("fsec-name").value.trim() });
            adminModal.hide();
            loadAcademicSubtab("semesters");
          } catch (err) { UI.toast(err.message, "error"); }
        });
      });
      panel.querySelectorAll("[data-del-sem]").forEach((b) => b.addEventListener("click", async () => { try { await API.del(`/api/admin/semesters/${b.dataset.delSem}`); loadAcademicSubtab("semesters"); } catch (err) { UI.toast(err.message, "error"); } }));
      panel.querySelectorAll("[data-del-sec]").forEach((b) => b.addEventListener("click", async () => { try { await API.del(`/api/admin/sections/${b.dataset.delSec}`); loadAcademicSubtab("semesters"); } catch (err) { UI.toast(err.message, "error"); } }));
    } else if (sub === "holidays") {
      const holidays = await API.get("/api/admin/holidays");
      panel.innerHTML = `
        <div class="saas-card-header"><h5 class="saas-card-title">Institutional Holidays</h5><button class="btn btn-primary btn-sm" id="add-hol-btn">+ Add Holiday</button></div>
        <table class="table-modern"><thead><tr><th>Date</th><th>Title</th><th>Description</th><th class="text-end">Action</th></tr></thead><tbody>
          ${holidays.length ? holidays.map((h) => `<tr><td class="fw-semibold">${UI.esc(h.date)}</td><td>${UI.esc(h.title)}</td><td>${UI.esc(h.description || "-")}</td><td class="text-end"><button class="btn btn-sm btn-outline-danger" data-del-hol="${h.id}"><i class="bi bi-trash"></i></button></td></tr>`).join("") : UI.emptyState(4, "No holidays scheduled")}
        </tbody></table>`;
      document.getElementById("add-hol-btn").addEventListener("click", () => {
        openModal("Add Holiday", `<form id="f-hol"><div class="mb-3"><label class="form-label small fw-semibold">Date</label><input type="date" class="form-control" id="fh-date" required /></div><div class="mb-3"><label class="form-label small fw-semibold">Title</label><input class="form-control" id="fh-title" required /></div><div class="mb-3"><label class="form-label small fw-semibold">Description</label><input class="form-control" id="fh-desc" /></div><button class="btn btn-primary w-100">Save Holiday</button></form>`);
        document.getElementById("f-hol").addEventListener("submit", async (e) => {
          e.preventDefault();
          try {
            await API.post("/api/admin/holidays", { date: document.getElementById("fh-date").value, title: document.getElementById("fh-title").value.trim(), description: document.getElementById("fh-desc").value.trim() || null });
            adminModal.hide();
            loadAcademicSubtab("holidays");
          } catch (err) { UI.toast(err.message, "error"); }
        });
      });
      panel.querySelectorAll("[data-del-hol]").forEach((b) => b.addEventListener("click", async () => { await API.del(`/api/admin/holidays/${b.dataset.delHol}`); loadAcademicSubtab("holidays"); }));
    }
  }

  // -------------------- ALL ATTENDANCE --------------------
  async function loadAllAttendance(page = 1) {
    attPage = page;
    const p = new URLSearchParams({ page, page_size: 15 });
    const c = document.getElementById("att-filter-class").value;
    const s = document.getElementById("att-filter-subject").value;
    const sd = document.getElementById("att-filter-start").value;
    const ed = document.getElementById("att-filter-end").value;
    if (c) p.set("class_id", c);
    if (s) p.set("subject_id", s);
    if (sd) p.set("start_date", sd);
    if (ed) p.set("end_date", ed);

    const data = await API.get(`/api/admin/attendance?${p.toString()}`);
    document.getElementById("admin-attendance-table").innerHTML =
      `<thead><tr><th>Date</th><th>Student</th><th>Enrollment</th><th>Class</th><th>Subject</th><th>Marked By</th><th>Status</th></tr></thead><tbody>` +
      (data.items.length
        ? data.items
            .map(
              (r) => `<tr>
                <td>${UI.esc(r.date)}</td>
                <td class="fw-semibold">${UI.esc(r.student_name)}</td>
                <td>${UI.esc(r.enrollment_number)}</td>
                <td>${UI.esc(r.class_name)}</td>
                <td>${UI.esc(r.subject_name)}</td>
                <td>${UI.esc(r.teacher_name)}</td>
                <td>${UI.indicatorPill(r.status === "present" ? "green" : "red", r.status.toUpperCase())}</td>
              </tr>`
            )
            .join("")
        : UI.emptyState(7, "No attendance records found")) +
      `</tbody>`;
    UI.renderPagination("att-pagination", data.page, data.page_size, data.total, loadAllAttendance);
  }
  document.getElementById("att-filter-apply").addEventListener("click", () => loadAllAttendance(1));

  // -------------------- REPORTS --------------------
  function getReportParams() {
    const p = new URLSearchParams({ report_type: document.getElementById("rep-type").value });
    const c = document.getElementById("rep-class").value;
    const s = document.getElementById("rep-subject").value;
    const sd = document.getElementById("rep-start").value;
    const ed = document.getElementById("rep-end").value;
    const q = document.getElementById("rep-search").value.trim();
    if (c) p.set("class_id", c);
    if (s) p.set("subject_id", s);
    if (sd) p.set("start_date", sd);
    if (ed) p.set("end_date", ed);
    if (q) p.set("search", q);
    if (repSortBy) {
      p.set("sort_by", repSortBy);
      p.set("sort_dir", repSortDir);
    }
    return p.toString();
  }

  async function loadReportPreview() {
    const data = await API.get(`/api/reports/data?${getReportParams()}`);
    document.getElementById("rep-summary-pills").innerHTML = `
      <span class="status-pill blue">Records: ${data.summary.total_records}</span>
      <span class="status-pill green">Present: ${data.summary.present}</span>
      <span class="status-pill red">Absent: ${data.summary.absent}</span>
      <span class="status-pill neutral">Rate: ${data.summary.percentage}%</span>`;
    const tbl = document.getElementById("rep-table");
    if (!data.columns.length || !data.rows.length) {
      tbl.innerHTML = `<tbody>${UI.emptyState(6, "No attendance records matched the report filters")}</tbody>`;
      return;
    }
    tbl.innerHTML =
      `<thead><tr>${data.columns
        .map((c) => `<th style="cursor:pointer" data-sort="${c.key}">${UI.esc(c.label)} <i class="bi bi-arrow-down-up small"></i></th>`)
        .join("")}</tr></thead><tbody>` +
      data.rows.map((r) => `<tr>${data.columns.map((c) => `<td>${UI.esc(r[c.key])}</td>`).join("")}</tr>`).join("") +
      `</tbody>`;
    tbl.querySelectorAll("th[data-sort]").forEach((th) =>
      th.addEventListener("click", () => {
        const col = th.dataset.sort;
        repSortDir = repSortBy === col && repSortDir === "desc" ? "asc" : "desc";
        repSortBy = col;
        loadReportPreview();
      })
    );
  }
  document.getElementById("rep-generate-btn").addEventListener("click", loadReportPreview);
  document.getElementById("rep-pdf-btn").addEventListener("click", () =>
    API.downloadFile(`/api/reports/pdf?${getReportParams()}`, "report.pdf").catch((e) => UI.toast(e.message, "error"))
  );
  document.getElementById("rep-excel-btn").addEventListener("click", () =>
    API.downloadFile(`/api/reports/excel?${getReportParams()}`, "report.xlsx").catch((e) => UI.toast(e.message, "error"))
  );

  // -------------------- ANNOUNCEMENTS --------------------
  async function loadAnnouncementsFeed() {
    const data = await API.get("/api/notifications");
    document.getElementById("admin-notifications-feed").innerHTML = data.items.length
      ? data.items
          .map(
            (n) => `<div class="p-3 border rounded-3 mb-2 ${n.is_read ? "" : "bg-light border-primary-subtle"}">
              <div class="d-flex justify-content-between"><strong>${UI.esc(n.title)}</strong><span class="badge bg-secondary">${UI.esc(n.category)}</span></div>
              <div class="small text-secondary mt-1">${UI.esc(n.message)}</div>
            </div>`
          )
          .join("")
      : `<div class="empty-state"><i class="bi bi-bell"></i><div>No notifications</div></div>`;
  }
  document.getElementById("announcement-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await API.post("/api/notifications/announcements", {
        target_role: document.getElementById("ann-target").value,
        title: document.getElementById("ann-title").value.trim(),
        message: document.getElementById("ann-message").value.trim(),
      });
      UI.toast(res.message);
      e.target.reset();
    } catch (err) {
      UI.toast(err.message, "error");
    }
  });

  // -------------------- ACTIVITY LOGS --------------------
  async function loadActivityLogs(page = 1) {
    logPage = page;
    const p = new URLSearchParams({ page, page_size: 18 });
    const q = document.getElementById("log-search").value.trim();
    const role = document.getElementById("log-role").value;
    if (q) p.set("search", q);
    if (role) p.set("role", role);
    const data = await API.get(`/api/admin/logs?${p.toString()}`);
    document.getElementById("admin-logs-table").innerHTML =
      `<thead><tr><th>Timestamp</th><th>Actor</th><th>Role</th><th>Action</th><th>Details</th></tr></thead><tbody>` +
      (data.items.length
        ? data.items
            .map(
              (l) => `<tr>
                <td class="text-nowrap small">${UI.esc((l.created_at || "").slice(0, 19).replace("T", " "))}</td>
                <td class="fw-semibold">${UI.esc(l.actor_name)}</td>
                <td><span class="badge bg-light text-dark border">${UI.esc(l.actor_role)}</span></td>
                <td><code>${UI.esc(l.action)}</code></td>
                <td class="small text-secondary">${UI.esc(l.details || "-")}</td>
              </tr>`
            )
            .join("")
        : UI.emptyState(5, "No activity logs found")) +
      `</tbody>`;
    UI.renderPagination("log-pagination", data.page, data.page_size, data.total, loadActivityLogs);
  }
  document.getElementById("log-filter-btn").addEventListener("click", () => loadActivityLogs(1));

  // -------------------- SETTINGS --------------------
  async function loadSettings() {
    const s = await API.get("/api/admin/settings");
    document.getElementById("set-inst-name").value = s.institution_name || "";
    document.getElementById("set-threshold").value = s.attendance_threshold || 75;
    document.getElementById("set-margin").value = s.near_threshold_margin || 5;
    document.getElementById("set-year").value = s.academic_year || "2026-27";
  }
  document.getElementById("settings-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await API.put("/api/admin/settings", {
        institution_name: document.getElementById("set-inst-name").value.trim(),
        attendance_threshold: Number(document.getElementById("set-threshold").value),
        near_threshold_margin: Number(document.getElementById("set-margin").value),
        academic_year: document.getElementById("set-year").value.trim(),
      });
      UI.toast("System settings updated.");
    } catch (err) {
      UI.toast(err.message, "error");
    }
  });
  document.getElementById("admin-password-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await API.post("/api/auth/change-password", {
        current_password: document.getElementById("adm-cur-pass").value,
        new_password: document.getElementById("adm-new-pass").value,
        confirm_password: document.getElementById("adm-conf-pass").value,
      });
      UI.toast(res.message);
      e.target.reset();
    } catch (err) {
      UI.toast(err.message, "error");
    }
  });

  await refreshAcademicCache();
  await loadDashboard();
})();
