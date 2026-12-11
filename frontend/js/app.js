const API = window.NEXUS_CONFIG.API_BASE_URL;
const WS_BASE = window.NEXUS_CONFIG.WS_BASE_URL;
const token = localStorage.getItem("nexus_token");

if (!token) {
  window.location.href = "auth.html";
}

let currentUser = JSON.parse(localStorage.getItem("nexus_user") || "{}");
let conversations = [];
let activeConv = null;
let chatSocket = null;
let userSocket = null;
let replyToMsg = null;
let showArchived = false;
let mediaRecorder = null;
let audioChunks = [];

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

async function apiFetch(path, options = {}) {
  const headers = options.headers || {};
  headers["Authorization"] = `Token ${token}`;
  if (!(options.body instanceof FormData) && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }
  const res = await fetch(`${API}${path}`, { ...options, headers });
  if (res.status === 401) {
    localStorage.removeItem("nexus_token");
    window.location.href = "auth.html";
    throw new Error("Session expired");
  }
  return res;
}

function initials(name) {
  return (name || "U").split(" ").map((w) => w[0]).join("").slice(0, 2).toUpperCase();
}

function formatTime(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function setAvatar(el, url, name) {
  el.innerHTML = url ? `<img src="${url}" alt="" />` : initials(name);
}

function showToast(msg, type = "success") {
  const container = document.getElementById("toastContainer");
  if (!container) return;
  const el = document.createElement("div");
  el.className = `app-toast ${type}`;
  el.textContent = msg;
  container.appendChild(el);
  setTimeout(() => el.remove(), 3500);
}

// Escape key closes modals, emoji picker, context menu, and right sidebar
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    document.getElementById("modalBackdrop").classList.add("hidden");
    document.getElementById("emojiPicker").classList.add("hidden");
    document.getElementById("msgContextMenu").classList.add("hidden");
    document.getElementById("appShell").classList.remove("right-open");
  }
});

document.addEventListener("click", (e) => {
  const ctx = document.getElementById("msgContextMenu");
  if (ctx && !ctx.contains(e.target)) ctx.classList.add("hidden");
});

window.addEventListener("popstate", () => {
  document.getElementById("appShell").classList.remove("mobile-chat-open");
});

async function init() {
  try {
    const res = await apiFetch("/auth/profile/");
    if (res.ok) {
      currentUser = await res.json();
      localStorage.setItem("nexus_user", JSON.stringify(currentUser));
      if (currentUser.theme_preference === "light") {
        document.body.classList.add("light-theme");
      }
      if (currentUser.is_superuser) {
        document.getElementById("openAdminBtn")?.classList.remove("hidden");
      }
      document.getElementById("myName").textContent = currentUser.full_name;
      setAvatar(document.getElementById("myAvatar"), currentUser.avatar_url, currentUser.full_name);
    }
    initEmojiPicker();
    connectUserSocket();
    await loadConversations();
    await loadNotificationsCount();
  } catch (err) {
    console.error("Init error:", err);
  }
}

function connectUserSocket() {
  userSocket = new WebSocket(`${WS_BASE}/user/?token=${token}`);
  userSocket.onmessage = (e) => {
    const data = JSON.parse(e.data);
    if (data.type === "notification.new") {
      loadNotificationsCount();
      loadConversations();
      if (Notification.permission === "granted") {
        new Notification(data.notification.title, { body: data.notification.body });
      }
    } else if (data.type === "block_status_changed") {
      loadNotificationsCount();
      loadConversations();
      if (data.message) {
        showToast(data.message, data.blocked ? "error" : "success");
      }
    } else if (data.type && (data.type.startsWith("call_") || data.type === "ice_candidate")) {
      handleCallSignal(data);
    }
  };
  userSocket.onclose = () => {
    setTimeout(connectUserSocket, 4000);
  };
}

async function loadConversations() {
  const res = await apiFetch(`/chat/conversations/?archived=${showArchived}`);
  if (!res.ok) return;
  const data = await res.json();
  conversations = data.results || data;
  renderConversations();
}

function renderConversations() {
  const list = document.getElementById("conversationList");
  const query = document.getElementById("chatSearchInput").value.toLowerCase();
  list.innerHTML = "";

  const filtered = conversations.filter((c) => {
    const name = c.is_group ? c.group_info?.name : c.other_user?.full_name;
    return (name || "").toLowerCase().includes(query);
  });

  if (!filtered.length) {
    list.innerHTML = `<p style="text-align:center;color:var(--text-muted);padding:24px;font-size:13px;">No conversations found.</p>`;
    return;
  }

  filtered.forEach((conv) => {
    const isGroup = conv.is_group;
    const name = isGroup ? conv.group_info?.name : conv.other_user?.full_name || "User";
    const avatarUrl = isGroup ? conv.group_info?.avatar_url : conv.other_user?.avatar_url;
    const online = !isGroup && conv.other_user?.is_online;
    const unread = conv.participant_settings?.unread_count || 0;
    const preview = conv.last_message?.content || "No messages yet";
    const time = formatTime(conv.last_message?.created_at || conv.created_at);

    const item = document.createElement("div");
    item.className = `conv-item ${activeConv?.id === conv.id ? "active" : ""}`;
    item.innerHTML = `
      <div class="avatar">
        ${avatarUrl ? `<img src="${avatarUrl}" alt="" />` : initials(name)}
        ${online ? `<span class="online-dot"></span>` : ""}
      </div>
      <div class="conv-meta">
        <div class="conv-top">
          <span class="conv-name">${name}</span>
          <span class="conv-time">${time}</span>
        </div>
        <div class="conv-bottom">
          <span class="conv-preview">${preview}</span>
          ${unread > 0 ? `<span class="unread-pill">${unread}</span>` : ""}
        </div>
      </div>
    `;
    item.addEventListener("click", () => openConversation(conv));
    list.appendChild(item);
  });
}

async function openConversation(conv) {
  activeConv = conv;
  document.getElementById("appShell").classList.add("mobile-chat-open");
  document.getElementById("chatEmptyState").classList.add("hidden");
  document.getElementById("chatActiveView").classList.remove("hidden");

  const isGroup = conv.is_group;
  const name = isGroup ? conv.group_info?.name : conv.other_user?.full_name;
  const avatarUrl = isGroup ? conv.group_info?.avatar_url : conv.other_user?.avatar_url;
  const statusText = isGroup
    ? `${conv.group_info?.member_count || 0} members`
    : conv.other_user?.is_online
      ? "Online"
      : `Last seen ${formatTime(conv.other_user?.last_seen)}`;

  document.getElementById("chatHeaderName").textContent = name;
  document.getElementById("chatHeaderStatus").textContent = statusText;
  setAvatar(document.getElementById("chatHeaderAvatar"), avatarUrl, name);

  // Right sidebar
  document.getElementById("rightName").textContent = name;
  document.getElementById("rightAbout").textContent = isGroup
    ? conv.group_info?.description || "Group chat"
    : conv.other_user?.about || "";
  setAvatar(document.getElementById("rightAvatar"), avatarUrl, name);
  document.getElementById("blockOrLeaveBtn").textContent = isGroup ? "Leave Group" : "Block / Unblock User";

  // Immediately clear unread count in UI
  if (conv.participant_settings) {
    conv.participant_settings.unread_count = 0;
  }
  const match = conversations.find((c) => c.id === conv.id);
  if (match && match.participant_settings) {
    match.participant_settings.unread_count = 0;
  }
  renderConversations();

  await loadMessages(conv.id);
  await apiFetch(`/chat/conversations/${conv.id}/read/`, { method: "POST" });
  await loadNotificationsCount();
  connectChatSocket(conv.id);
}

function connectChatSocket(convId) {
  if (chatSocket) chatSocket.close();
  chatSocket = new WebSocket(`${WS_BASE}/chat/${convId}/?token=${token}`);
  chatSocket.onmessage = (e) => {
    const data = JSON.parse(e.data);
    if (data.type === "message.new") {
      appendMessage(data.message);
      if (
        activeConv &&
        String(data.message.conversation) === String(activeConv.id) &&
        String(data.message.sender) !== String(currentUser.id)
      ) {
        if (chatSocket.readyState === WebSocket.OPEN) {
          chatSocket.send(JSON.stringify({ type: "message.read" }));
        }
        if (activeConv.participant_settings) activeConv.participant_settings.unread_count = 0;
      }
      loadConversations();
    } else if (data.type === "message.read") {
      if (String(data.user_id) !== String(currentUser.id)) {
        document.querySelectorAll("#chatMessages .msg-tick").forEach((el) => {
          el.textContent = "✓✓";
          el.classList.add("read");
        });
      }
    } else if (data.type === "message.reaction") {
      updateMessageReactions(data.message_id, data.reactions);
    } else if (data.type === "typing") {
      document.getElementById("chatHeaderStatus").textContent = data.is_typing
        ? `${data.username} is typing...`
        : activeConv?.other_user?.is_online ? "Online" : "Offline";
    }
  };
}

