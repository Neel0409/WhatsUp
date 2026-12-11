const API = window.NEXUS_CONFIG.API_BASE_URL;
let adminToken = localStorage.getItem("nexus_admin_token");

async function admFetch(path, options = {}) {
  const headers = options.headers || {};
  headers["Authorization"] = `Token ${adminToken}`;
  if (!headers["Content-Type"]) headers["Content-Type"] = "application/json";
  const res = await fetch(`${API}/admin-panel${path}`, { ...options, headers });
  if (res.status === 401 || res.status === 403) {
    localStorage.removeItem("nexus_admin_token");
    location.reload();
  }
  return res;
}

document.getElementById("adminLoginForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const res = await fetch(`${API}/admin-panel/login/`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      username: document.getElementById("admUser").value.trim(),
      password: document.getElementById("admPass").value,
    }),
  });
  const data = await res.json();
  if (!res.ok) return alert(data.detail || "Login failed");
  adminToken = data.token;
  localStorage.setItem("nexus_admin_token", adminToken);
  if (data.user?.must_change_password) {
    alert("Security notice: You are using the default development password. Please change it in Profile & Settings.");
  }
  showDashboard();
});

document.getElementById("admLogoutBtn").addEventListener("click", () => {
  localStorage.removeItem("nexus_admin_token");
  location.reload();
});

document.querySelectorAll(".admin-tab").forEach((tab) => {
  tab.addEventListener("click", () => {
    document.querySelectorAll(".admin-tab").forEach((t) => t.classList.remove("active"));
    tab.classList.add("active");
    ["overview", "users", "groups", "reports", "settings", "logs"].forEach((id) => {
      document.getElementById(`tab-${id}`).classList.toggle("hidden", id !== tab.dataset.tab);
    });
    if (tab.dataset.tab === "users") loadUsers();
    if (tab.dataset.tab === "groups") loadGroups();
    if (tab.dataset.tab === "reports") loadReports();
    if (tab.dataset.tab === "settings") loadSettings();
    if (tab.dataset.tab === "logs") loadLogs();
  });
});

async function showDashboard() {
  document.getElementById("adminLoginBox").classList.add("hidden");
  document.getElementById("adminDashboard").classList.remove("hidden");
  const res = await admFetch("/dashboard/");
  if (!res.ok) return;
  const data = await res.json();
  const s = data.stats;
  const cards = [
    ["Total Users", s.total_users],
    ["Active Users", s.active_users],
    ["Online Now", s.online_users],
    ["Offline Users", s.offline_users],
    ["Conversations", s.total_conversations],
    ["Total Messages", s.total_messages],
    ["Total Groups", s.total_groups],
    ["Uploaded Files", s.total_files],
    ["Pending Reports", s.total_reports],
    ["Blocked Accounts", s.blocked_accounts],
  ];
  document.getElementById("statsGrid").innerHTML = cards
    .map(([label, val]) => `<div class="stat-card"><h4>${label}</h4><div class="val">${val}</div></div>`)
    .join("");

  const msgs = data.charts.daily_messages;
  document.getElementById("activityChart").innerHTML = msgs.length
    ? msgs.map((m) => `<div style="margin-bottom:6px;">${m.day}: <strong>${m.count}</strong> messages</div>`).join("")
    : "No message activity in the last 7 days.";
}

async function loadUsers(q = "") {
  const res = await admFetch(`/users/?q=${encodeURIComponent(q)}`);
  const { users } = await res.json();
  document.getElementById("usersTable").innerHTML = `
    <table>
      <tr><th>Username</th><th>Full Name</th><th>Email</th><th>Status</th><th>Actions</th></tr>
      ${users.map((u) => `
        <tr>
          <td>@${u.username}</td>
          <td>${u.full_name}</td>
          <td>${u.email}</td>
          <td>${u.is_suspended ? "Suspended" : u.is_online ? "Online" : "Active"}</td>
          <td>
            <button class="mini-btn" onclick="userAction('${u.id}', '${u.is_suspended ? "unsuspend" : "suspend"}')">${u.is_suspended ? "Unsuspend" : "Suspend"}</button>
            <button class="mini-btn danger" onclick="userAction('${u.id}', 'delete')">Delete</button>
          </td>
        </tr>
      `).join("")}
    </table>
  `;
}

