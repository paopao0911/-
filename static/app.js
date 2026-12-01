/* SmartInventoryAI Frontend SPA */

const state = {
  user: null,
  appBound: false,
  currentView: "dashboard",
  meta: {
    categories: [],
    storage_locations: [],
    recommendation_labels: {},
  },
  settings: null,
  dashboard: null,
  inventory: [],
  inventoryFilters: {
    q: "",
    category: "all",
    storage_location: "all",
    status: "active",
    expiry_filter: "all",
  },
  habits: [],
  habitCounts: {},
  habitFilter: "all",
  habitSearch: "",
  history: [],
  historyFilters: { source: "all", q: "" },
  scanMode: "auto",
  scanImageFile: null,
  recognizedItems: [],
  recognizedImageUrl: null,
  recognizedReceiptDate: null,
  importPreview: null,
  chatHistory: [],
};

const VIEW_HEADERS = {
  dashboard: ["總覽儀表板", "掌握居家與冰箱物品效期、AI 購買頻率建議與補貨時機"],
  scan: ["AI 辨識與入庫", "後台 AI 自動辨識物品、歸類並估算保存期限（免任何設定）"],
  inventory: ["物品庫存與效期", "管理冰箱與居家各位置庫存，追蹤到期倒數與即時消耗"],
  habits: ["購買習慣與建議", "結合初始資料與使用後頻率，動態提供四種購買建議"],
  import: ["資料匯入與紀錄", "匯入 CSV / JSON / Excel 初始購買資料，並查閱完整歷史紀錄"],
};

const FIELD_LABELS = [
  { key: "name", label: "品名 *" },
  { key: "category", label: "分類" },
  { key: "storage_location", label: "存放位置" },
  { key: "quantity", label: "數量" },
  { key: "unit", label: "單位" },
  { key: "purchase_date", label: "購買日期" },
  { key: "expiry_date", label: "有效期限" },
  { key: "explicit_cycle_days", label: "平均購買週期(天)" },
  { key: "consumed_date", label: "用完日期" },
  { key: "notes", label: "備註" },
];

function escapeHtml(str) {
  if (str === null || str === undefined) return "";
  return String(str)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function todayIso() {
  return new Date().toISOString().slice(0, 10);
}

async function api(url, options = {}) {
  const res = await fetch(url, options);
  const contentType = res.headers.get("content-type") || "";
  const isJson = contentType.includes("application/json");
  const data = isJson ? await res.json() : await res.text();
  if (res.status === 401 && !url.startsWith("/api/auth/")) {
    showAuthScreen();
    throw new Error("請先登入帳號");
  }
  if (!res.ok) {
    const detail = isJson && data && data.detail ? data.detail : `請求失敗 (${res.status})`;
    throw new Error(detail);
  }
  return data;
}

function showToast(message, type = "info") {
  const container = document.getElementById("toastContainer");
  const toast = document.createElement("div");
  toast.className = `toast ${type === "error" ? "toast-error" : type === "success" ? "toast-success" : ""}`;
  toast.textContent = message;
  container.appendChild(toast);
  setTimeout(() => toast.remove(), 3600);
}

function expiryPillClass(status) {
  switch (status) {
    case "expired":
    case "urgent":
      return "pill-danger";
    case "warning":
      return "pill-amber";
    case "safe":
      return "pill-emerald";
    default:
      return "";
  }
}

function habitPillClass(rec) {
  switch (rec) {
    case "recommend_buy":
      return "pill-danger";
    case "recommend_small_buy":
      return "pill-amber";
    case "needs_confirmation":
      return "pill-indigo";
    case "no_need_to_buy":
      return "pill-emerald";
    default:
      return "";
  }
}

function switchView(viewName) {
  state.currentView = viewName;
  document.querySelectorAll(".view").forEach((el) => el.classList.remove("active"));
  document.getElementById(`view-${viewName}`).classList.add("active");

  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.view === viewName);
  });
  document.querySelectorAll(".mob-nav-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.view === viewName);
  });

  const [title, sub] = VIEW_HEADERS[viewName] || ["智庫管家 AI", ""];
  document.getElementById("pageTitle").textContent = title;
  document.getElementById("pageSubtitle").textContent = sub;
  document.getElementById("sidebar").classList.remove("open");

  if (viewName === "dashboard") loadDashboard();
  if (viewName === "inventory") loadInventory();
  if (viewName === "habits") loadHabits();
  if (viewName === "import") loadHistory();
}

function showAuthScreen() {
  state.user = null;
  state.chatHistory = [];
  resetChatLogUi();
  document.getElementById("appShell").hidden = true;
  document.getElementById("authScreen").hidden = false;
  document.getElementById("authTabLogin").classList.add("active");
  document.getElementById("authTabRegister").classList.remove("active");
  document.getElementById("loginForm").hidden = false;
  document.getElementById("registerForm").hidden = true;
}

function renderUserBadge() {
  const u = state.user;
  if (!u) return;
  document.getElementById("sidebarUserDisplay").textContent = u.display_name || u.username;
  document.getElementById("sidebarUsernameSub").textContent = `@${u.username}`;
  document.getElementById("topbarUserBadge").textContent = u.display_name || u.username;
}

async function enterAuthenticatedApp(user) {
  state.user = user;
  document.getElementById("authScreen").hidden = true;
  document.getElementById("appShell").hidden = false;
  renderUserBadge();

  if (!state.appBound) {
    const meta = await api("/api/meta");
    state.meta = meta;
    populateMetaSelects();
    document.getElementById("mPurchaseDate").value = todayIso();

    bindNavigation();
    bindDashboardChat();
    bindSettingsModal();
    bindNotificationDrawer();
    bindScanView();
    bindInventoryView();
    bindHabitsView();
    bindImportView();
    state.appBound = true;
  }

  await Promise.all([loadSettings(), loadDashboard()]);
}

function bindAuthEvents() {
  const tabLogin = document.getElementById("authTabLogin");
  const tabReg = document.getElementById("authTabRegister");
  const loginForm = document.getElementById("loginForm");
  const regForm = document.getElementById("registerForm");

  tabLogin.addEventListener("click", () => {
    tabLogin.classList.add("active");
    tabReg.classList.remove("active");
    loginForm.hidden = false;
    regForm.hidden = true;
  });

  tabReg.addEventListener("click", () => {
    tabReg.classList.add("active");
    tabLogin.classList.remove("active");
    regForm.hidden = false;
    loginForm.hidden = true;
  });

  loginForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const errBox = document.getElementById("loginErrorBox");
    errBox.hidden = true;
    try {
      const res = await api("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username: document.getElementById("loginUsername").value.trim(),
          password: document.getElementById("loginPassword").value,
        }),
      });
      await enterAuthenticatedApp(res.user);
      showToast(`歡迎回來，${res.user.display_name}！`, "success");
    } catch (err) {
      errBox.hidden = false;
      errBox.textContent = err.message;
    }
  });

  regForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const errBox = document.getElementById("registerErrorBox");
    errBox.hidden = true;
    try {
      const res = await api("/api/auth/register", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username: document.getElementById("regUsername").value.trim(),
          display_name: document.getElementById("regDisplayName").value.trim() || null,
          password: document.getElementById("regPassword").value,
        }),
      });
      await enterAuthenticatedApp(res.user);
      showToast("註冊成功，已為您建立獨立庫存空間！", "success");
    } catch (err) {
      errBox.hidden = false;
      errBox.textContent = err.message;
    }
  });
}