async function loadMessages(convId) {
  const res = await apiFetch(`/chat/conversations/${convId}/messages/`);
  if (!res.ok) return;
  const data = await res.json();
  const msgs = data.results || data;
  const container = document.getElementById("chatMessages");
  container.innerHTML = "";
  let lastDate = "";

  const mediaGrid = document.getElementById("sharedMediaGrid");
  const docsList = document.getElementById("sharedDocsList");
  mediaGrid.innerHTML = "";
  docsList.innerHTML = "";

  msgs.forEach((m) => {
    const dStr = new Date(m.created_at).toLocaleDateString();
    if (dStr !== lastDate) {
      lastDate = dStr;
      const sep = document.createElement("div");
      sep.className = "date-sep";
      sep.textContent = dStr;
      container.appendChild(sep);
    }
    appendMessage(m, false);
    (m.attachments || []).forEach((att) => {
      if (att.content_type?.startsWith("image/")) {
        mediaGrid.innerHTML += `<img src="${att.file_url}" alt="${att.file_name}" />`;
      } else {
        docsList.innerHTML += `<div style="margin-bottom:6px;"><a href="${att.file_url}" target="_blank" style="color:var(--accent-cyan);">${att.file_name}</a></div>`;
      }
    });
  });
  container.scrollTop = container.scrollHeight;
}

function appendMessage(m, scroll = true) {
  const container = document.getElementById("chatMessages");
  const isOut = String(m.sender) === String(currentUser.id);
  const row = document.createElement("div");
  row.className = `msg-row ${isOut ? "outgoing" : "incoming"}`;

  let attachHtml = "";
  (m.attachments || []).forEach((att) => {
    if (att.content_type?.startsWith("image/")) {
      attachHtml += `<img src="${att.file_url}" style="max-width:220px;border-radius:10px;margin-top:6px;display:block;" />`;
    } else if (att.content_type?.startsWith("audio/")) {
      attachHtml += `<audio controls src="${att.file_url}" style="margin-top:6px;max-width:220px;"></audio>`;
    } else {
      attachHtml += `<div style="margin-top:6px;"><a href="${att.file_url}" target="_blank" style="color:#fff;text-decoration:underline;">📎 ${att.file_name}</a></div>`;
    }
  });

  const replyHtml = m.reply_to_detail
    ? `<div class="reply-quote"><strong>${m.reply_to_detail.sender_name || "User"}</strong>: ${m.reply_to_detail.content}</div>`
    : "";

  const text = m.is_deleted ? "<em>This message was deleted</em>" : m.content;
  row.dataset.msgId = m.id;
  row.innerHTML = `
    <div class="msg-bubble">
      ${replyHtml}
      <div>${text}</div>
      ${attachHtml}
    </div>
    <div class="reaction-bar" id="reactions-${m.id}">${renderReactionsHtml(m.id, m.reactions || [])}</div>
    <div class="msg-footer">
      <span>${formatTime(m.created_at)}${m.is_edited ? " (edited)" : ""}</span>
      ${isOut ? `<span class="msg-tick ${m.status === "read" ? "read" : ""}">${m.status === "read" || m.status === "delivered" ? "✓✓" : "✓"}</span>` : ""}
      <div class="msg-actions">
        <button class="msg-action-btn" onclick="setReply('${m.id}', '${(m.sender_detail?.full_name || "User").replace(/'/g, "")}', '${(m.content || "").slice(0, 40).replace(/'/g, "")}')">Reply</button>
        <button class="msg-action-btn" onclick="quickReact('${m.id}', '❤️')">❤️</button>
        <button class="msg-action-btn" onclick="openMsgMenu(event, '${m.id}', ${isOut}, ${m.is_deleted})">•••</button>
      </div>
    </div>
  `;
  row.addEventListener("contextmenu", (ev) => {
    ev.preventDefault();
    openMsgMenu(ev, m.id, isOut, m.is_deleted);
  });
  container.appendChild(row);
  if (scroll) container.scrollTop = container.scrollHeight;
}

function renderReactionsHtml(msgId, reactions) {
  return reactions.map((r) => {
    const mine = (r.user_ids || []).includes(String(currentUser.id));
    return `<button class="reaction-pill ${mine ? "mine" : ""}" title="${(r.users || []).join(", ")}" onclick="quickReact('${msgId}', '${r.emoji}')">${r.emoji} <span>${r.count}</span></button>`;
  }).join("");
}

function updateMessageReactions(msgId, reactions) {
  const el = document.getElementById(`reactions-${msgId}`);
  if (el) el.innerHTML = renderReactionsHtml(msgId, reactions);
}

window.quickReact = async (msgId, emoji) => {
  const res = await apiFetch(`/chat/messages/${msgId}/react/`, {
    method: "POST",
    body: JSON.stringify({ emoji }),
  });
  if (res.ok) {
    const data = await res.json();
    updateMessageReactions(msgId, data.reactions);
  }
};

window.openMsgMenu = (ev, msgId, isOut, isDeleted) => {
  ev.stopPropagation();
  const menu = document.getElementById("msgContextMenu");
  menu.innerHTML = `
    <button onclick="quickReact('${msgId}', '👍')">👍 React 👍</button>
    <button onclick="quickReact('${msgId}', '😂')">😂 React 😂</button>
    <button onclick="copyMessageText('${msgId}')">📋 Copy</button>
    ${isOut && !isDeleted ? `<button onclick="editMessagePrompt('${msgId}')">✏️ Edit</button>` : ""}
    <button onclick="deleteForMe('${msgId}')">🗑️ Delete for me</button>
    ${isOut && !isDeleted ? `<button class="danger" onclick="deleteMessage('${msgId}')">❌ Delete for everyone</button>` : ""}
    <button class="danger" onclick="reportTarget('message', '${msgId}')">🚩 Report</button>
  `;
  menu.style.left = `${Math.min(ev.clientX, window.innerWidth - 200)}px`;
  menu.style.top = `${Math.min(ev.clientY, window.innerHeight - 240)}px`;
  menu.classList.remove("hidden");
};

window.copyMessageText = (msgId) => {
  const row = document.querySelector(`[data-msg-id="${msgId}"] .msg-bubble`);
  if (row) {
    navigator.clipboard.writeText(row.innerText);
    showToast("Message copied!");
  }
};

window.editMessagePrompt = async (msgId) => {
  const newText = prompt("Edit message:");
  if (!newText || !newText.trim()) return;
  const res = await apiFetch(`/chat/messages/${msgId}/`, {
    method: "PATCH",
    body: JSON.stringify({ content: newText.trim() }),
  });
  if (res.ok && activeConv) {
    showToast("Message updated");
    loadMessages(activeConv.id);
  }
};

window.deleteForMe = async (msgId) => {
  await apiFetch(`/chat/messages/${msgId}/delete-for-me/`, { method: "POST" });
  if (activeConv) loadMessages(activeConv.id);
};

window.reportTarget = async (targetType, targetId) => {
  const reason = prompt("Reason for reporting:");
  if (!reason || !reason.trim()) return;
  const res = await apiFetch("/admin-panel/report/", {
    method: "POST",
    body: JSON.stringify({ target_type: targetType, target_id: targetId, reason: reason.trim() }),
  });
  if (res.ok) showToast("Report submitted to moderators.");
};

window.setReply = (id, sender, text) => {
  replyToMsg = id;
  document.getElementById("replyToSender").textContent = sender;
  document.getElementById("replyToText").textContent = text;
  document.getElementById("replyBar").classList.remove("hidden");
};

window.deleteMessage = async (id) => {
  await apiFetch(`/chat/messages/${id}/`, { method: "DELETE" });
  if (activeConv) loadMessages(activeConv.id);
};

document.getElementById("cancelReplyBtn").addEventListener("click", () => {
  replyToMsg = null;
  document.getElementById("replyBar").classList.add("hidden");
});

let isSendingMessage = false;

async function sendTextMessage() {
  if (isSendingMessage) return;
  const input = document.getElementById("messageInput");
  const sendBtn = document.getElementById("sendMsgBtn");
  const content = input.value.trim();
  if (!content || !activeConv) return;

  isSendingMessage = true;
  if (sendBtn) sendBtn.disabled = true;

  try {
    if (chatSocket && chatSocket.readyState === WebSocket.OPEN) {
      chatSocket.send(
        JSON.stringify({
          type: "message.send",
          content,
          reply_to: replyToMsg,
          client_msg_id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
        })
      );
      input.value = "";
      replyToMsg = null;
      document.getElementById("replyBar").classList.add("hidden");
    } else {
      const res = await apiFetch("/chat/messages/", {
        method: "POST",
        body: JSON.stringify({
          conversation: activeConv.id,
          content,
          reply_to: replyToMsg,
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        showToast(err.detail || "Failed to send message.", "error");
        return;
      }
      const msg = await res.json();
      appendMessage(msg);
      input.value = "";
      replyToMsg = null;
      document.getElementById("replyBar").classList.add("hidden");
    }
  } catch (err) {
    showToast("Network error while sending message.", "error");
  } finally {
    isSendingMessage = false;
    if (sendBtn) sendBtn.disabled = false;
  }
}

document.getElementById("sendMsgBtn").addEventListener("click", (e) => {
  e.preventDefault();
  sendTextMessage();
});
document.getElementById("messageInput").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    sendTextMessage();
  } else if (chatSocket && chatSocket.readyState === WebSocket.OPEN) {
    chatSocket.send(JSON.stringify({ type: "typing.start" }));
  }
});

