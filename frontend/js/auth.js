const API = window.NEXUS_CONFIG.API_BASE_URL;

// Redirect if already logged in
if (localStorage.getItem("nexus_token")) {
  window.location.href = "index.html";
}

const toast = document.getElementById("authToast");
const loginForm = document.getElementById("loginForm");
const registerForm = document.getElementById("registerForm");
const forgotForm = document.getElementById("forgotForm");
const tabs = document.querySelectorAll(".auth-tab");

function showToast(msg, type = "error") {
  toast.textContent = msg;
  toast.className = `toast ${type}`;
}

function hideToast() {
  toast.className = "toast hidden";
}

tabs.forEach((tab) => {
  tab.addEventListener("click", () => {
    hideToast();
    tabs.forEach((t) => t.classList.remove("active"));
    tab.classList.add("active");
    forgotForm.classList.add("hidden");
    if (tab.dataset.tab === "login") {
      loginForm.classList.remove("hidden");
      registerForm.classList.add("hidden");
    } else {
      registerForm.classList.remove("hidden");
      loginForm.classList.add("hidden");
    }
  });
});

document.getElementById("forgotBtn").addEventListener("click", () => {
  hideToast();
  loginForm.classList.add("hidden");
  registerForm.classList.add("hidden");
  forgotForm.classList.remove("hidden");
});

document.getElementById("backToLoginBtn").addEventListener("click", () => {
  hideToast();
  forgotForm.classList.add("hidden");
  loginForm.classList.remove("hidden");
});

document.querySelectorAll(".toggle-pass").forEach((btn) => {
  btn.addEventListener("click", () => {
    const input = document.getElementById(btn.dataset.target);
    input.type = input.type === "password" ? "text" : "password";
  });
});

loginForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  hideToast();
  const btn = document.getElementById("loginSubmitBtn");
  btn.disabled = true;
  try {
    const res = await fetch(`${API}/auth/login/`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        identifier: document.getElementById("loginIdentifier").value.trim(),
        password: document.getElementById("loginPassword").value,
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Login failed");
    localStorage.setItem("nexus_token", data.token);
    localStorage.setItem("nexus_user", JSON.stringify(data.user));
    window.location.href = "index.html";
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    btn.disabled = false;
  }
});

registerForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  hideToast();
  const btn = document.getElementById("regSubmitBtn");
  btn.disabled = true;
  try {
    const fd = new FormData();
    fd.append("full_name", document.getElementById("regFullName").value.trim());
    fd.append("username", document.getElementById("regUsername").value.trim());
    fd.append("email", document.getElementById("regEmail").value.trim());
    fd.append("password", document.getElementById("regPassword").value);
    fd.append("confirm_password", document.getElementById("regConfirmPassword").value);
    const avatarFile = document.getElementById("regAvatar").files[0];
    if (avatarFile) fd.append("avatar", avatarFile);

    const res = await fetch(`${API}/auth/register/`, {
      method: "POST",
      body: fd,
    });
    const data = await res.json();
    if (!res.ok) {
      const firstErr = Object.values(data).flat()[0] || "Registration failed";
      throw new Error(firstErr);
    }
    localStorage.setItem("nexus_token", data.token);
    localStorage.setItem("nexus_user", JSON.stringify(data.user));
    window.location.href = "index.html";
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    btn.disabled = false;
  }
});

forgotForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  hideToast();
  try {
    const res = await fetch(`${API}/auth/password-reset/`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email: document.getElementById("forgotEmail").value.trim() }),
    });
    const data = await res.json();
    showToast(data.detail || "Reset email sent.", "success");
  } catch (err) {
    showToast("Could not send reset request.", "error");
  }
});