async function handleLogout() {
  try {
    await api("/api/auth/logout", { method: "POST" });
  } catch (_) {}
  showAuthScreen();
  showToast("已登出帳號");
}

async function initApp() {
  bindAuthEvents();
  try {
    const me = await api("/api/auth/me");
    if (me.authenticated && me.user) {
      await enterAuthenticatedApp(me.user);
    } else {
      showAuthScreen();
    }
  } catch (_) {
    showAuthScreen();
  }
}

function populateMetaSelects() {
  const catOptions = state.meta.categories
    .map((c) => `<option value="${escapeHtml(c)}">${escapeHtml(c)}</option>`)
    .join("");
  const locOptions = state.meta.storage_locations
    .map((l) => `<option value="${escapeHtml(l)}">${escapeHtml(l)}</option>`)
    .join("");

  document.getElementById("mCategory").innerHTML = catOptions;
  document.getElementById("mLocation").innerHTML = locOptions;
  document.getElementById("invCategoryFilter").innerHTML = `<option value="all">全部分類</option>${catOptions}`;
  document.getElementById("invLocationFilter").innerHTML = `<option value="all">全部存放位置</option>${locOptions}`;
}

function bindNavigation() {
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.view));
  });
  document.querySelectorAll(".mob-nav-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.view));
  });
  document.querySelectorAll("[data-goto]").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.goto));
  });
  document.getElementById("mobileMenuBtn").addEventListener("click", () => {
    document.getElementById("sidebar").classList.toggle("open");
  });
  document.getElementById("quickAddBtn").addEventListener("click", () => switchView("scan"));
  document.getElementById("welcomeLoadDemoBtn").addEventListener("click", handleLoadDemo);
  document.getElementById("logoutBtnSidebar").addEventListener("click", handleLogout);
  document.getElementById("logoutBtnTop").addEventListener("click", handleLogout);
}

/* ---------------- Settings ---------------- */

async function loadSettings() {
  const s = await api("/api/settings");
  state.settings = s;
  renderAiStatusIndicators();
}

function renderAiStatusIndicators() {
  const s = state.settings;
  if (!s || !s.ai_engine) return;
  const eng = s.ai_engine;

  const dot = document.getElementById("sidebarAiDot");
  dot.classList.toggle("ready", Boolean(eng.ready));
  document.getElementById("sidebarAiLabel").textContent = eng.label || "AI 引擎就緒";
  document.getElementById("sidebarAiSub").textContent = eng.detail || "後台自動運行中";
  document.getElementById("scanProviderBadge").textContent = eng.vision_supported
    ? `${eng.label}（支援拍照＋文字）`
    : `${eng.label}（文字歸類模式）`;

  const modalDot = document.getElementById("modalAiDot");
  if (modalDot) modalDot.classList.toggle("ready", Boolean(eng.ready));
  const modalLabel = document.getElementById("modalAiLabel");
  if (modalLabel) modalLabel.textContent = eng.label || "後台 AI 引擎就緒";
  const modalDetail = document.getElementById("modalAiDetail");
  if (modalDetail) modalDetail.textContent = eng.detail || "系統會自動調用 AI 模型";
}

function openSettingsModal() {
  const s = state.settings;
  if (s) {
    document.getElementById("setUrgentDays").value = s.expiry_urgent_days;
    document.getElementById("setWarnDays").value = s.expiry_warn_days;
    renderAiStatusIndicators();
  }
  document.getElementById("settingsModal").hidden = false;
}