// Mobile virtual keyboard viewport adjustment
if (window.visualViewport) {
  const adjustForKeyboard = () => {
    const shell = document.getElementById("appShell");
    if (!shell) return;
    if (window.innerWidth <= 900) {
      const vvHeight = window.visualViewport.height;
      const isKbOpen = vvHeight < window.innerHeight - 100;
      shell.style.height = `${vvHeight}px`;
      shell.classList.toggle("keyboard-open", isKbOpen);
      window.scrollTo(0, 0);
      const msgBox = document.getElementById("messagesContainer");
      if (msgBox) msgBox.scrollTop = msgBox.scrollHeight;
    } else {
      shell.style.height = "";
      shell.classList.remove("keyboard-open");
    }
  };
  window.visualViewport.addEventListener("resize", adjustForKeyboard);
  window.visualViewport.addEventListener("scroll", adjustForKeyboard);
}

// Full Categorized Emoji Picker
function initEmojiPicker() {
  const catsEl = document.getElementById("emojiCats");
  const gridEl = document.getElementById("emojiGrid");
  const searchEl = document.getElementById("emojiSearchInput");
  const data = window.NEXUS_EMOJIS || {};
  const catNames = Object.keys(data);
  if (!catNames.length) return;

  let activeCat = catNames[0];

  function renderGrid(filter = "") {
    const q = filter.trim().toLowerCase();
    let items = [];
    if (q) {
      catNames.forEach((c) => {
        items = items.concat(data[c].items.filter(([, name]) => name.includes(q)));
      });
    } else {
      items = data[activeCat].items;
    }
    gridEl.innerHTML = items
      .map(([em]) => `<button type="button" data-emoji="${em}">${em}</button>`)
      .join("");
    gridEl.querySelectorAll("button").forEach((b) => {
      b.addEventListener("click", () => {
        document.getElementById("messageInput").value += b.dataset.emoji;
      });
    });
  }

  catsEl.innerHTML = catNames
    .map(
      (c, i) =>
        `<button type="button" class="emoji-cat-btn ${i === 0 ? "active" : ""}" data-cat="${c}" title="${c}">${data[c].icon}</button>`
    )
    .join("");

  catsEl.querySelectorAll(".emoji-cat-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      catsEl.querySelectorAll(".emoji-cat-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      activeCat = btn.dataset.cat;
      searchEl.value = "";
      renderGrid();
    });
  });

  searchEl.addEventListener("input", (e) => renderGrid(e.target.value));
  renderGrid();
}

document.getElementById("emojiBtn").addEventListener("click", (e) => {
  e.stopPropagation();
  document.getElementById("emojiPicker").classList.toggle("hidden");
});

document.getElementById("searchInChatBtn").addEventListener("click", () => {
  document.getElementById("chatSearchBar").classList.toggle("hidden");
});
document.getElementById("closeInChatSearchBtn").addEventListener("click", () => {
  document.getElementById("chatSearchBar").classList.add("hidden");
  document.getElementById("inChatSearchInput").value = "";
  if (activeConv) loadMessages(activeConv.id);
});
document.getElementById("inChatSearchInput").addEventListener("input", async (e) => {
  if (!activeConv) return;
  const q = encodeURIComponent(e.target.value.trim());
  const res = await apiFetch(`/chat/conversations/${activeConv.id}/messages/?q=${q}`);
  if (res.ok) {
    const msgs = (await res.json()).results || [];
    const container = document.getElementById("chatMessages");
    container.innerHTML = "";
    msgs.forEach((m) => appendMessage(m, false));
  }
});

// File Attachment
document.getElementById("attachBtn").addEventListener("click", () => {
  document.getElementById("fileInput").click();
});
document.getElementById("fileInput").addEventListener("change", async (e) => {
  if (!activeConv || !e.target.files.length) return;
  const fd = new FormData();
  for (const f of e.target.files) fd.append("files", f);
  await apiFetch(`/chat/conversations/${activeConv.id}/messages/`, {
    method: "POST",
    body: fd,
  });
  e.target.value = "";
  loadMessages(activeConv.id);
});

// Voice Recording
document.getElementById("voiceRecordBtn").addEventListener("click", async () => {
  if (!activeConv) return;
  if (mediaRecorder && mediaRecorder.state === "recording") {
    mediaRecorder.stop();
    document.getElementById("voiceRecordBtn").style.color = "";
    return;
  }
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    mediaRecorder = new MediaRecorder(stream);
    audioChunks = [];
    mediaRecorder.ondataavailable = (ev) => audioChunks.push(ev.data);
    mediaRecorder.onstop = async () => {
      const blob = new Blob(audioChunks, { type: "audio/webm" });
      const fd = new FormData();
      fd.append("files", blob, `voice-${Date.now()}.webm`);
      fd.append("message_type", "audio");
      await apiFetch(`/chat/conversations/${activeConv.id}/messages/`, { method: "POST", body: fd });
      loadMessages(activeConv.id);
      stream.getTracks().forEach((t) => t.stop());
    };
    mediaRecorder.start();
    document.getElementById("voiceRecordBtn").style.color = "var(--danger)";
  } catch (err) {
    alert("Microphone permission denied.");
  }
});

// UI Toggles
document.getElementById("toggleRightBtn").addEventListener("click", () => {
  document.getElementById("appShell").classList.toggle("right-open");
});
document.getElementById("closeRightBtn").addEventListener("click", () => {
  document.getElementById("appShell").classList.remove("right-open");
});
document.getElementById("backMobileBtn").addEventListener("click", () => {
  document.getElementById("appShell").classList.remove("mobile-chat-open");
});
document.getElementById("chatSearchInput").addEventListener("input", renderConversations);

document.querySelectorAll(".filter-tab").forEach((tab) => {
  tab.addEventListener("click", () => {
    document.querySelectorAll(".filter-tab").forEach((t) => t.classList.remove("active"));
    tab.classList.add("active");
    showArchived = tab.dataset.filter === "archived";
    loadConversations();
  });
});

document.getElementById("blockOrLeaveBtn").addEventListener("click", async () => {
  if (!activeConv) return;
  if (activeConv.is_group) {
    await apiFetch(`/groups/${activeConv.group_info.id}/leave/`, { method: "POST" });
  } else {
    await apiFetch(`/contacts/block/${activeConv.other_user.id}/`, { method: "POST" });
  }
  activeConv = null;
  document.getElementById("chatActiveView").classList.add("hidden");
  document.getElementById("chatEmptyState").classList.remove("hidden");
  document.getElementById("appShell").classList.remove("right-open");
  loadConversations();
});

// Modals
function openModal(title, html) {
  document.getElementById("modalTitle").textContent = title;
  document.getElementById("modalBody").innerHTML = html;
  document.getElementById("modalBackdrop").classList.remove("hidden");
}
document.getElementById("closeModalBtn").addEventListener("click", () => {
  document.getElementById("modalBackdrop").classList.add("hidden");
});