document.getElementById("admUserSearch").addEventListener("input", (e) => loadUsers(e.target.value));

window.userAction = async (id, action) => {
  if (action === "delete" && !confirm("Delete this user permanently?")) return;
  await admFetch(`/users/${id}/action/`, { method: "POST", body: JSON.stringify({ action }) });
  loadUsers();
};

async function loadGroups() {
  const res = await admFetch("/groups/");
  const { groups } = await res.json();
  document.getElementById("groupsTable").innerHTML = `
    <table>
      <tr><th>Name</th><th>Members</th><th>Created By</th><th>Actions</th></tr>
      ${groups.map((g) => `
        <tr>
          <td>${g.name}</td><td>${g.member_count}</td><td>${g.created_by}</td>
          <td><button class="mini-btn danger" onclick="deleteGroup('${g.id}')">Delete</button></td>
        </tr>
      `).join("")}
    </table>
  `;
}

window.deleteGroup = async (id) => {
  if (!confirm("Delete this group?")) return;
  await admFetch(`/groups/${id}/`, { method: "DELETE" });
  loadGroups();
};

async function loadReports() {
  const res = await admFetch("/reports/");
  const { reports } = await res.json();
  document.getElementById("reportsTable").innerHTML = `
    <table>
      <tr><th>Reporter</th><th>Type</th><th>Reason</th><th>Status</th><th>Actions</th></tr>
      ${reports.map((r) => `
        <tr>
          <td>@${r.reporter}</td><td>${r.target_type}</td><td>${r.reason}</td><td>${r.status}</td>
          <td>
            <button class="mini-btn" onclick="resolveReport('${r.id}', 'resolved')">Resolve</button>
            <button class="mini-btn" onclick="resolveReport('${r.id}', 'dismissed')">Dismiss</button>
          </td>
        </tr>
      `).join("")}
    </table>
  `;
}

window.resolveReport = async (id, status) => {
  await admFetch("/reports/", { method: "PATCH", body: JSON.stringify({ id, status }) });
  loadReports();
};

async function loadSettings() {
  const res = await admFetch("/settings/");
  const s = await res.json();
  document.getElementById("settingsFormBox").innerHTML = `
    <label>App Name</label><input id="sysAppName" class="modal-input" value="${s.app_name}" />
    <label>Max Upload Size (MB)</label><input id="sysMaxUpload" type="number" class="modal-input" value="${s.max_upload_size_mb}" />
    <label>Announcement</label><input id="sysAnnounce" class="modal-input" value="${s.announcement || ""}" />
    <label style="display:flex;gap:8px;margin-bottom:10px;"><input type="checkbox" id="sysMaint" ${s.maintenance_mode ? "checked" : ""} /> Maintenance Mode</label>
    <label style="display:flex;gap:8px;margin-bottom:14px;"><input type="checkbox" id="sysReg" ${s.registration_enabled ? "checked" : ""} /> Registration Enabled</label>
    <button class="btn-primary" onclick="saveSysSettings()">Save System Settings</button>
  `;
}

window.saveSysSettings = async () => {
  await admFetch("/settings/", {
    method: "PATCH",
    body: JSON.stringify({
      app_name: document.getElementById("sysAppName").value,
      max_upload_size_mb: Number(document.getElementById("sysMaxUpload").value),
      announcement: document.getElementById("sysAnnounce").value,
      maintenance_mode: document.getElementById("sysMaint").checked,
      registration_enabled: document.getElementById("sysReg").checked,
    }),
  });
  alert("System settings saved!");
};

async function loadLogs() {
  const res = await admFetch("/audit-logs/");
  const { logs } = await res.json();
  document.getElementById("logsTable").innerHTML = `
    <table>
      <tr><th>Admin</th><th>Action</th><th>Target</th><th>IP</th><th>Time</th></tr>
      ${logs.map((l) => `<tr><td>${l.admin}</td><td>${l.action}</td><td>${l.target_type} ${l.target_id}</td><td>${l.ip_address || "-"}</td><td>${new Date(l.created_at).toLocaleString()}</td></tr>`).join("")}
    </table>
  `;
}

if (adminToken) showDashboard();
