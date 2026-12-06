(() => {
  // If already logged in, redirect to role dashboard
  const existingUser = API.getUser();
  if (API.getToken() && existingUser && existingUser.role) {
    window.location.href = `/pages/${existingUser.role}.html`;
    return;
  }

  let currentRole = "admin";
  let currentMode = "login";
  let adminView = "login"; // login | reset | recovery

  const roleBtns = document.querySelectorAll("#role-selector .role-pill-btn");
  const modeTabs = document.getElementById("auth-mode-tabs");
  const modeBtns = document.querySelectorAll("#auth-mode-tabs .auth-mode-btn");
  const adminOtpForm = document.getElementById("admin-otp-login-form");
  const adminResetForm = document.getElementById("admin-reset-form");
  const adminRecoveryForm = document.getElementById("admin-recovery-form");
  const loginForm = document.getElementById("login-form");
  const teacherRegForm = document.getElementById("teacher-register-form");
  const studentRegForm = document.getElementById("student-register-form");
  const alertBox = document.getElementById("auth-alert");

  const showAlert = (msg, type = "danger") => {
    alertBox.className = `alert alert-${type}`;
    alertBox.textContent = msg;
    alertBox.classList.remove("d-none");
  };

  const clearAlert = () => {
    alertBox.classList.add("d-none");
  };

  const renderForms = () => {
    clearAlert();
    modeTabs.style.display = currentRole === "admin" ? "none" : "flex";
    if (currentRole === "admin") currentMode = "login";

    modeBtns.forEach((b) => b.classList.toggle("active", b.dataset.mode === currentMode));

    adminOtpForm.classList.add("d-none");
    adminResetForm.classList.add("d-none");
    adminRecoveryForm.classList.add("d-none");
    loginForm.classList.add("d-none");
    teacherRegForm.classList.add("d-none");
    studentRegForm.classList.add("d-none");

    if (currentRole === "admin") {
      if (adminView === "reset") {
        adminResetForm.classList.remove("d-none");
      } else if (adminView === "recovery") {
        adminRecoveryForm.classList.remove("d-none");
      } else {
        adminOtpForm.classList.remove("d-none");
      }
      return;
    }

    if (currentMode === "login") {
      loginForm.classList.remove("d-none");
      const titles = {
        teacher: ["Teacher Sign In", "Sign in using your Employee ID and password.", "Employee ID", "EMP-101"],
        student: ["Student Sign In", "Sign in using your Enrollment Number and password.", "Enrollment Number", "ENR2026001"],
      };
      document.getElementById("login-heading").textContent = titles[currentRole][0];
      document.getElementById("login-sub").textContent = titles[currentRole][1];
      document.getElementById("login-id-label").textContent = titles[currentRole][2];
      const idInput = document.getElementById("login-identifier");
      idInput.placeholder = titles[currentRole][3];
      idInput.value = "";
    } else if (currentRole === "teacher") {
      teacherRegForm.classList.remove("d-none");
    } else if (currentRole === "student") {
      studentRegForm.classList.remove("d-none");
    }
  };

  roleBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      roleBtns.forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      currentRole = btn.dataset.role;
      adminView = "login";
      renderForms();
    });
  });

  modeBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      currentMode = btn.dataset.mode;
      renderForms();
    });
  });

  // Load metadata for student registration dropdowns
  const loadMetadata = async () => {
    try {
      const meta = await API.get("/api/auth/metadata", { loader: false, skipAuthRedirect: true });
      const inst = document.getElementById("institution-label");
      if (inst && meta.institution_name) inst.textContent = meta.institution_name;

      const fillDatalist = (id, items, valFn) => {
        const dl = document.getElementById(id);
        if (!dl) return;
        dl.innerHTML = items.map((i) => `<option value="${UI.esc(valFn(i))}"></option>`).join("");
      };
      fillDatalist("sr-branch-list", meta.branches, (b) => b.code);
      fillDatalist("sr-semester-list", meta.semesters, (s) => String(s.number));
      fillDatalist("sr-section-list", meta.sections, (sec) => sec.name);
    } catch {}
  };
  loadMetadata();

  // Admin Phone + Password + OTP Sign In
  const sendAdminLoginOtp = async () => {
    clearAlert();
    const phone = document.getElementById("adm-phone").value.trim();
    const password = document.getElementById("adm-password").value;
    if (!phone || !password) {
      return showAlert("Please enter both Admin mobile number and password.");
    }
    try {
      const res = await API.post(
        "/api/auth/admin/send-login-otp",
        { phone, password },
        { skipAuthRedirect: true }
      );
      document.getElementById("admin-step-1").classList.add("d-none");
      document.getElementById("admin-step-2").classList.remove("d-none");
      document.getElementById("adm-otp").value = "";
      document.getElementById("adm-otp").focus();

      const otpNote = res.dev_otp
        ? `${res.message} [Local Dev Mode OTP: ${res.dev_otp}]`
        : res.message;
      const otpBox = document.getElementById("adm-dev-otp-box");
      if (otpBox) {
        otpBox.textContent = otpNote;
        otpBox.classList.remove("d-none");
      }
      showAlert(otpNote, "info");
    } catch (err) {
      showAlert(err.message, "danger");
    }
  };

  document.getElementById("adm-send-otp-btn").addEventListener("click", sendAdminLoginOtp);
  document.getElementById("adm-resend-otp-btn").addEventListener("click", sendAdminLoginOtp);
  document.getElementById("adm-back-btn").addEventListener("click", () => {
    clearAlert();
    const otpBox = document.getElementById("adm-dev-otp-box");
    if (otpBox) otpBox.classList.add("d-none");
    document.getElementById("admin-step-2").classList.add("d-none");
    document.getElementById("admin-step-1").classList.remove("d-none");
  });

  adminOtpForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    clearAlert();
    const step2Visible = !document.getElementById("admin-step-2").classList.contains("d-none");
    if (!step2Visible) {
      await sendAdminLoginOtp();
      return;
    }
    const phone = document.getElementById("adm-phone").value.trim();
    const otp = document.getElementById("adm-otp").value.trim();
    if (!/^\d{6}$/.test(otp)) {
      return showAlert("Please enter the 6-digit OTP.");
    }
    try {
      const data = await API.post(
        "/api/auth/admin/verify-login-otp",
        { phone, otp },
        { skipAuthRedirect: true }
      );
      API.setSession(data.access_token, data.user);
      window.location.href = `/pages/${data.user.role}.html`;
    } catch (err) {
      showAlert(err.message, "danger");
    }
  });

  // Admin Set / Reset Password via OTP
  document.getElementById("adm-open-reset-btn").addEventListener("click", () => {
    adminView = "reset";
    const typedPhone = document.getElementById("adm-phone").value.trim();
    if (typedPhone) document.getElementById("adm-reset-phone").value = typedPhone;
    document.getElementById("adm-reset-fields").classList.add("d-none");
    renderForms();
  });

  document.getElementById("adm-back-to-login-btn").addEventListener("click", () => {
    adminView = "login";
    renderForms();
  });

  // Admin Recover via Recovery Gmail OTP
  document.getElementById("adm-open-recovery-btn").addEventListener("click", () => {
    adminView = "recovery";
    document.getElementById("adm-rec-fields").classList.add("d-none");
    renderForms();
  });

  document.getElementById("adm-rec-back-btn").addEventListener("click", () => {
    adminView = "login";
    renderForms();
  });

  document.getElementById("adm-send-rec-otp-btn").addEventListener("click", async () => {
    clearAlert();
    const recovery_email = document.getElementById("adm-rec-email").value.trim();
    if (!recovery_email) return showAlert("Please enter your Recovery Gmail address.");
    try {
      const res = await API.post(
        "/api/auth/admin/send-recovery-email-otp",
        { recovery_email },
        { skipAuthRedirect: true }
      );
      document.getElementById("adm-rec-fields").classList.remove("d-none");
      const otpNote = res.dev_otp
        ? `${res.message} [Local Dev Mode OTP: ${res.dev_otp}]`
        : res.message;
      showAlert(otpNote, "info");
    } catch (err) {
      showAlert(err.message, "danger");
    }
  });

  adminRecoveryForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    clearAlert();
    const recovery_email = document.getElementById("adm-rec-email").value.trim();
    const otp = document.getElementById("adm-rec-otp").value.trim();
    const new_phone = document.getElementById("adm-rec-phone").value.trim() || null;
    const new_password = document.getElementById("adm-rec-pass").value;
    const confirm_password = document.getElementById("adm-rec-conf").value;
    if (new_password !== confirm_password) {
      return showAlert("New password and confirm password do not match.");
    }
    try {
      const res = await API.post(
        "/api/auth/admin/reset-via-recovery-email",
        { recovery_email, otp, new_password, confirm_password, new_phone },
        { skipAuthRedirect: true }
      );
      adminRecoveryForm.reset();
      adminView = "login";
      if (res.phone) document.getElementById("adm-phone").value = res.phone;
      renderForms();
      showAlert(res.message, "success");
    } catch (err) {
      showAlert(err.message, "danger");
    }
  });

  document.getElementById("adm-send-reset-otp-btn").addEventListener("click", async () => {
    clearAlert();
    const phone = document.getElementById("adm-reset-phone").value.trim();
    if (!phone) return showAlert("Please enter your Admin mobile number.");
    try {
      const res = await API.post(
        "/api/auth/admin/send-reset-otp",
        { phone },
        { skipAuthRedirect: true }
      );
      document.getElementById("adm-reset-fields").classList.remove("d-none");
      const otpNote = res.dev_otp
        ? `${res.message} [Local Dev Mode OTP: ${res.dev_otp}]`
        : res.message;
      showAlert(otpNote, "info");
    } catch (err) {
      showAlert(err.message, "danger");
    }
  });

  adminResetForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    clearAlert();
    const phone = document.getElementById("adm-reset-phone").value.trim();
    const otp = document.getElementById("adm-reset-otp").value.trim();
    const new_password = document.getElementById("adm-reset-pass").value;
    const confirm_password = document.getElementById("adm-reset-conf").value;
    if (new_password !== confirm_password) {
      return showAlert("New password and confirm password do not match.");
    }
    try {
      const res = await API.post(
        "/api/auth/admin/reset-password-otp",
        { phone, otp, new_password, confirm_password },
        { skipAuthRedirect: true }
      );
      adminResetForm.reset();
      adminView = "login";
      document.getElementById("adm-phone").value = phone;
      renderForms();
      showAlert(res.message, "success");
    } catch (err) {
      showAlert(err.message, "danger");
    }
  });

  // Teacher (Employee ID + Password) & Student (Enrollment Number + Password) Login
  loginForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    clearAlert();
    const identifier = document.getElementById("login-identifier").value.trim();
    const password = document.getElementById("login-password").value;
    const payload = { password, expected_role: currentRole };
    if (currentRole === "teacher") {
      payload.employee_id = identifier;
    } else {
      payload.enrollment_number = identifier;
    }
    try {
      const data = await API.post(
        "/api/auth/login",
        payload,
        { skipAuthRedirect: true }
      );
      API.setSession(data.access_token, data.user);
      window.location.href = `/pages/${data.user.role}.html`;
    } catch (err) {
      showAlert(err.message, "danger");
    }
  });

  teacherRegForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    clearAlert();
    const pass = document.getElementById("tr-pass").value;
    const conf = document.getElementById("tr-confirm").value;
    if (pass !== conf) return showAlert("Passwords do not match.");

    try {
      const res = await API.post(
        "/api/auth/register/teacher",
        {
          full_name: document.getElementById("tr-name").value.trim(),
          employee_id: document.getElementById("tr-emp-id").value.trim(),
          phone: document.getElementById("tr-phone").value.trim(),
          department: document.getElementById("tr-dept").value.trim(),
          password: pass,
          confirm_password: conf,
        },
        { skipAuthRedirect: true }
      );
      teacherRegForm.reset();
      showAlert(res.message, "success");
    } catch (err) {
      showAlert(err.message, "danger");
    }
  });

  studentRegForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    clearAlert();
    const pass = document.getElementById("sr-pass").value;
    const conf = document.getElementById("sr-confirm").value;
    if (pass !== conf) return showAlert("Passwords do not match.");

    const emailVal = document.getElementById("sr-email").value.trim();
    try {
      const res = await API.post(
        "/api/auth/register/student",
        {
          full_name: document.getElementById("sr-name").value.trim(),
          enrollment_number: document.getElementById("sr-enr").value.trim(),
          roll_number: document.getElementById("sr-roll").value.trim(),
          email: emailVal || null,
          phone: document.getElementById("sr-phone").value.trim(),
          branch: document.getElementById("sr-branch").value.trim(),
          semester: document.getElementById("sr-semester").value.trim(),
          section: document.getElementById("sr-section").value.trim(),
          password: pass,
          confirm_password: conf,
        },
        { skipAuthRedirect: true }
      );
      studentRegForm.reset();
      showAlert(res.message, "success");
    } catch (err) {
      showAlert(err.message, "danger");
    }
  });

  renderForms();
})();