document.getElementById("openNewChatBtn").addEventListener("click", async () => {
  openModal(
    "Find Users & Connections",
    `
    <div style="display:flex;gap:6px;margin-bottom:10px;flex-wrap:wrap;">
      <button class="pill active" id="tabFindUsers">Search</button>
      <button class="pill" id="tabIncomingReqs">Incoming</button>
      <button class="pill" id="tabOutgoingReqs">Outgoing</button>
      <button class="pill" id="tabConnections">Connections</button>
    </div>
    <div id="findUsersPane">
      <input id="userSearchInp" class="modal-input" placeholder="Search by username..." />
      <div id="userSearchResults" style="max-height:280px;overflow-y:auto;"></div>
    </div>
    <div id="followRequestsPane" class="hidden" style="max-height:320px;overflow-y:auto;"></div>
    `
  );

  const searchPane = document.getElementById("findUsersPane");
  const reqPane = document.getElementById("followRequestsPane");
  const tabs = ["tabFindUsers", "tabIncomingReqs", "tabOutgoingReqs", "tabConnections"];
  const setTab = (activeId) => {
    tabs.forEach((id) => document.getElementById(id)?.classList.toggle("active", id === activeId));
  };

  let searchTimer = null;
  let searchSeq = 0;
  let lastSearchUsers = [];

  function renderUserActionButtons(u, onRefresh) {
    if (u.follow_status === "accepted") {
      return `<button class="mini-btn" onclick="startChat('${u.id}')">Message</button>`;
    }
    if (u.follow_status === "pending_sent") {
      return `<button class="mini-btn" onclick="actFollowRequest(${u.request_id}, 'cancel', ${onRefresh})">Cancel Request</button>`;
    }
    if (u.follow_status === "pending_received") {
      return `
        <div style="display:flex;gap:6px;">
          <button class="mini-btn" onclick="actFollowRequest(${u.request_id}, 'accept', ${onRefresh})">Accept</button>
          <button class="mini-btn" style="background:var(--danger);" onclick="actFollowRequest(${u.request_id}, 'reject', ${onRefresh})">Reject</button>
        </div>`;
    }
    if (u.follow_status === "blocked") {
      return `<span style="font-size:12px;color:var(--danger);font-weight:600;">Blocked</span>`;
    }
    return `<button class="mini-btn" onclick="sendFollowRequest('${u.id}', ${onRefresh})">Send Request</button>`;
  }

  window.openSearchedUserCard = (userId) => {
    const u = lastSearchUsers.find((x) => String(x.id) === String(userId));
    if (!u) return;
    const box = document.getElementById("userSearchResults");
    const statusLabelMap = {
      none: "Not connected",
      pending_sent: "Request Pending",
      pending_received: "Incoming Follow Request",
      accepted: "Connected",
      blocked: "Blocked",
    };
    const refreshCard = `() => renderSearchResults(document.getElementById('userSearchInp').value, '${u.id}')`;
    box.innerHTML = `
      <div style="padding:12px;border:1px solid var(--glass-border);border-radius:14px;background:rgba(255,255,255,0.04);">
        <button class="mini-btn" style="margin-bottom:10px;background:rgba(255,255,255,0.12);" onclick="renderSearchResults(document.getElementById('userSearchInp').value)">← Back to results</button>
        <div style="display:flex;align-items:center;gap:12px;margin-bottom:12px;">
          <div class="avatar" style="width:52px;height:52px;font-size:18px;">${initials(u.full_name)}</div>
          <div style="min-width:0;">
            <div style="font-weight:600;font-size:15px;">${escapeHtml(u.full_name)}</div>
            <div style="font-size:12px;color:var(--text-muted);">@${escapeHtml(u.username)}</div>
            <div style="font-size:11px;color:var(--accent-cyan);margin-top:2px;">${statusLabelMap[u.follow_status] || "Not connected"}</div>
          </div>
        </div>
        <div style="display:flex;justify-content:flex-end;gap:8px;">
          ${renderUserActionButtons(u, refreshCard)}
        </div>
      </div>
    `;
  };

  window.renderSearchResults = async function renderSearchResults(q, openUserId = null) {
    const box = document.getElementById("userSearchResults");
    if (!q.trim()) {
      lastSearchUsers = [];
      box.innerHTML = `<p style="font-size:13px;color:var(--text-muted);padding:10px;">Type a username to search.</p>`;
      return;
    }
    const seq = ++searchSeq;
    box.innerHTML = `<p style="font-size:13px;color:var(--text-muted);padding:10px;">Searching...</p>`;
    let res;
    try {
      res = await apiFetch(`/contacts/search/?q=${encodeURIComponent(q.trim())}`);
    } catch (err) {
      if (seq !== searchSeq) return;
      console.error("Search network error:", err);
      box.innerHTML = `<p style="font-size:13px;color:var(--danger);padding:10px;">Network error. Check your connection.</p>`;
      return;
    }
    if (seq !== searchSeq) return;
    if (!res.ok) {
      let msg = `Search failed (${res.status}).`;
      if (res.status === 401) msg = "Session expired. Please sign in again.";
      else if (res.status === 403) msg = "Permission denied.";
      else if (res.status === 404) msg = "Search endpoint not found (404).";
      else if (res.status >= 500) msg = "Server error while searching.";
      box.innerHTML = `<p style="font-size:13px;color:var(--danger);padding:10px;">${msg}</p>`;
      return;
    }
    const payload = await res.json();
    const users = payload.results || [];
    lastSearchUsers = users;
    if (openUserId) {
      const stillThere = users.find((x) => String(x.id) === String(openUserId));
      if (stillThere) {
        window.openSearchedUserCard(openUserId);
        return;
      }
    }
    if (!users.length) {
      box.innerHTML = `<p style="font-size:13px;color:var(--text-muted);padding:10px;">No users found.</p>`;
      return;
    }
    box.innerHTML = users
      .map((u) => {
        const refreshList = `() => renderSearchResults(document.getElementById('userSearchInp').value)`;
        return `
          <div class="conv-item" style="justify-content:space-between;cursor:pointer;" onclick="openSearchedUserCard('${u.id}')">
            <div style="display:flex;align-items:center;gap:10px;min-width:0;">
              <div class="avatar">${initials(u.full_name)}</div>
              <div style="min-width:0;">
                <div class="conv-name">${escapeHtml(u.full_name)}</div>
                <div class="conv-preview">@${escapeHtml(u.username)}</div>
              </div>
            </div>
            <div onclick="event.stopPropagation()">${renderUserActionButtons(u, refreshList)}</div>
          </div>
        `;
      })
      .join("");
  };

  async function renderFollowTab(kind) {
    searchPane.classList.add("hidden");
    reqPane.classList.remove("hidden");
    reqPane.innerHTML = `<p style="font-size:13px;color:var(--text-muted);padding:10px;">Loading...</p>`;
    const res = await apiFetch("/contacts/follow-requests/");
    if (!res.ok) {
      reqPane.innerHTML = `<p style="font-size:13px;color:var(--danger);padding:10px;">Failed to load.</p>`;
      return;
    }
    const data = await res.json();
    const list = data[kind] || [];
    if (!list.length) {
      reqPane.innerHTML = `<p style="font-size:13px;color:var(--text-muted);padding:10px;">No ${kind} found.</p>`;
      return;
    }
    reqPane.innerHTML = list
      .map((r) => {
        const other = r.sender_detail.id === currentUser.id ? r.receiver_detail : r.sender_detail;
        let btns = "";
        if (kind === "incoming") {
          btns = `
            <div style="display:flex;gap:6px;">
              <button class="mini-btn" onclick="actFollowRequest(${r.id}, 'accept', () => document.getElementById('tabIncomingReqs').click())">Accept</button>
              <button class="mini-btn" style="background:var(--danger);" onclick="actFollowRequest(${r.id}, 'reject', () => document.getElementById('tabIncomingReqs').click())">Reject</button>
            </div>`;
        } else if (kind === "outgoing") {
          btns = `<button class="mini-btn" onclick="actFollowRequest(${r.id}, 'cancel', () => document.getElementById('tabOutgoingReqs').click())">Cancel</button>`;
        } else {
          btns = `<button class="mini-btn" onclick="startChat('${other.id}')">Message</button>`;
        }
        return `
          <div class="conv-item" style="justify-content:space-between;cursor:default;">
            <div style="display:flex;align-items:center;gap:10px;min-width:0;">
              <div class="avatar">${initials(other.full_name)}</div>
              <div style="min-width:0;">
                <div class="conv-name">${escapeHtml(other.full_name)}</div>
                <div class="conv-preview">@${escapeHtml(other.username)}</div>
              </div>
            </div>
            ${btns}
          </div>
        `;
      })
      .join("");
  }

  document.getElementById("tabFindUsers").addEventListener("click", () => {
    setTab("tabFindUsers");
    reqPane.classList.add("hidden");
    searchPane.classList.remove("hidden");
  });
  document.getElementById("tabIncomingReqs").addEventListener("click", () => {
    setTab("tabIncomingReqs");
    renderFollowTab("incoming");
  });
  document.getElementById("tabOutgoingReqs").addEventListener("click", () => {
    setTab("tabOutgoingReqs");
    renderFollowTab("outgoing");
  });
  document.getElementById("tabConnections").addEventListener("click", () => {
    setTab("tabConnections");
    renderFollowTab("connections");
  });

  document.getElementById("userSearchInp").addEventListener("input", (e) => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => renderSearchResults(e.target.value), 220);
  });
  renderSearchResults("");
});

window.sendFollowRequest = async (receiverId, onDone) => {
  const res = await apiFetch("/contacts/follow-requests/send/", {
    method: "POST",
    body: JSON.stringify({ receiver_id: receiverId }),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) return showToast(data.detail || "Could not send request", "error");
  showToast("Follow request sent", "success");
  if (onDone) onDone();
  else document.getElementById("userSearchInp")?.dispatchEvent(new Event("input"));
};

window.actFollowRequest = async (reqId, action, onDone) => {
  const res = await apiFetch(`/contacts/follow-requests/${reqId}/${action}/`, { method: "POST" });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) return showToast(data.detail || "Action failed", "error");
  showToast(`Request ${action}ed`, "success");
  if (onDone) onDone();
};

window.startChat = async (userId) => {
  const res = await apiFetch("/chat/conversations/", {
    method: "POST",
    body: JSON.stringify({ recipient_id: userId }),
  });
  if (res.ok) {
    const conv = await res.json();
    document.getElementById("modalBackdrop").classList.add("hidden");
    await loadConversations();
    openConversation(conv);
  } else {
    const err = await res.json().catch(() => ({}));
    showToast(err.detail || "Cannot start conversation", "error");
  }
};