function bindSettingsModal() {
  document.getElementById("openSettingsFromSidebar").addEventListener("click", openSettingsModal);
  document.getElementById("openSettingsTopBtn").addEventListener("click", openSettingsModal);
  document.getElementById("closeSettingsBtn").addEventListener("click", () => {
    document.getElementById("settingsModal").hidden = true;
  });

  document.getElementById("saveSettingsBtn").addEventListener("click", async () => {
    try {
      const payload = buildSettingsPayload();
      const updated = await api("/api/settings", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      state.settings = updated;
      renderAiStatusIndicators();
      showToast("提醒設定已儲存", "success");
      document.getElementById("settingsModal").hidden = true;
      loadDashboard();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("enableNotifPermBtn").addEventListener("click", async () => {
    if (!("Notification" in window)) {
      showToast("此瀏覽器不支援桌面通知", "error");
      return;
    }
    const perm = await Notification.requestPermission();
    showToast(perm === "granted" ? "已開啟瀏覽器過期通知" : "未授權瀏覽器通知", perm === "granted" ? "success" : "info");
  });
}

function buildSettingsPayload() {
  return {
    expiry_urgent_days: parseInt(document.getElementById("setUrgentDays").value || "3", 10),
    expiry_warn_days: parseInt(document.getElementById("setWarnDays").value || "7", 10),
  };
}

/* ---------------- Dashboard ---------------- */

async function loadDashboard() {
  const data = await api("/api/dashboard");
  state.dashboard = data;
  const k = data.kpis;

  document.getElementById("emptyWelcomeBanner").hidden = !(k.active_items_count === 0 && k.history_count === 0);

  document.getElementById("kpiActiveCount").textContent = k.active_items_count;
  document.getElementById("kpiHistorySub").textContent = `累計 ${k.history_count} 筆購買紀錄`;

  document.getElementById("kpiExpiringCount").textContent = k.expiring_alerts_count;
  document.getElementById("kpiExpiryBreakdown").textContent =
    `已過期 ${k.expired_count} · 緊急 ${k.urgent_expiring_count} · 注意 ${k.warning_expiring_count}`;

  const buyTotal = k.recommend_buy_count + k.recommend_small_buy_count;
  document.getElementById("kpiBuyCount").textContent = buyTotal;
  document.getElementById("kpiBuyBreakdown").textContent =
    `建議購買 ${k.recommend_buy_count} · 建議少量購買 ${k.recommend_small_buy_count}`;

  document.getElementById("kpiConfirmCount").textContent = k.needs_confirmation_count;

  // Badges
  const expBadge = document.getElementById("navExpiryBadge");
  expBadge.hidden = k.expiring_alerts_count === 0;
  expBadge.textContent = k.expiring_alerts_count;

  const habitAttn = buyTotal + k.needs_confirmation_count;
  const habitBadge = document.getElementById("navHabitBadge");
  habitBadge.hidden = habitAttn === 0;
  habitBadge.textContent = habitAttn;

  const bellTotal = k.expiring_alerts_count + habitAttn;
  const bellCount = document.getElementById("bellCount");
  bellCount.hidden = bellTotal === 0;
  bellCount.textContent = bellTotal;

  // Expiry Alerts list
  const expBox = document.getElementById("dashboardExpiryList");
  if (!data.expiry_alerts.length) {
    expBox.innerHTML = `<div class="empty-state">目前沒有即將過期或已過期的物品。</div>`;
  } else {
    expBox.innerHTML = data.expiry_alerts
      .map(
        (a) => `
      <div class="alert-row">
        <div>
          <div class="alert-row-title">${escapeHtml(a.name)} <span class="pill">${escapeHtml(a.storage_location)}</span></div>
          <div class="alert-row-sub">${escapeHtml(a.category)} · 剩 ${a.quantity} ${escapeHtml(a.unit)} · 效期 ${escapeHtml(a.expiry_date || "未設")}</div>
        </div>
        <div style="display:flex; align-items:center; gap:6px;">
          <span class="pill ${expiryPillClass(a.expiry_status)}">${escapeHtml(a.expiry_label)}</span>
          <button class="btn btn-outline btn-sm" onclick="quickConsumeItem(${a.item_id})">用完</button>
        </div>
      </div>`
      )
      .join("");
  }

  // Habit pills & list
  const hc = data.habit_counts;
  document.getElementById("dashboardHabitPills").innerHTML = `
    <span class="pill pill-danger">建議購買：${hc.recommend_buy}</span>
    <span class="pill pill-amber">建議少量購買：${hc.recommend_small_buy}</span>
    <span class="pill pill-indigo">請使用者確認：${hc.needs_confirmation}</span>
    <span class="pill pill-emerald">暫時不需購買：${hc.no_need_to_buy}</span>
  `;

  const habBox = document.getElementById("dashboardHabitList");
  if (!data.top_habits.length) {
    habBox.innerHTML = `<div class="empty-state">目前尚無待補貨或待確認品項。</div>`;
  } else {
    habBox.innerHTML = data.top_habits
      .map(
        (h) => `
      <div class="alert-row">
        <div>
          <div class="alert-row-title">${escapeHtml(h.item_name)}</div>
          <div class="alert-row-sub">${escapeHtml(h.reason)}</div>
        </div>
        <span class="pill ${habitPillClass(h.recommendation)}">${escapeHtml(h.recommendation_label)}</span>
      </div>`
      )
      .join("");
  }

  // Category Distribution SVG/Bars
  const chartBox = document.getElementById("categoryChartContainer");
  if (!data.category_distribution.length) {
    chartBox.innerHTML = `<div class="empty-state">尚無分類統計資料</div>`;
  } else {
    const maxCount = Math.max(...data.category_distribution.map((c) => c.count), 1);
    chartBox.innerHTML = data.category_distribution
      .map((c) => {
        const pct = Math.round((c.count / maxCount) * 100);
        return `
        <div class="bar-row">
          <span>${escapeHtml(c.category)}</span>
          <div class="bar-track"><div class="bar-fill" style="width:${pct}%"></div></div>
          <strong>${c.count}</strong>
        </div>`;
      })
      .join("");
  }
}

function resetChatLogUi() {
  const log = document.getElementById("aiChatLog");
  if (!log) return;
  log.innerHTML = `<div class="chat-bubble chat-ai">您好！我是您的 AI 庫存管家。您可以直接打字問我「這週應該買什麼？」、「有哪些快過期可以煮晚餐？」或查詢任何物品庫存。</div>`;
}

function appendChatBubble(role, text) {
  const log = document.getElementById("aiChatLog");
  const div = document.createElement("div");
  div.className = `chat-bubble ${role === "user" ? "chat-user" : "chat-ai"}`;
  div.textContent = text;
  log.appendChild(div);
  log.scrollTop = log.scrollHeight;
  return div;
}

async function sendAiChatQuestion(rawText) {
  const text = (rawText || "").trim();
  if (!text) return;
  const input = document.getElementById("aiChatInput");
  const sendBtn = document.getElementById("aiChatSendBtn");

  appendChatBubble("user", text);
  input.value = "";
  sendBtn.disabled = true;
  sendBtn.textContent = "思考中...";
  const pendingBubble = appendChatBubble("assistant", "正在查詢您的庫存與購買習慣...");

  try {
    const res = await api("/api/ai/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        message: text,
        history: state.chatHistory.slice(-6),
      }),
    });
    pendingBubble.textContent = res.reply;
    state.chatHistory.push({ role: "user", content: text });
    state.chatHistory.push({ role: "assistant", content: res.reply });
  } catch (err) {
    pendingBubble.textContent = `回覆失敗：${err.message}`;
    showToast(err.message, "error");
  } finally {
    sendBtn.disabled = false;
    sendBtn.textContent = "送出";
    const log = document.getElementById("aiChatLog");
    log.scrollTop = log.scrollHeight;
  }
}

function bindDashboardChat() {
  document.getElementById("aiChatForm").addEventListener("submit", (e) => {
    e.preventDefault();
    sendAiChatQuestion(document.getElementById("aiChatInput").value);
  });

  document.querySelectorAll("#aiQuickChips .chip").forEach((chip) => {
    chip.addEventListener("click", () => sendAiChatQuestion(chip.dataset.q));
  });

  document.getElementById("clearAiChatBtn").addEventListener("click", () => {
    state.chatHistory = [];
    resetChatLogUi();
  });

  document.getElementById("generateAdviceBtn").addEventListener("click", async () => {
    const btn = document.getElementById("generateAdviceBtn");
    btn.disabled = true;
    btn.textContent = "分析中...";
    const pendingBubble = appendChatBubble("assistant", "正在整理今日採買與防浪費摘要...");
    try {
      const res = await api("/api/ai/advice", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({}),
      });
      pendingBubble.textContent = res.advice;
      state.chatHistory.push({ role: "assistant", content: res.advice });
    } catch (err) {
      pendingBubble.textContent = `無法產生 AI 摘要：${err.message}`;
      showToast(err.message, "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "一鍵今日摘要";
    }
  });
}

/* ---------------- Notification Drawer ---------------- */

function bindNotificationDrawer() {
  document.getElementById("notifBellBtn").addEventListener("click", openNotificationDrawer);
  document.getElementById("closeNotifBtn").addEventListener("click", closeNotificationDrawer);
  document.getElementById("notifBackdrop").addEventListener("click", closeNotificationDrawer);
}

async function openNotificationDrawer() {
  document.getElementById("notifBackdrop").hidden = false;
  document.getElementById("notifDrawer").hidden = false;
  const body = document.getElementById("notifDrawerBody");
  body.innerHTML = `<div class="empty-state">載入提醒中...</div>`;

  const data = await api("/api/reminders");
  const blocks = [];

  if (data.expiry_alerts.length) {
    blocks.push(`<div class="step-title">效期提醒（${data.expiry_alerts.length}）</div>`);
    data.expiry_alerts.forEach((a) => {
      blocks.push(`
        <div class="alert-row">
          <div>
            <div class="alert-row-title">${escapeHtml(a.name)}</div>
            <div class="alert-row-sub">${escapeHtml(a.expiry_label)} · ${escapeHtml(a.storage_location)}</div>
          </div>
          <button class="btn btn-outline btn-sm" onclick="snoozeAlert('${escapeHtml(a.alert_key)}')">延後1天</button>
        </div>
      `);
    });
  }

  if (data.habit_alerts.length) {
    blocks.push(`<div class="step-title" style="margin-top:8px;">購買習慣建議（${data.habit_alerts.length}）</div>`);
    data.habit_alerts.forEach((h) => {
      blocks.push(`
        <div class="alert-row">
          <div>
            <div class="alert-row-title">${escapeHtml(h.item_name)}</div>
            <div class="alert-row-sub">${escapeHtml(h.reason)}</div>
          </div>
          <span class="pill ${habitPillClass(h.recommendation)}">${escapeHtml(h.recommendation_label)}</span>
        </div>
      `);
    });
  }

  body.innerHTML = blocks.length ? blocks.join("") : `<div class="empty-state">目前沒有待處理提醒！</div>`;
}

function closeNotificationDrawer() {
  document.getElementById("notifBackdrop").hidden = true;
  document.getElementById("notifDrawer").hidden = true;
}

window.snoozeAlert = async (alertKey) => {
  await api("/api/reminders/snooze", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ alert_key: alertKey, days: 1 }),
  });
  showToast("已暫緩提醒 1 天");
  openNotificationDrawer();
  loadDashboard();
};

/* ---------------- AI Scan & Manual Add ---------------- */

function setScanMode(mode) {
  state.scanMode = mode;
  document.querySelectorAll("#scanModeChips .chip").forEach((c) => {
    c.classList.toggle("active", c.dataset.mode === mode);
  });
}

async function compressImageFile(file, maxDim = 1440, quality = 0.82) {
  if (!file || !file.type.startsWith("image/")) return file;
  try {
    const imgUrl = URL.createObjectURL(file);
    const img = await new Promise((resolve, reject) => {
      const el = new Image();
      el.onload = () => resolve(el);
      el.onerror = reject;
      el.src = imgUrl;
    });
    URL.revokeObjectURL(imgUrl);

    let { width, height } = img;
    if (width <= maxDim && height <= maxDim && file.size <= 900 * 1024) {
      return file;
    }
    const scale = Math.min(1, maxDim / Math.max(width, height));
    const targetW = Math.max(1, Math.round(width * scale));
    const targetH = Math.max(1, Math.round(height * scale));

    const canvas = document.createElement("canvas");
    canvas.width = targetW;
    canvas.height = targetH;
    const ctx = canvas.getContext("2d");
    ctx.drawImage(img, 0, 0, targetW, targetH);

    const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", quality));
    if (!blob) return file;
    const baseName = (file.name || "photo").replace(/\.[^.]+$/, "");
    return new File([blob], `${baseName}.jpg`, { type: "image/jpeg" });
  } catch (_) {
    return file;
  }
}

function bindScanView() {
  const dropzone = document.getElementById("imageDropzone");
  const fileInput = document.getElementById("scanImageInput");
  const cameraReceiptInput = document.getElementById("cameraReceiptInput");
  const cameraItemInput = document.getElementById("cameraItemInput");

  document.getElementById("btnCameraReceipt").addEventListener("click", () => {
    setScanMode("receipt");
    cameraReceiptInput.click();
  });
  document.getElementById("btnCameraItem").addEventListener("click", () => {
    setScanMode("item");
    cameraItemInput.click();
  });
  document.getElementById("btnPickImage").addEventListener("click", () => {
    fileInput.click();
  });

  document.querySelectorAll("#scanModeChips .chip").forEach((chip) => {
    chip.addEventListener("click", () => setScanMode(chip.dataset.mode));
  });

  cameraReceiptInput.addEventListener("change", () => {
    if (cameraReceiptInput.files[0]) {
      setScanMode("receipt");
      setScanImage(cameraReceiptInput.files[0]);
    }
  });
  cameraItemInput.addEventListener("change", () => {
    if (cameraItemInput.files[0]) {
      setScanMode("item");
      setScanImage(cameraItemInput.files[0]);
    }
  });

  dropzone.addEventListener("click", (e) => {
    if (e.target.id === "clearScanImageBtn") return;
    fileInput.click();
  });
  dropzone.addEventListener("dragover", (e) => {
    e.preventDefault();
    dropzone.classList.add("dragover");
  });
  dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
  dropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropzone.classList.remove("dragover");
    if (e.dataTransfer.files[0]) setScanImage(e.dataTransfer.files[0]);
  });

  fileInput.addEventListener("change", () => {
    if (fileInput.files[0]) setScanImage(fileInput.files[0]);
  });

  document.getElementById("clearScanImageBtn").addEventListener("click", (e) => {
    e.stopPropagation();
    clearScanImage();
  });

  document.getElementById("fillSampleScanTextBtn").addEventListener("click", () => {
    document.getElementById("scanTextInput").value =
      "剛去超市買了光泉全脂鮮乳 2 瓶、洗選雞蛋 1 盒、板豆腐 2 盒、奇異果 6 顆、洗碗精補充包 1 袋";
  });

  document.getElementById("runAiRecognizeBtn").addEventListener("click", runAiRecognize);
  document.getElementById("saveAllRecognizedBtn").addEventListener("click", saveAllRecognized);
  document.getElementById("manualItemForm").addEventListener("submit", handleManualAdd);
}

async function setScanImage(rawFile) {
  const origKb = Math.round(rawFile.size / 1024);
  const compressed = await compressImageFile(rawFile);
  const newKb = Math.round(compressed.size / 1024);
  state.scanImageFile = compressed;

  const hintEl = document.getElementById("scanCompressionHint");
  if (hintEl) {
    hintEl.textContent =
      compressed !== rawFile
        ? `已自動最佳化圖片 (${origKb} KB → ${newKb} KB)`
        : `圖片大小：${newKb} KB`;
  }

  const reader = new FileReader();
  reader.onload = (ev) => {
    document.getElementById("scanImagePreview").src = ev.target.result;
    document.getElementById("uploadPlaceholder").hidden = true;
    document.getElementById("imagePreviewWrap").hidden = false;
  };
  reader.readAsDataURL(compressed);
}

function clearScanImage() {
  state.scanImageFile = null;
  document.getElementById("scanImageInput").value = "";
  document.getElementById("cameraReceiptInput").value = "";
  document.getElementById("cameraItemInput").value = "";
  const hintEl = document.getElementById("scanCompressionHint");
  if (hintEl) hintEl.textContent = "";
  document.getElementById("uploadPlaceholder").hidden = false;
  document.getElementById("imagePreviewWrap").hidden = true;
}

async function runAiRecognize() {
  const errBox = document.getElementById("scanErrorBanner");
  errBox.hidden = true;
  const text = document.getElementById("scanTextInput").value.trim();

  if (!state.scanImageFile && !text) {
    errBox.hidden = false;
    errBox.textContent = "請先拍照上傳發票／物品圖片，或輸入文字描述。";
    return;
  }

  const btn = document.getElementById("runAiRecognizeBtn");
  const btnText = document.getElementById("recognizeBtnText");
  btn.disabled = true;
  btnText.textContent = state.scanMode === "receipt" ? "AI 解析發票明細中..." : "AI 辨識與歸類中...";

  try {
    const formData = new FormData();
    if (state.scanImageFile) formData.append("image", state.scanImageFile);
    if (text) formData.append("text", text);
    formData.append("mode", state.scanMode);

    const res = await api("/api/ai/recognize", { method: "POST", body: formData });
    state.recognizedItems = res.items || [];
    state.recognizedImageUrl = res.image_url || null;
    state.recognizedReceiptDate = res.receipt_date || null;
    const summaryPrefix = res.receipt_date ? `發票日期 ${res.receipt_date} · ` : "";
    renderRecognizedItems(summaryPrefix + (res.summary || ""));
  } catch (err) {
    errBox.hidden = false;
    errBox.textContent = err.message;
    showToast(err.message, "error");
  } finally {
    btn.disabled = false;
    btnText.textContent = "開始 AI 辨識與自動歸類";
  }
}