document.getElementById("openNewGroupBtn").addEventListener("click", async () => {
  const res = await apiFetch("/auth/users/search/");
  const users = (await res.json()).results || [];
  openModal(
    "Create Group",
    `
    <input id="grpName" class="modal-input" placeholder="Group Name" />
    <input id="grpDesc" class="modal-input" placeholder="Description (optional)" />
    <div style="max-height:180px;overflow-y:auto;margin-bottom:12px;">
      ${users.map((u) => `<label style="display:flex;gap:8px;margin-bottom:6px;"><input type="checkbox" class="grp-member" value="${u.id}" /> ${u.full_name} (@${u.username})</label>`).join("")}
    </div>
    <button class="btn-primary" id="createGrpBtn">Create Group</button>
    `
  );
  document.getElementById("createGrpBtn").addEventListener("click", async () => {
    const name = document.getElementById("grpName").value.trim();
    const description = document.getElementById("grpDesc").value.trim();
    const member_ids = Array.from(document.querySelectorAll(".grp-member:checked")).map((c) => c.value);
    if (!name) return;
    await apiFetch("/groups/", {
      method: "POST",
      body: JSON.stringify({ name, description, member_ids }),
    });
    document.getElementById("modalBackdrop").classList.add("hidden");
    loadConversations();
  });
});

document.getElementById("openProfileBtn").addEventListener("click", () => {
  openModal(
    "Profile & Settings",
    `
    <div class="profile-tabs">
      <button class="profile-tab active" data-ptab="general">Profile</button>
      <button class="profile-tab" data-ptab="privacy">Privacy</button>
      <button class="profile-tab" data-ptab="appearance">Appearance</button>
      <button class="profile-tab" data-ptab="security">Security</button>
    </div>
    <div id="ptab-general">
      <input id="profName" class="modal-input" value="${currentUser.full_name || ""}" placeholder="Full Name" />
      <input id="profPhone" class="modal-input" value="${currentUser.phone_number || ""}" placeholder="Phone Number" />
      <input id="profAbout" class="modal-input" value="${currentUser.about || ""}" placeholder="About" />
      <label style="font-size:12px;color:var(--text-muted);display:block;margin-bottom:6px;">Update Profile Picture</label>
      <input type="file" id="profAvatarFile" accept="image/*" style="margin-bottom:12px;font-size:12px;color:#94a3b8;" />
      <button class="btn-primary" id="saveProfBtn">Save Profile</button>
    </div>
    <div id="ptab-privacy" class="hidden">
      <label style="font-size:12px;color:var(--text-muted);">Last Seen Visibility</label>
      <select id="privLastSeen" class="modal-input">
        <option value="everyone" ${currentUser.privacy_last_seen === "everyone" ? "selected" : ""}>Everyone</option>
        <option value="contacts" ${currentUser.privacy_last_seen === "contacts" ? "selected" : ""}>Contacts</option>
        <option value="nobody" ${currentUser.privacy_last_seen === "nobody" ? "selected" : ""}>Nobody</option>
      </select>
      <label style="font-size:12px;color:var(--text-muted);">Online Status Visibility</label>
      <select id="privOnline" class="modal-input">
        <option value="everyone" ${currentUser.privacy_online_status === "everyone" ? "selected" : ""}>Everyone</option>
        <option value="contacts" ${currentUser.privacy_online_status === "contacts" ? "selected" : ""}>Contacts</option>
        <option value="nobody" ${currentUser.privacy_online_status === "nobody" ? "selected" : ""}>Nobody</option>
      </select>
      <label style="display:flex;gap:8px;align-items:center;margin-bottom:12px;font-size:13px;">
        <input type="checkbox" id="privReceipts" ${currentUser.read_receipts_enabled !== false ? "checked" : ""} /> Read Receipts
      </label>
      <button class="btn-primary" id="savePrivacyBtn">Save Privacy</button>
    </div>
    <div id="ptab-appearance" class="hidden">
      <select id="profTheme" class="modal-input">
        <option value="dark" ${currentUser.theme_preference === "dark" ? "selected" : ""}>Dark Glass Theme</option>
        <option value="light" ${currentUser.theme_preference === "light" ? "selected" : ""}>Light Glass Theme</option>
      </select>
      <select id="profFont" class="modal-input">
        <option value="small" ${currentUser.font_size === "small" ? "selected" : ""}>Small Font</option>
        <option value="medium" ${currentUser.font_size === "medium" ? "selected" : ""}>Medium Font</option>
        <option value="large" ${currentUser.font_size === "large" ? "selected" : ""}>Large Font</option>
      </select>
      <button class="btn-primary" id="saveAppearBtn">Save Appearance</button>
    </div>
    <div id="ptab-security" class="hidden">
      <input type="password" id="oldPassInp" class="modal-input" placeholder="Current Password" />
      <input type="password" id="newPassInp" class="modal-input" placeholder="New Password (min 6 chars)" />
      <button class="btn-primary" id="changePassBtn" style="margin-bottom:10px;">Change Password</button>
      <button class="btn-danger" id="logoutBtn" style="margin-bottom:8px;">Log Out</button>
    </div>
    `
  );

  document.querySelectorAll(".profile-tab").forEach((t) => {
    t.addEventListener("click", () => {
      document.querySelectorAll(".profile-tab").forEach((x) => x.classList.remove("active"));
      t.classList.add("active");
      ["general", "privacy", "appearance", "security"].forEach((p) => {
        document.getElementById(`ptab-${p}`).classList.toggle("hidden", p !== t.dataset.ptab);
      });
    });
  });

  document.getElementById("saveProfBtn").addEventListener("click", async () => {
    const fd = new FormData();
    fd.append("full_name", document.getElementById("profName").value);
    fd.append("phone_number", document.getElementById("profPhone").value);
    fd.append("about", document.getElementById("profAbout").value);
    const file = document.getElementById("profAvatarFile").files[0];
    if (file) fd.append("avatar", file);
    const res = await apiFetch("/auth/profile/", { method: "PATCH", body: fd });
    if (res.ok) {
      currentUser = await res.json();
      document.getElementById("myName").textContent = currentUser.full_name;
      setAvatar(document.getElementById("myAvatar"), currentUser.avatar_url, currentUser.full_name);
      showToast("Profile updated!");
      document.getElementById("modalBackdrop").classList.add("hidden");
    }
  });

  document.getElementById("savePrivacyBtn").addEventListener("click", async () => {
    const res = await apiFetch("/auth/profile/", {
      method: "PATCH",
      body: JSON.stringify({
        privacy_last_seen: document.getElementById("privLastSeen").value,
        privacy_online_status: document.getElementById("privOnline").value,
        read_receipts_enabled: document.getElementById("privReceipts").checked,
      }),
    });
    if (res.ok) {
      currentUser = await res.json();
      showToast("Privacy settings saved!");
    }
  });

  document.getElementById("saveAppearBtn").addEventListener("click", async () => {
    const res = await apiFetch("/auth/profile/", {
      method: "PATCH",
      body: JSON.stringify({
        theme_preference: document.getElementById("profTheme").value,
        font_size: document.getElementById("profFont").value,
      }),
    });
    if (res.ok) {
      currentUser = await res.json();
      document.body.classList.toggle("light-theme", currentUser.theme_preference === "light");
      showToast("Appearance updated!");
    }
  });

  document.getElementById("changePassBtn").addEventListener("click", async () => {
    const res = await apiFetch("/auth/change-password/", {
      method: "POST",
      body: JSON.stringify({
        old_password: document.getElementById("oldPassInp").value,
        new_password: document.getElementById("newPassInp").value,
      }),
    });
    const data = await res.json();
    showToast(data.detail || "Done", res.ok ? "success" : "error");
  });

  document.getElementById("logoutBtn").addEventListener("click", async () => {
    await apiFetch("/auth/logout/", { method: "POST" });
    localStorage.clear();
    window.location.href = "auth.html";
  });
});