function renderRecognizedItems(summary) {
  const panel = document.getElementById("recognizedResultsPanel");
  const grid = document.getElementById("recognizedCardsGrid");
  document.getElementById("recognizedSummaryText").textContent = summary || "";

  if (!state.recognizedItems.length) {
    panel.hidden = false;
    grid.innerHTML = `<div class="empty-state">AI 未能辨識出明確物品，請嘗試更清楚的照片或補充文字。</div>`;
    return;
  }

  const catOptions = (selected) =>
    state.meta.categories
      .map((c) => `<option value="${escapeHtml(c)}" ${c === selected ? "selected" : ""}>${escapeHtml(c)}</option>`)
      .join("");
  const locOptions = (selected) =>
    state.meta.storage_locations
      .map((l) => `<option value="${escapeHtml(l)}" ${l === selected ? "selected" : ""}>${escapeHtml(l)}</option>`)
      .join("");

  grid.innerHTML = state.recognizedItems
    .map(
      (item, idx) => `
    <div class="recognized-card" data-idx="${idx}">
      <div class="recognized-card-head">
        <span class="pill pill-teal">信心度 ${Math.round((item.confidence || 0.85) * 100)}%</span>
        <button type="button" class="btn btn-text btn-sm" onclick="removeRecognizedItem(${idx})">移除</button>
      </div>
      <div class="form-group">
        <label>品名</label>
        <input class="rec-name" value="${escapeHtml(item.name)}" />
      </div>
      <div class="form-row-2">
        <div class="form-group">
          <label>AI 自動分類</label>
          <select class="rec-cat">${catOptions(item.category)}</select>
        </div>
        <div class="form-group">
          <label>存放位置</label>
          <select class="rec-loc">${locOptions(item.storage_location)}</select>
        </div>
      </div>
      <div class="form-row-2">
        <div class="form-group">
          <label>數量</label>
          <input class="rec-qty" type="number" step="0.5" min="0" value="${item.quantity}" />
        </div>
        <div class="form-group">
          <label>單位</label>
          <input class="rec-unit" value="${escapeHtml(item.unit)}" />
        </div>
      </div>
      <div class="form-group">
        <label>預估有效期限（${item.expiry_source === "packaging" ? "包裝辨識" : "AI 推估"}）</label>
        <input class="rec-exp" type="date" value="${escapeHtml(item.suggested_expiry_date || "")}" />
      </div>
      <div class="form-group">
        <label>保存建議</label>
        <input class="rec-tip" value="${escapeHtml(item.storage_tip || "")}" />
      </div>
    </div>`
    )
    .join("");
  panel.hidden = false;
}

window.removeRecognizedItem = (idx) => {
  state.recognizedItems.splice(idx, 1);
  renderRecognizedItems();
};

async function saveAllRecognized() {
  const cards = document.querySelectorAll("#recognizedCardsGrid .recognized-card");
  if (!cards.length) return;
  let saved = 0;
  for (const card of cards) {
    const idx = parseInt(card.dataset.idx, 10);
    const orig = state.recognizedItems[idx] || {};
    const payload = {
      name: card.querySelector(".rec-name").value.trim(),
      category: card.querySelector(".rec-cat").value,
      storage_location: card.querySelector(".rec-loc").value,
      quantity: parseFloat(card.querySelector(".rec-qty").value || "1"),
      unit: card.querySelector(".rec-unit").value.trim() || "個",
      purchase_date: state.recognizedReceiptDate || todayIso(),
      expiry_date: card.querySelector(".rec-exp").value || null,
      ai_confidence: orig.confidence ?? 0.85,
      ai_notes: card.querySelector(".rec-tip").value.trim() || null,
      image_url: state.recognizedImageUrl,
      record_purchase_history: true,
      history_source: "usage",
    };
    if (!payload.name) continue;
    await api("/api/items", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    saved += 1;
  }
  showToast(`已成功入庫 ${saved} 項物品並同步更新購買習慣！`, "success");
  state.recognizedItems = [];
  document.getElementById("recognizedResultsPanel").hidden = true;
  document.getElementById("scanTextInput").value = "";
  clearScanImage();
  loadDashboard();
}

async function handleManualAdd(e) {
  e.preventDefault();
  const cycleRaw = document.getElementById("mCycleDays").value.trim();
  const payload = {
    name: document.getElementById("mName").value.trim(),
    category: document.getElementById("mCategory").value,
    storage_location: document.getElementById("mLocation").value,
    quantity: parseFloat(document.getElementById("mQty").value || "1"),
    unit: document.getElementById("mUnit").value.trim() || "個",
    purchase_date: document.getElementById("mPurchaseDate").value || todayIso(),
    expiry_date: document.getElementById("mExpiryDate").value || null,
    ai_notes: document.getElementById("mNotes").value.trim() || null,
    record_purchase_history: true,
    history_source: document.getElementById("mSource").value,
    explicit_cycle_days: cycleRaw ? parseFloat(cycleRaw) : null,
  };
  try {
    await api("/api/items", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    showToast(`已新增「${payload.name}」`, "success");
    e.target.reset();
    document.getElementById("mPurchaseDate").value = todayIso();
    document.getElementById("mQty").value = "1";
    document.getElementById("mUnit").value = "個";
    loadDashboard();
  } catch (err) {
    showToast(err.message, "error");
  }
}

/* ---------------- Inventory View ---------------- */

function bindInventoryView() {
  document.getElementById("invSearchInput").addEventListener("input", (e) => {
    state.inventoryFilters.q = e.target.value;
    loadInventory();
  });
  document.getElementById("invCategoryFilter").addEventListener("change", (e) => {
    state.inventoryFilters.category = e.target.value;
    loadInventory();
  });
  document.getElementById("invLocationFilter").addEventListener("change", (e) => {
    state.inventoryFilters.storage_location = e.target.value;
    loadInventory();
  });
  document.getElementById("invStatusFilter").addEventListener("change", (e) => {
    state.inventoryFilters.status = e.target.value;
    loadInventory();
  });
  document.querySelectorAll("#invExpiryChips .chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      document.querySelectorAll("#invExpiryChips .chip").forEach((c) => c.classList.remove("active"));
      chip.classList.add("active");
      state.inventoryFilters.expiry_filter = chip.dataset.exp;
      loadInventory();
    });
  });
}

async function loadInventory() {
  const f = state.inventoryFilters;
  const params = new URLSearchParams({
    status: f.status,
    category: f.category,
    storage_location: f.storage_location,
    expiry_filter: f.expiry_filter,
    q: f.q,
  });
  const data = await api(`/api/items?${params.toString()}`);
  state.inventory = data.items || [];
  renderInventoryTable();
}

function renderInventoryTable() {
  const tbody = document.getElementById("inventoryTableBody");
  if (!state.inventory.length) {
    tbody.innerHTML = `<tr><td colspan="6"><div class="empty-state">目前篩選條件下沒有物品</div></td></tr>`;
    return;
  }

  tbody.innerHTML = state.inventory
    .map(
      (item) => `
    <tr>
      <td>
        <strong>${escapeHtml(item.name)}</strong>
        <span class="pill" style="margin-left:6px;">${escapeHtml(item.storage_location)}</span>
        ${item.ai_notes ? `<div class="alert-row-sub">${escapeHtml(item.ai_notes)}</div>` : ""}
      </td>
      <td><span class="pill pill-teal">${escapeHtml(item.category)}</span></td>
      <td>
        <div class="qty-control">
          <button class="qty-btn" onclick="adjustItemQty(${item.id}, -1)">-</button>
          <span><strong>${item.quantity}</strong> ${escapeHtml(item.unit)}</span>
          <button class="qty-btn" onclick="adjustItemQty(${item.id}, 1)">+</button>
        </div>
      </td>
      <td>${escapeHtml(item.purchase_date || "-")}</td>
      <td>
        <div>${escapeHtml(item.expiry_date || "未設定")}</div>
        <span class="pill ${expiryPillClass(item.expiry_status)}">${escapeHtml(item.expiry_label)}</span>
      </td>
      <td>
        <div class="row-actions">
          ${
            item.status === "active"
              ? `<button class="btn btn-soft btn-sm" onclick="quickConsumeItem(${item.id})">用完了</button>`
              : ""
          }
          <button class="btn btn-outline btn-sm" onclick="openRestockModal(${item.id})">補貨</button>
          <button class="btn btn-outline btn-sm" onclick="openEditItemModal(${item.id})">編輯</button>
          <button class="btn btn-danger-outline btn-sm" onclick="deleteItem(${item.id})">刪除</button>
        </div>
      </td>
    </tr>`
    )
    .join("");
}

window.adjustItemQty = async (id, delta) => {
  const item = state.inventory.find((x) => x.id === id);
  if (!item) return;
  if (delta < 0) {
    await api(`/api/items/${id}/consume`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ amount: Math.abs(delta) }),
    });
  } else {
    await api(`/api/items/${id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ quantity: item.quantity + delta, status: "active" }),
    });
  }
  loadInventory();
  loadDashboard();
};

window.quickConsumeItem = async (id) => {
  await api(`/api/items/${id}/consume`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({}),
  });
  showToast("已標記用完，並同步更新消耗日期供 AI 學習頻率", "success");
  if (state.currentView === "inventory") loadInventory();
  loadDashboard();
};

window.deleteItem = async (id) => {
  await api(`/api/items/${id}`, { method: "DELETE" });
  showToast("已刪除物品");
  loadInventory();
  loadDashboard();
};

window.openRestockModal = (id) => {
  const item = state.inventory.find((x) => x.id === id);
  if (!item) return;
  openActionModal(
    `補貨入庫：${item.name}`,
    `
    <div class="form-grid">
      <div class="form-row-2">
        <div class="form-group"><label>補貨數量 (${escapeHtml(item.unit)})</label><input id="actRestockQty" type="number" step="0.5" min="0.5" value="1" /></div>
        <div class="form-group"><label>購買日期</label><input id="actRestockDate" type="date" value="${todayIso()}" /></div>
      </div>
      <div class="form-group"><label>新有效期限（選填）</label><input id="actRestockExp" type="date" value="${escapeHtml(item.expiry_date || "")}" /></div>
      <div class="form-group"><label>備註</label><input id="actRestockNotes" value="補貨入庫" /></div>
    </div>`,
    `<button class="btn btn-primary" id="confirmRestockBtn">確認補貨（記錄使用後購買）</button>`
  );
  document.getElementById("confirmRestockBtn").addEventListener("click", async () => {
    await api(`/api/items/${id}/restock`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        quantity: parseFloat(document.getElementById("actRestockQty").value || "1"),
        purchase_date: document.getElementById("actRestockDate").value || todayIso(),
        expiry_date: document.getElementById("actRestockExp").value || null,
        notes: document.getElementById("actRestockNotes").value,
      }),
    });
    closeActionModal();
    showToast("補貨成功並已更新購買頻率", "success");
    loadInventory();
    loadDashboard();
  });
};

window.openEditItemModal = (id) => {
  const item = state.inventory.find((x) => x.id === id);
  if (!item) return;
  const catOptions = state.meta.categories
    .map((c) => `<option value="${escapeHtml(c)}" ${c === item.category ? "selected" : ""}>${escapeHtml(c)}</option>`)
    .join("");
  const locOptions = state.meta.storage_locations
    .map((l) => `<option value="${escapeHtml(l)}" ${l === item.storage_location ? "selected" : ""}>${escapeHtml(l)}</option>`)
    .join("");

  openActionModal(
    `編輯物品：${item.name}`,
    `
    <div class="form-grid">
      <div class="form-group"><label>物品名稱</label><input id="editName" value="${escapeHtml(item.name)}" /></div>
      <div class="form-row-2">
        <div class="form-group"><label>分類</label><select id="editCat">${catOptions}</select></div>
        <div class="form-group"><label>存放位置</label><select id="editLoc">${locOptions}</select></div>
      </div>
      <div class="form-row-2">
        <div class="form-group"><label>數量</label><input id="editQty" type="number" step="0.5" min="0" value="${item.quantity}" /></div>
        <div class="form-group"><label>單位</label><input id="editUnit" value="${escapeHtml(item.unit)}" /></div>
      </div>
      <div class="form-row-2">
        <div class="form-group"><label>購買日期</label><input id="editPDate" type="date" value="${escapeHtml(item.purchase_date || "")}" /></div>
        <div class="form-group"><label>有效期限</label><input id="editExp" type="date" value="${escapeHtml(item.expiry_date || "")}" /></div>
      </div>
      <div class="form-group"><label>備註</label><input id="editNotes" value="${escapeHtml(item.ai_notes || "")}" /></div>
    </div>`,
    `<button class="btn btn-primary" id="saveEditItemBtn">儲存變更</button>`
  );
  document.getElementById("saveEditItemBtn").addEventListener("click", async () => {
    await api(`/api/items/${id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: document.getElementById("editName").value.trim(),
        category: document.getElementById("editCat").value,
        storage_location: document.getElementById("editLoc").value,
        quantity: parseFloat(document.getElementById("editQty").value || "0"),
        unit: document.getElementById("editUnit").value.trim() || "個",
        purchase_date: document.getElementById("editPDate").value || null,
        expiry_date: document.getElementById("editExp").value || null,
        ai_notes: document.getElementById("editNotes").value.trim() || null,
      }),
    });
    closeActionModal();
    showToast("物品已更新", "success");
    loadInventory();
    loadDashboard();
  });
};

/* ---------------- Habits Center ---------------- */

function bindHabitsView() {
  document.querySelectorAll("#habitFilterTabs .habit-tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      document.querySelectorAll("#habitFilterTabs .habit-tab").forEach((t) => t.classList.remove("active"));
      tab.classList.add("active");
      state.habitFilter = tab.dataset.rec;
      loadHabits();
    });
  });
  document.getElementById("habitSearchInput").addEventListener("input", (e) => {
    state.habitSearch = e.target.value;
    loadHabits();
  });
}

async function loadHabits() {
  const params = new URLSearchParams({
    recommendation: state.habitFilter,
    q: state.habitSearch,
  });
  const data = await api(`/api/habits?${params.toString()}`);
  state.habits = data.habits || [];
  state.habitCounts = data.counts || {};

  document.getElementById("hCountAll").textContent = data.counts.all ?? 0;
  document.getElementById("hCountBuy").textContent = data.counts.recommend_buy ?? 0;
  document.getElementById("hCountSmall").textContent = data.counts.recommend_small_buy ?? 0;
  document.getElementById("hCountConfirm").textContent = data.counts.needs_confirmation ?? 0;
  document.getElementById("hCountNone").textContent = data.counts.no_need_to_buy ?? 0;

  renderHabitsGrid();
}