document.getElementById("openStatusBtn").addEventListener("click", async () => {
  const res = await apiFetch("/status/");
  const rawStatuses = (await res.json()).results || [];

  // Group statuses by user_id and deduplicate by status id
  const seenIds = new Set();
  const groupedMap = new Map();
  rawStatuses.forEach((s) => {
    if (seenIds.has(s.id)) return;
    seenIds.add(s.id);
    const uid = String(s.user);
    if (!groupedMap.has(uid)) {
      groupedMap.set(uid, {
        user: s.user_detail || { id: uid, full_name: "User" },
        items: [],
      });
    }
    groupedMap.get(uid).items.push(s);
  });
  const storyGroups = Array.from(groupedMap.values());
  window._storyGroups = storyGroups;

  openModal(
    "Status / Stories",
    `
    <div style="margin-bottom:14px;padding:12px;border-radius:12px;background:rgba(255,255,255,0.05);border:1px solid var(--glass-border);">
      <div style="display:flex;gap:8px;margin-bottom:8px;">
        <select id="statusTypeSel" class="modal-input" style="margin:0;width:110px;">
          <option value="text">Text</option>
          <option value="image">Image</option>
          <option value="video">Video</option>
        </select>
        <input id="statusColorInp" type="color" value="#4c1d95" title="Background Color" style="width:42px;height:38px;border:none;background:none;cursor:pointer;" />
      </div>
      <input id="newStatusText" class="modal-input" placeholder="Share a status update..." />
      <input id="newStatusFile" type="file" accept="image/*,video/mp4,video/webm,video/ogg,video/quicktime" class="hidden" style="margin-bottom:8px;font-size:12px;color:#94a3b8;" />
      <div id="statusMediaPreview" class="hidden" style="margin-bottom:10px;text-align:center;"></div>
      <div id="statusUploadProgressWrap" class="hidden" style="margin-bottom:10px;">
        <div style="height:6px;background:rgba(255,255,255,0.12);border-radius:999px;overflow:hidden;">
          <div id="statusUploadProgressBar" style="height:100%;width:0%;background:var(--accent-cyan);transition:width 0.15s;"></div>
        </div>
        <span id="statusUploadProgressText" style="font-size:11px;color:var(--text-muted);">Uploading 0%</span>
      </div>
      <button class="btn-primary" id="postStatusBtn">Post Status</button>
    </div>
    <div>
      ${storyGroups.map((g, idx) => `
        <div class="conv-item" onclick="launchStory(${idx})">
          <div class="avatar" style="border:2px solid var(--accent-cyan);">
            ${g.user.avatar_url ? `<img src="${g.user.avatar_url}" alt="" />` : initials(g.user.full_name)}
          </div>
          <div class="conv-meta">
            <div class="conv-top">
              <span class="conv-name">${g.user.full_name}</span>
              <span class="conv-time">${formatTime(g.items[0].created_at)}</span>
            </div>
            <div class="conv-preview">${g.items.length} ${g.items.length === 1 ? "story" : "stories"} • Click to view</div>
          </div>
        </div>
      `).join("") || "<p style='color:var(--text-muted);text-align:center;'>No active statuses.</p>"}
    </div>
    `
  );

  const typeSel = document.getElementById("statusTypeSel");
  const fileInp = document.getElementById("newStatusFile");
  const colorInp = document.getElementById("statusColorInp");
  const previewEl = document.getElementById("statusMediaPreview");
  typeSel.addEventListener("change", () => {
    const isMedia = typeSel.value !== "text";
    fileInp.classList.toggle("hidden", !isMedia);
    colorInp.classList.toggle("hidden", isMedia);
    previewEl.classList.add("hidden");
    previewEl.innerHTML = "";
  });

  fileInp.addEventListener("change", () => {
    const file = fileInp.files[0];
    if (!file) return;
    const objUrl = URL.createObjectURL(file);
    previewEl.classList.remove("hidden");
    if (typeSel.value === "video") {
      previewEl.innerHTML = `<video src="${objUrl}" controls style="max-height:160px;max-width:100%;border-radius:10px;"></video>`;
    } else {
      previewEl.innerHTML = `<img src="${objUrl}" style="max-height:160px;max-width:100%;border-radius:10px;object-fit:contain;" />`;
    }
  });

  document.getElementById("postStatusBtn").addEventListener("click", (e) => {
    const btn = e.currentTarget;
    if (btn.disabled) return;
    const stType = typeSel.value;
    const textVal = document.getElementById("newStatusText").value.trim();
    const file = fileInp.files[0];

    if (stType === "text" && !textVal) return showToast("Please enter status text", "error");
    if (stType !== "text" && !file) return showToast("Please select a file", "error");

    btn.disabled = true;
    const progWrap = document.getElementById("statusUploadProgressWrap");
    const progBar = document.getElementById("statusUploadProgressBar");
    const progText = document.getElementById("statusUploadProgressText");
    if (file) progWrap.classList.remove("hidden");

    const fd = new FormData();
    fd.append("status_type", stType);
    fd.append("text_content", textVal);
    fd.append("background_color", colorInp.value);
    if (file) fd.append("media_file", file);

    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${API}/status/`);
    xhr.setRequestHeader("Authorization", `Token ${token}`);
    xhr.upload.onprogress = (ev) => {
      if (ev.lengthComputable) {
        const pct = Math.round((ev.loaded / ev.total) * 100);
        progBar.style.width = `${pct}%`;
        progText.textContent = `Uploading ${pct}%`;
      }
    };
    xhr.onload = () => {
      btn.disabled = false;
      if (xhr.status >= 200 && xhr.status < 300) {
        showToast("Status posted!");
        document.getElementById("modalBackdrop").classList.add("hidden");
      } else {
        let msg = "Failed to post status";
        try { msg = JSON.parse(xhr.responseText).detail || msg; } catch {}
        showToast(msg, "error");
      }
    };
    xhr.onerror = () => {
      btn.disabled = false;
      showToast("Network error while uploading status", "error");
    };
    xhr.send(fd);
  });
});

// Full-Screen Story Viewer
let storyState = { group: null, index: 0, timer: null, paused: false, progress: 0 };

window.launchStory = (groupIdx) => {
  const group = (window._storyGroups || [])[groupIdx];
  if (!group) return;
  document.getElementById("modalBackdrop").classList.add("hidden");
  storyState = { group, index: 0, timer: null, paused: false, progress: 0 };
  document.getElementById("storyViewer").classList.remove("hidden");
  renderStory();
};

function closeStoryViewer() {
  clearInterval(storyState.timer);
  const vid = document.querySelector("#storyStage video");
  if (vid) vid.pause();
  document.getElementById("storyViewer").classList.add("hidden");
}

function renderStory() {
  clearInterval(storyState.timer);
  const { group, index } = storyState;
  const item = group.items[index];
  if (!item) return closeStoryViewer();

  setAvatar(document.getElementById("storyUserAvatar"), group.user.avatar_url, group.user.full_name);
  document.getElementById("storyUserName").textContent = group.user.full_name;
  document.getElementById("storyTime").textContent = formatTime(item.created_at);

  const delBtn = document.getElementById("storyDeleteBtn");
  delBtn.classList.toggle("hidden", String(item.user) !== String(currentUser.id));

  // Progress bars
  const barsEl = document.getElementById("storyProgressBars");
  barsEl.innerHTML = group.items
    .map((_, i) => `<div class="story-bar-track"><div class="story-bar-fill" id="sbar-${i}" style="width:${i < index ? "100%" : "0%"}"></div></div>`)
    .join("");

  const stage = document.getElementById("storyStage");
  stage.style.background = item.status_type === "text" ? (item.background_color || "#4c1d95") : "#0f172a";

  const muteBtn = document.getElementById("storyMuteBtn");
  muteBtn.classList.add("hidden");

  if (item.status_type === "image" && item.media_url) {
    stage.innerHTML = `<img src="${item.media_url}" alt="Status" />`;
    startStoryTimer(5000);
  } else if (item.status_type === "video" && item.media_url) {
    muteBtn.classList.remove("hidden");
    stage.innerHTML = `<video src="${item.media_url}" autoplay playsinline></video>`;
    const vid = stage.querySelector("video");
    vid.addEventListener("timeupdate", () => {
      if (vid.duration) {
        const pct = (vid.currentTime / vid.duration) * 100;
        const bar = document.getElementById(`sbar-${index}`);
        if (bar) bar.style.width = `${pct}%`;
      }
    });
    vid.addEventListener("ended", nextStory);
    vid.addEventListener("error", () => {
      stage.innerHTML = `<p>Unable to play video.</p>`;
      startStoryTimer(3000);
    });
  } else {
    stage.innerHTML = `<div class="story-text-card">${item.text_content || ""}</div>`;
    startStoryTimer(5000);
  }

  // Record view
  apiFetch(`/status/${item.id}/view/`, { method: "POST" }).catch(() => {});
}

function startStoryTimer(durationMs) {
  storyState.progress = 0;
  const step = 50;
  storyState.timer = setInterval(() => {
    if (storyState.paused) return;
    storyState.progress += (step / durationMs) * 100;
    const bar = document.getElementById(`sbar-${storyState.index}`);
    if (bar) bar.style.width = `${Math.min(storyState.progress, 100)}%`;
    if (storyState.progress >= 100) nextStory();
  }, step);
}

function nextStory() {
  if (storyState.index < storyState.group.items.length - 1) {
    storyState.index += 1;
    renderStory();
  } else {
    closeStoryViewer();
  }
}

function prevStory() {
  if (storyState.index > 0) {
    storyState.index -= 1;
    renderStory();
  }
}

document.getElementById("storyCloseBtn").addEventListener("click", closeStoryViewer);
document.getElementById("storyNextZone").addEventListener("click", nextStory);
document.getElementById("storyPrevZone").addEventListener("click", prevStory);
document.getElementById("storyMuteBtn").addEventListener("click", () => {
  const vid = document.querySelector("#storyStage video");
  if (vid) {
    vid.muted = !vid.muted;
    showToast(vid.muted ? "Muted" : "Unmuted");
  }
});
document.getElementById("storyPauseBtn").addEventListener("click", () => {
  storyState.paused = !storyState.paused;
  const vid = document.querySelector("#storyStage video");
  if (vid) storyState.paused ? vid.pause() : vid.play();
});
document.getElementById("storyDeleteBtn").addEventListener("click", async () => {
  const item = storyState.group.items[storyState.index];
  if (!item) return;
  await apiFetch(`/status/${item.id}/`, { method: "DELETE" });
  showToast("Status deleted");
  closeStoryViewer();
});

// Keyboard & Swipe navigation for Story Viewer
document.addEventListener("keydown", (e) => {
  if (document.getElementById("storyViewer").classList.contains("hidden")) return;
  if (e.key === "Escape") closeStoryViewer();
  if (e.key === "ArrowRight") nextStory();
  if (e.key === "ArrowLeft") prevStory();
  if (e.key === " ") {
    e.preventDefault();
    document.getElementById("storyPauseBtn").click();
  }
});

let touchStartX = 0;
document.getElementById("storyViewer").addEventListener("touchstart", (e) => {
  touchStartX = e.changedTouches[0].screenX;
});
document.getElementById("storyViewer").addEventListener("touchend", (e) => {
  const diff = e.changedTouches[0].screenX - touchStartX;
  if (diff < -40) nextStory();
  if (diff > 40) prevStory();
});

async function loadNotificationsCount() {
  const res = await apiFetch("/notifications/");
  if (!res.ok) return;
  const list = (await res.json()).results || [];
  const unread = list.filter((n) => !n.is_read).length;
  const badge = document.getElementById("notifBadge");
  badge.textContent = unread;
  badge.classList.toggle("hidden", unread === 0);
}

document.getElementById("openNotifBtn").addEventListener("click", async () => {
  openModal("Notifications", `<p style="font-size:13px;color:var(--text-muted);padding:12px;">Loading notifications...</p>`);
  try {
    const res = await apiFetch("/notifications/");
    if (!res.ok) {
      document.getElementById("modalBody").innerHTML = `<p style="font-size:13px;color:var(--danger);padding:12px;">Failed to load notifications.</p>`;
      return;
    }
    const list = (await res.json()).results || [];
    if (!list.length) {
      document.getElementById("modalBody").innerHTML = `<p style="font-size:13px;color:var(--text-muted);padding:12px;text-align:center;">No notifications yet.</p>`;
    } else {
      document.getElementById("modalBody").innerHTML = `<div style="display:flex;flex-direction:column;gap:8px;max-height:360px;overflow-y:auto;">${list
        .map((n) => {
          const isUnread = !n.is_read;
          const isFollowReq = n.data && n.data.event === "follow_request" && n.data.request_id;
          const convId = n.data && n.data.conversation_id;
          const actionsHtml = isFollowReq
            ? `<div style="display:flex;gap:6px;margin-top:8px;">
                <button class="mini-btn" onclick="actFollowRequest(${n.data.request_id}, 'accept', () => document.getElementById('openNotifBtn').click())">Accept</button>
                <button class="mini-btn" style="background:var(--danger);" onclick="actFollowRequest(${n.data.request_id}, 'reject', () => document.getElementById('openNotifBtn').click())">Reject</button>
              </div>`
            : "";
          const clickAttr = convId ? `onclick="openConvFromNotif('${convId}')" style="cursor:pointer;` : `style="`;
          return `
            <div ${clickAttr}padding:10px 12px;border-radius:12px;border:1px solid var(--glass-border);background:${isUnread ? "rgba(34,211,238,0.08)" : "rgba(255,255,255,0.03)"};">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
                <strong style="font-size:13px;">${escapeHtml(n.title)}</strong>
                ${isUnread ? `<span style="width:8px;height:8px;border-radius:50%;background:var(--accent-cyan);flex-shrink:0;"></span>` : ""}
              </div>
              <p style="font-size:12px;color:var(--text-muted);margin-top:3px;">${escapeHtml(n.body)}</p>
              ${actionsHtml}
            </div>`;
        })
        .join("")}</div>`;
    }
    await apiFetch("/notifications/read/", { method: "POST", body: JSON.stringify({}) });
    loadNotificationsCount();
  } catch {
    document.getElementById("modalBody").innerHTML = `<p style="font-size:13px;color:var(--danger);padding:12px;">Network error loading notifications.</p>`;
  }
});

window.openConvFromNotif = async (convId) => {
  document.getElementById("modalBackdrop").classList.add("hidden");
  await loadConversations();
  const conv = conversations.find((c) => String(c.id) === String(convId));
  if (conv) openConversation(conv);
};

init();

// ==================== CALL HISTORY & WEBRTC CALLING ====================
let callState = {
  pc: null,
  localStream: null,
  callId: null,
  peerId: null,
  callType: "voice",
  facingMode: "user",
  timerInt: null,
  ringTimeout: null,
  seconds: 0,
  isCaller: false,
  muted: false,
  camOff: false,
  pendingIceCandidates: [],
};

document.getElementById("openCallsBtn").addEventListener("click", async () => {
  const res = await apiFetch("/calls/history/");
  const calls = (await res.json()).results || [];
  openModal(
    "Call History",
    calls.length
      ? calls.map((c) => {
          const isOut = String(c.caller) === String(currentUser.id);
          const peer = isOut ? c.receiver_detail : c.caller_detail;
          const dur = c.duration ? `${Math.floor(c.duration / 60)}m ${c.duration % 60}s` : c.status;
          return `
            <div class="conv-item">
              <div class="avatar">${peer?.avatar_url ? `<img src="${peer.avatar_url}" />` : initials(peer?.full_name)}</div>
              <div class="conv-meta">
                <div class="conv-top">
                  <span class="conv-name">${peer?.full_name || "User"}</span>
                  <span class="conv-time">${new Date(c.created_at).toLocaleDateString()}</span>
                </div>
                <div class="conv-bottom">
                  <span class="conv-preview">${isOut ? "↗ Outgoing" : "↙ Incoming"} ${c.call_type} • ${dur}</span>
                  <button class="mini-btn" onclick="initiateCall('${peer?.id}', '${(peer?.full_name || "User").replace(/'/g, "")}', '${peer?.avatar_url || ""}', '${c.call_type}', '${c.conversation || ""}')">Call</button>
                </div>
              </div>
            </div>`;
        }).join("")
      : `<p style="color:var(--text-muted);text-align:center;">No call history yet.</p>`
  );
});

document.getElementById("voiceCallBtn").addEventListener("click", () => {
  if (!activeConv || activeConv.is_group) return showToast("1-to-1 calls only", "error");
  initiateCall(activeConv.other_user.id, activeConv.other_user.full_name, activeConv.other_user.avatar_url, "voice", activeConv.id);
});

document.getElementById("videoCallBtn").addEventListener("click", () => {
  if (!activeConv || activeConv.is_group) return showToast("1-to-1 calls only", "error");
  initiateCall(activeConv.other_user.id, activeConv.other_user.full_name, activeConv.other_user.avatar_url, "video", activeConv.id);
});

function showCallUI(peerName, peerAvatar, callType, statusText, isIncoming) {
  document.getElementById("modalBackdrop").classList.add("hidden");
  document.getElementById("callPeerName").textContent = peerName || "User";
  setAvatar(document.getElementById("callPeerAvatar"), peerAvatar, peerName);
  document.getElementById("callTypeLabel").textContent = callType === "video" ? "Video Call" : "Voice Call";
  document.getElementById("callStatusText").textContent = statusText;
  document.getElementById("callTimerText").classList.add("hidden");
  document.getElementById("callVideoStage").classList.toggle("hidden", callType !== "video");

  document.getElementById("acceptCallBtn").classList.toggle("hidden", !isIncoming);
  document.getElementById("rejectCallBtn").classList.toggle("hidden", !isIncoming);
  document.getElementById("endCallBtn").classList.toggle("hidden", isIncoming);

  const isVid = callType === "video";
  document.getElementById("toggleVideoBtn").classList.toggle("hidden", !isVid);
  document.getElementById("switchCameraBtn").classList.toggle("hidden", !isVid);
  document.getElementById("fullscreenCallBtn").classList.toggle("hidden", !isVid);

  document.getElementById("callModal").classList.remove("hidden");
}

async function createPeerConnection(callId) {
  let iceServers = [{ urls: "stun:stun.l.google.com:19302" }];
  try {
    const iceRes = await apiFetch("/calls/ice-config/");
    if (iceRes.ok) {
      const iceData = await iceRes.json();
      if (Array.isArray(iceData.iceServers) && iceData.iceServers.length) {
        iceServers = iceData.iceServers;
      }
    }
  } catch (err) {
    console.warn("ICE config fetch failed, falling back to default STUN:", err);
  }
  const pc = new RTCPeerConnection({ iceServers });
  if (callState.localStream) {
    callState.localStream.getTracks().forEach((t) => pc.addTrack(t, callState.localStream));
  }

  pc.ontrack = (ev) => {
    const remoteStream = ev.streams && ev.streams[0] ? ev.streams[0] : new MediaStream([ev.track]);
    const remoteAudio = document.getElementById("remoteAudio");
    const remoteVideo = document.getElementById("remoteVideo");
    if (remoteAudio) {
      remoteAudio.srcObject = remoteStream;
      remoteAudio.play().catch(() => {});
    }
    if (remoteVideo) {
      remoteVideo.srcObject = remoteStream;
      remoteVideo.play().catch(() => {});
    }
  };
  pc.onicecandidate = (ev) => {
    if (ev.candidate && userSocket?.readyState === WebSocket.OPEN) {
      userSocket.send(JSON.stringify({ type: "ice_candidate", call_id: callId, candidate: ev.candidate }));
    }
  };
  pc.oniceconnectionstatechange = () => {
    const st = pc.iceConnectionState;
    if (st === "connected" || st === "completed") {
      document.getElementById("callStatusText").textContent = "Connected";
      startCallTimer();
    } else if (st === "failed") {
      console.error("WebRTC ICE connection failed");
      document.getElementById("callStatusText").textContent = "Connection failed";
    } else if (st === "disconnected") {
      document.getElementById("callStatusText").textContent = "Connection lost";
    }
  };
  return pc;
}

async function flushPendingIceCandidates() {
  if (!callState.pc || !callState.pc.remoteDescription) return;
  while (callState.pendingIceCandidates.length > 0) {
    const candidate = callState.pendingIceCandidates.shift();
    await callState.pc.addIceCandidate(new RTCIceCandidate(candidate)).catch(() => {});
  }
}

function startCallTimer() {
  if (callState.timerInt) return;
  callState.seconds = 0;
  const el = document.getElementById("callTimerText");
  el.classList.remove("hidden");
  callState.timerInt = setInterval(() => {
    callState.seconds += 1;
    const m = String(Math.floor(callState.seconds / 60)).padStart(2, "0");
    const s = String(callState.seconds % 60).padStart(2, "0");
    el.textContent = `${m}:${s}`;
  }, 1000);
}

window.initiateCall = async (peerId, peerName, peerAvatar, callType, convId) => {
  if (callState.callId || callState.pc || callState.localStream) {
    return showToast("Already in a call", "error");
  }
  try {
    callState.localStream = await navigator.mediaDevices.getUserMedia({ audio: true, video: callType === "video" });
  } catch (err) {
    return showToast(`Media permission error: ${err.message}`, "error");
  }

  const res = await apiFetch("/calls/initiate/", {
    method: "POST",
    body: JSON.stringify({ receiver_id: peerId, call_type: callType, conversation_id: convId || null }),
  });
  const data = await res.json();
  if (!res.ok) {
    callState.localStream.getTracks().forEach((t) => t.stop());
    callState.localStream = null;
    return showToast(data.detail || "Could not start call", "error");
  }

  callState.callId = data.id;
  callState.peerId = peerId;
  callState.callType = callType;
  callState.isCaller = true;
  document.getElementById("localVideo").srcObject = callState.localStream;
  showCallUI(peerName, peerAvatar, callType, "Calling...", false);

  userSocket.send(JSON.stringify({ type: "call_initiate", call_id: data.id, call_type: callType }));
  callState.ringTimeout = setTimeout(() => {
    if (callState.callId && !callState.timerInt) {
      userSocket.send(JSON.stringify({ type: "call_timeout", call_id: callState.callId }));
      showToast("No answer (missed call)", "error");
      cleanupCall();
    }
  }, 30000);
};

async function handleCallSignal(data) {
  if (data.type === "call_initiate") {
    if (callState.callId) {
      userSocket.send(JSON.stringify({ type: "call_busy", call_id: data.call_id }));
      return;
    }
    callState.callId = data.call_id;
    callState.peerId = data.from_user_id;
    callState.callType = data.call_type || "voice";
    callState.isCaller = false;
    showCallUI(data.from_user_name, data.from_user_avatar, callState.callType, `Incoming ${callState.callType} call...`, true);
    userSocket.send(JSON.stringify({ type: "call_ringing", call_id: data.call_id }));
  } else if (data.type === "call_ringing") {
    document.getElementById("callStatusText").textContent = "Ringing...";
  } else if (data.type === "call_accept") {
    clearTimeout(callState.ringTimeout);
    document.getElementById("callStatusText").textContent = "Connecting...";
    callState.pc = await createPeerConnection(callState.callId);
    const offer = await callState.pc.createOffer();
    await callState.pc.setLocalDescription(offer);
    userSocket.send(JSON.stringify({ type: "call_offer", call_id: callState.callId, offer }));
  } else if (data.type === "call_offer") {
    if (!callState.pc) callState.pc = await createPeerConnection(callState.callId);
    await callState.pc.setRemoteDescription(new RTCSessionDescription(data.offer));
    await flushPendingIceCandidates();
    const answer = await callState.pc.createAnswer();
    await callState.pc.setLocalDescription(answer);
    userSocket.send(JSON.stringify({ type: "call_answer", call_id: callState.callId, answer }));
  } else if (data.type === "call_answer" && callState.pc) {
    await callState.pc.setRemoteDescription(new RTCSessionDescription(data.answer));
    await flushPendingIceCandidates();
  } else if (data.type === "ice_candidate" && data.candidate) {
    if (callState.pc && callState.pc.remoteDescription) {
      await callState.pc.addIceCandidate(new RTCIceCandidate(data.candidate)).catch(() => {});
    } else {
      callState.pendingIceCandidates.push(data.candidate);
    }
  } else if (["call_reject", "call_busy", "call_cancel", "call_timeout", "call_end", "call_unavailable"].includes(data.type)) {
    showToast(`Call ${data.type.replace("call_", "")}`);
    cleanupCall();
  } else if (data.type === "call_error") {
    showToast(data.detail || "Call error", "error");
    cleanupCall();
  }
}

document.getElementById("acceptCallBtn").addEventListener("click", async () => {
  try {
    callState.localStream = await navigator.mediaDevices.getUserMedia({ audio: true, video: callState.callType === "video" });
    document.getElementById("localVideo").srcObject = callState.localStream;
    document.getElementById("acceptCallBtn").classList.add("hidden");
    document.getElementById("rejectCallBtn").classList.add("hidden");
    document.getElementById("endCallBtn").classList.remove("hidden");
    document.getElementById("callStatusText").textContent = "Connecting...";
    userSocket.send(JSON.stringify({ type: "call_accept", call_id: callState.callId }));
  } catch (err) {
    showToast(`Media error: ${err.message}`, "error");
    userSocket.send(JSON.stringify({ type: "call_reject", call_id: callState.callId }));
    cleanupCall();
  }
});

document.getElementById("rejectCallBtn").addEventListener("click", () => {
  if (callState.callId) userSocket.send(JSON.stringify({ type: "call_reject", call_id: callState.callId }));
  cleanupCall();
});

document.getElementById("endCallBtn").addEventListener("click", () => {
  if (callState.callId) {
    const ev = callState.isCaller && !callState.timerInt ? "call_cancel" : "call_end";
    userSocket.send(JSON.stringify({ type: ev, call_id: callState.callId }));
  }
  cleanupCall();
});

document.getElementById("muteAudioBtn").addEventListener("click", (e) => {
  if (!callState.localStream) return;
  callState.muted = !callState.muted;
  callState.localStream.getAudioTracks().forEach((t) => (t.enabled = !callState.muted));
  e.currentTarget.classList.toggle("active-off", callState.muted);
});

document.getElementById("toggleVideoBtn").addEventListener("click", (e) => {
  if (!callState.localStream) return;
  callState.camOff = !callState.camOff;
  callState.localStream.getVideoTracks().forEach((t) => (t.enabled = !callState.camOff));
  e.currentTarget.classList.toggle("active-off", callState.camOff);
});

document.getElementById("switchCameraBtn").addEventListener("click", async () => {
  if (!callState.localStream || callState.callType !== "video") return;
  callState.facingMode = callState.facingMode === "user" ? "environment" : "user";
  try {
    const newStream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: callState.facingMode } });
    const newTrack = newStream.getVideoTracks()[0];
    const sender = callState.pc?.getSenders().find((s) => s.track?.kind === "video");
    if (sender) await sender.replaceTrack(newTrack);
    const oldTrack = callState.localStream.getVideoTracks()[0];
    if (oldTrack) {
      callState.localStream.removeTrack(oldTrack);
      oldTrack.stop();
    }
    callState.localStream.addTrack(newTrack);
    document.getElementById("localVideo").srcObject = callState.localStream;
  } catch {
    showToast("Camera switch not supported on this device", "error");
  }
});

document.getElementById("fullscreenCallBtn").addEventListener("click", () => {
  const stage = document.getElementById("callVideoStage");
  if (!document.fullscreenElement) stage.requestFullscreen?.().catch(() => {});
  else document.exitFullscreen?.();
});

function cleanupCall() {
  clearInterval(callState.timerInt);
  clearTimeout(callState.ringTimeout);
  if (callState.pc) {
    callState.pc.onicecandidate = null;
    callState.pc.ontrack = null;
    callState.pc.close();
  }
  if (callState.localStream) {
    callState.localStream.getTracks().forEach((t) => t.stop());
  }
  document.getElementById("localVideo").srcObject = null;
  document.getElementById("remoteVideo").srcObject = null;
  const remoteAudio = document.getElementById("remoteAudio");
  if (remoteAudio) remoteAudio.srcObject = null;
  document.getElementById("callModal").classList.add("hidden");
  callState = { pc: null, localStream: null, callId: null, peerId: null, callType: "voice", facingMode: "user", timerInt: null, ringTimeout: null, seconds: 0, isCaller: false, muted: false, camOff: false, pendingIceCandidates: [] };
}