function renderHabitsGrid() {
  const grid = document.getElementById("habitCardsGrid");
  if (!state.habits.length) {
    grid.innerHTML = `<div class="panel empty-state">目前沒有符合條件的購買習慣品項，請先新增物品或匯入初始購買資料。</div>`;
    return;
  }

  grid.innerHTML = state.habits
    .map((h) => {
      const pct = h.cycle_progress !== null ? Math.min(100, Math.round(h.cycle_progress * 100)) : 0;
      const initText = h.initial_cycle_days ? `${h.initial_cycle_days} 天` : "無";
      const usageText = h.usage_cycle_days ? `${h.usage_cycle_days} 天` : "尚無";
      const blendedText = h.blended_cycle_days ? `${h.blended_cycle_days} 天` : "待確認";
      const usageWeightPct = Math.round((h.usage_weight || 0) * 100);

      return `
      <div class="habit-card">
        <div class="habit-card-top">
          <div>
            <div class="habit-title">${escapeHtml(h.item_name)}</div>
            <div class="alert-row-sub">${escapeHtml(h.category)} · 目前庫存 ${h.current_stock} ${escapeHtml(h.unit)} · 紀錄 ${h.total_records} 筆（初始 ${h.initial_record_count} / 使用後 ${h.usage_record_count}）</div>
          </div>
          <span class="pill ${habitPillClass(h.recommendation)}">${escapeHtml(h.recommendation_label)}</span>
        </div>

        <div class="habit-reason">${escapeHtml(h.reason)}</div>

        <div class="habit-metrics">
          <div class="metric-box">
            <div class="metric-label">初始基準週期</div>
            <div class="metric-val">${initText}</div>
          </div>
          <div class="metric-box">
            <div class="metric-label">使用後實際頻率</div>
            <div class="metric-val">${usageText}</div>
          </div>
          <div class="metric-box">
            <div class="metric-label">綜合週期（使用權重 ${usageWeightPct}%）</div>
            <div class="metric-val">${blendedText}</div>
          </div>
        </div>

        ${
          h.blended_cycle_days
            ? `
        <div class="progress-wrap">
          <div style="display:flex; justify-content:space-between;">
            <span>距離上次購買已過 ${h.days_since_last_purchase ?? 0} 天</span>
            <span>預估下次：${escapeHtml(h.estimated_next_purchase_date || "-")}</span>
          </div>
          <div class="progress-track"><div class="progress-fill" style="width:${pct}%"></div></div>
        </div>`
            : ""
        }

        <div class="row-actions">
          <button class="btn btn-soft btn-sm" onclick="openHabitConfirmModal('${escapeHtml(h.normalized_name)}', '${escapeHtml(h.item_name)}', ${h.current_stock}, '${escapeHtml(h.unit)}', ${h.blended_cycle_days || 14})">確認消耗／設定週期</button>
          <button class="btn btn-outline btn-sm" onclick="openHabitRestockModal('${escapeHtml(h.item_name)}', '${escapeHtml(h.category)}', '${escapeHtml(h.unit)}', ${h.avg_purchase_qty})">記錄本次購買</button>
          <button class="btn btn-outline btn-sm" onclick="openTimelineModal('${escapeHtml(h.normalized_name)}', '${escapeHtml(h.item_name)}')">購買時間軸</button>
        </div>
      </div>`;
    })
    .join("");
}

window.openHabitConfirmModal = (norm, name, stock, unit, defaultCycle) => {
  openActionModal(
    `確認消耗資訊：${name}`,
    `
    <div class="form-grid">
      <p style="margin:0; color:#475569; font-size:0.88rem;">當消耗資訊不足或系統庫存與實際不符時，您可以直接在此確認或補充平均購買週期：</p>
      <div class="form-group">
        <label>選擇確認方式</label>
        <select id="confirmActionSelect">
          <option value="mark_consumed">已全部用完（標記庫存為 0 並記錄消耗日期）</option>
          <option value="confirm_stock">更新實際剩餘庫存數量</option>
          <option value="set_cycle">設定平均購買週期天數</option>
        </select>
      </div>
      <div class="form-row-2">
        <div class="form-group">
          <label>實際剩餘數量 (${escapeHtml(unit)})</label>
          <input id="confirmActualStock" type="number" step="0.5" min="0" value="${stock}" />
        </div>
        <div class="form-group">
          <label>平均購買週期 (天)</label>
          <input id="confirmCycleDays" type="number" min="1" value="${Math.round(defaultCycle)}" />
        </div>
      </div>
    </div>`,
    `<button class="btn btn-primary" id="submitHabitConfirmBtn">確認更新</button>`
  );

  document.getElementById("submitHabitConfirmBtn").addEventListener("click", async () => {
    const action = document.getElementById("confirmActionSelect").value;
    await api("/api/habits/confirm", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        normalized_name: norm,
        action,
        actual_stock: parseFloat(document.getElementById("confirmActualStock").value || "0"),
        explicit_cycle_days: parseFloat(document.getElementById("confirmCycleDays").value || "14"),
        consumed_date: todayIso(),
      }),
    });
    closeActionModal();
    showToast("已更新消耗與購買週期設定", "success");
    loadHabits();
    loadDashboard();
  });
};

window.openHabitRestockModal = (name, category, unit, avgQty) => {
  openActionModal(
    `記錄使用後購買：${name}`,
    `
    <div class="form-grid">
      <div class="form-row-2">
        <div class="form-group"><label>購買數量 (${escapeHtml(unit)})</label><input id="hBuyQty" type="number" step="0.5" min="0.5" value="${avgQty || 1}" /></div>
        <div class="form-group"><label>購買日期</label><input id="hBuyDate" type="date" value="${todayIso()}" /></div>
      </div>
      <div class="form-group"><label>有效期限（選填）</label><input id="hBuyExp" type="date" /></div>
    </div>`,
    `<button class="btn btn-primary" id="submitHabitBuyBtn">儲存並加入庫存</button>`
  );

  document.getElementById("submitHabitBuyBtn").addEventListener("click", async () => {
    await api("/api/items", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name,
        category,
        quantity: parseFloat(document.getElementById("hBuyQty").value || "1"),
        unit,
        purchase_date: document.getElementById("hBuyDate").value || todayIso(),
        expiry_date: document.getElementById("hBuyExp").value || null,
        record_purchase_history: true,
        history_source: "usage",
        ai_notes: "從購買習慣中心補貨",
      }),
    });
    closeActionModal();
    showToast(`已記錄「${name}」購買並同步入庫`, "success");
    loadHabits();
    loadDashboard();
  });
};

window.openTimelineModal = async (norm, name) => {
  openActionModal(`購買頻率時間軸：${name}`, `<div class="empty-state">載入中...</div>`, "");
  const data = await api(`/api/habits/${encodeURIComponent(norm)}/history`);
  const rows = data.history || [];
  document.getElementById("actionModalBody").innerHTML = rows.length
    ? rows
        .map(
          (r) => `
      <div class="alert-row">
        <div>
          <div class="alert-row-title">${escapeHtml(r.purchase_date)} · ${r.quantity} ${escapeHtml(r.unit)}</div>
          <div class="alert-row-sub">
            ${r.consumed_date ? `用完日：${escapeHtml(r.consumed_date)}` : "尚未記錄用完日"}
            ${r.explicit_cycle_days ? ` · 設定週期 ${r.explicit_cycle_days} 天` : ""}
            ${r.notes ? ` · ${escapeHtml(r.notes)}` : ""}
          </div>
        </div>
        <span class="pill ${r.source === "initial" ? "pill-indigo" : "pill-teal"}">
          ${r.source === "initial" ? "初始資料" : "使用後紀錄"}
        </span>
      </div>`
        )
        .join("")
    : `<div class="empty-state">尚無歷史紀錄</div>`;
};

/* ---------------- Import & History View ---------------- */

function bindImportView() {
  const drop = document.getElementById("importDropzone");
  const fileInput = document.getElementById("importFileInput");

  drop.addEventListener("click", () => fileInput.click());
  drop.addEventListener("dragover", (e) => {
    e.preventDefault();
    drop.classList.add("dragover");
  });
  drop.addEventListener("dragleave", () => drop.classList.remove("dragover"));
  drop.addEventListener("drop", (e) => {
    e.preventDefault();
    drop.classList.remove("dragover");
    if (e.dataTransfer.files[0]) uploadPreviewFile(e.dataTransfer.files[0]);
  });

  fileInput.addEventListener("change", () => {
    if (fileInput.files[0]) uploadPreviewFile(fileInput.files[0]);
  });

  document.getElementById("commitImportBtn").addEventListener("click", commitImport);
  document.getElementById("cancelImportBtn").addEventListener("click", () => {
    state.importPreview = null;
    document.getElementById("importStep2").hidden = true;
    document.getElementById("importFileNameHint").textContent = "尚未選擇檔案";
  });

  document.getElementById("loadDemoBtn").addEventListener("click", handleLoadDemo);
  document.getElementById("resetDataBtn").addEventListener("click", handleResetData);
  document.getElementById("clearAllHistoryBtn").addEventListener("click", handleClearAllHistory);
  document.getElementById("histSourceFilter").addEventListener("change", (e) => {
    state.historyFilters.source = e.target.value;
    loadHistory();
  });
  document.getElementById("histSearchInput").addEventListener("input", (e) => {
    state.historyFilters.q = e.target.value;
    loadHistory();
  });
}

async function uploadPreviewFile(file) {
  document.getElementById("importResultBox").hidden = true;
  document.getElementById("importFileNameHint").textContent = `解析中：${file.name}...`;
  const formData = new FormData();
  formData.append("file", file);

  try {
    const preview = await api("/api/import/preview", { method: "POST", body: formData });
    state.importPreview = preview;
    document.getElementById("importFileNameHint").textContent = `${preview.filename}（共 ${preview.total_rows} 筆資料）`;
    renderImportStep2(preview);
  } catch (err) {
    document.getElementById("importFileNameHint").textContent = "解析失敗";
    showToast(err.message, "error");
  }
}

function renderImportStep2(preview) {
  const headerOpts = (selected) =>
    `<option value="">（不對應）</option>` +
    preview.headers
      .map((h) => `<option value="${escapeHtml(h)}" ${h === selected ? "selected" : ""}>${escapeHtml(h)}</option>`)
      .join("");

  document.getElementById("mappingGrid").innerHTML = FIELD_LABELS.map(
    (f) => `
    <div class="form-group">
      <label>${escapeHtml(f.label)}</label>
      <select class="map-select" data-field="${f.key}">
        ${headerOpts(preview.suggested_mapping[f.key] || "")}
      </select>
    </div>`
  ).join("");

  const ths = preview.headers.map((h) => `<th>${escapeHtml(h)}</th>`).join("");
  const trs = preview.sample_rows
    .map(
      (r) =>
        `<tr>${preview.headers.map((h) => `<td>${escapeHtml(r[h] ?? "")}</td>`).join("")}</tr>`
    )
    .join("");
  document.getElementById("importPreviewTableWrap").innerHTML =
    `<table class="data-table"><thead><tr>${ths}</tr></thead><tbody>${trs}</tbody></table>`;

  document.getElementById("importStep2").hidden = false;
}

async function commitImport() {
  if (!state.importPreview) return;
  const mapping = {};
  document.querySelectorAll(".map-select").forEach((sel) => {
    if (sel.value) mapping[sel.dataset.field] = sel.value;
  });

  try {
    const res = await api("/api/import/commit", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        preview_token: state.importPreview.preview_token,
        mapping,
        source: document.getElementById("importSourceSelect").value,
        sync_to_inventory: document.getElementById("importSyncInventory").checked,
      }),
    });
    const box = document.getElementById("importResultBox");
    box.hidden = false;
    box.textContent = `匯入成功！共寫入 ${res.imported_history_count} 筆購買歷史、同步建立 ${res.synced_inventory_count} 項在庫物品` +
      (res.skipped_count ? `（略過 ${res.skipped_count} 筆）` : "");
    document.getElementById("importStep2").hidden = true;
    state.importPreview = null;
    document.getElementById("importFileInput").value = "";
    loadHistory();
    loadDashboard();
    showToast("初始／歷史資料匯入完成", "success");
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function loadHistory() {
  const params = new URLSearchParams({
    source: state.historyFilters.source,
    q: state.historyFilters.q,
  });
  const data = await api(`/api/history?${params.toString()}`);
  state.history = data.history || [];
  const tbody = document.getElementById("historyTableBody");
  if (!state.history.length) {
    tbody.innerHTML = `<tr><td colspan="9"><div class="empty-state">尚無購買紀錄</div></td></tr>`;
    return;
  }
  tbody.innerHTML = state.history
    .map(
      (h) => `
    <tr>
      <td><strong>${escapeHtml(h.item_name)}</strong></td>
      <td>${escapeHtml(h.category || "-")}</td>
      <td>${h.quantity} ${escapeHtml(h.unit)}</td>
      <td>${escapeHtml(h.purchase_date)}</td>
      <td>${escapeHtml(h.consumed_date || "-")}</td>
      <td>
        <span class="pill ${h.source === "initial" ? "pill-indigo" : "pill-teal"}">
          ${h.source === "initial" ? "初始資料" : "使用後紀錄"}
        </span>
      </td>
      <td>${h.explicit_cycle_days ? `${h.explicit_cycle_days} 天` : "-"}</td>
      <td>${escapeHtml(h.notes || "-")}</td>
      <td><button class="btn btn-danger-outline btn-sm" onclick="deleteHistory(${h.id})">刪除</button></td>
    </tr>`
    )
    .join("");
}

window.deleteHistory = async (id) => {
  await api(`/api/history/${id}`, { method: "DELETE" });
  showToast("已刪除歷史紀錄");
  loadHistory();
  loadDashboard();
};

async function handleLoadDemo() {
  await api("/api/demo/load", { method: "POST" });
  showToast("已載入展示範例資料！", "success");
  loadDashboard();
  if (state.currentView === "inventory") loadInventory();
  if (state.currentView === "habits") loadHabits();
  if (state.currentView === "import") loadHistory();
}

async function handleClearAllHistory() {
  if (!confirm("確定要清除目前帳號的全部購買與消耗歷史紀錄嗎？（在庫物品會保留，此操作無法復原）")) return;
  try {
    const res = await api("/api/history", { method: "DELETE" });
    showToast(`已清除 ${res.deleted_count} 筆歷史紀錄`, "success");
    loadHistory();
    loadDashboard();
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function handleResetData() {
  if (!confirm("確定要清空所有庫存與購買習慣資料嗎？（提醒天數設定會保留）")) return;
  await api("/api/demo/reset", { method: "POST" });
  showToast("已清空全部資料");
  loadDashboard();
  loadHistory();
}

/* ---------------- Generic Action Modal ---------------- */

function openActionModal(title, bodyHtml, footerHtml) {
  document.getElementById("actionModalTitle").textContent = title;
  document.getElementById("actionModalBody").innerHTML = bodyHtml;
  document.getElementById("actionModalFooter").innerHTML = footerHtml;
  document.getElementById("actionModal").hidden = false;
}

function closeActionModal() {
  document.getElementById("actionModal").hidden = true;
}

document.getElementById("closeActionModalBtn").addEventListener("click", closeActionModal);

document.addEventListener("DOMContentLoaded", initApp);
