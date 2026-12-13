/* SmartInventoryAI Consumer Frontend SPA */

const state = {
  user: null,
  authConfig: {
    google_client_id: null,
    google_login_enabled: false,
    persistent_db: false,
  },
  appBound: false,
  currentView: "dashboard",
  addSubtab: "scan",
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
  dashboard: ["首頁總覽", "一眼看懂家裡快過期的東西、該買清單與小管家問答"],
  add: ["記一筆／匯入", "拍發票、打字記帳、手動填寫或匯入表格都在這裡"],
  inventory: ["家裡有什麼", "查看冰箱與家裡各位置的庫存，快過期會自動提醒"],
  habits: ["該買什麼", "依你平常買東西的習慣，幫你整理好採買清單"],
};

const CATEGORY_ICONS = {
  生鮮蔬果: "🥬",
  乳製品與蛋: "🥛",
  肉類與海鮮: "🥩",
  冷凍食品: "❄️",
  飲品與茶水: "🍵",
  調味與乾貨: "🧂",
  零食與烘焙: "🍪",
  日用與清潔: "🧻",
  個人保養與衛浴: "🧴",
  藥品與保健: "💊",
  其他居家物品: "📦",
};

const FIELD_LABELS = [
  { key: "name", label: "品名 *" },
  { key: "category", label: "分類" },
  { key: "storage_location", label: "存放位置" },
  { key: "quantity", label: "數量" },
  { key: "unit", label: "單位" },
  { key: "purchase_date", label: "購買日期" },
  { key: "expiry_date", label: "有效期限" },
  { key: "explicit_cycle_days", label: "購買週期(天)" },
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

function switchAddSubtab(subtab) {
  state.addSubtab = subtab;
  document.querySelectorAll("#addSubtabBar .subtab-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.subtab === subtab);
  });
  document.querySelectorAll(".add-subpanel").forEach((panel) => {
    panel.hidden = panel.id !== `addSub-${subtab}`;
  });
  if (subtab === "import") {
    loadHistory();
  }
}

function switchView(target) {
  let viewName = target;
  let subtab = null;
  if (target && target.includes(":")) {
    const parts = target.split(":");
    viewName = parts[0];
    subtab = parts[1];
  }

  state.currentView = viewName;
  document.querySelectorAll(".view").forEach((el) => el.classList.remove("active"));
  document.getElementById(`view-${viewName}`).classList.add("active");

  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.view === viewName);
  });
  document.querySelectorAll(".mob-nav-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.view === viewName);
  });

  const [title, sub] = VIEW_HEADERS[viewName] || ["智庫管家", ""];
  document.getElementById("pageTitle").textContent = title;
  document.getElementById("pageSubtitle").textContent = sub;
  document.getElementById("sidebar").classList.remove("open");

  if (viewName === "add" && subtab) {
    switchAddSubtab(subtab);
  } else if (viewName === "add" && state.addSubtab === "import") {
    loadHistory();
  }

  if (viewName === "dashboard") loadDashboard();
  if (viewName === "inventory") loadInventory();
  if (viewName === "habits") loadHabits();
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
  const subLabel = u.email || (u.username && u.username.includes("@") ? u.username : `@${u.username}`);
  document.getElementById("sidebarUserDisplay").textContent = u.display_name || u.username;
  document.getElementById("sidebarUsernameSub").textContent = subLabel;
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
    bindDashboardKpis();
    bindDashboardChat();
    bindSettingsModal();
    bindNotificationDrawer();
    bindAddView();
    bindInventoryView();
    bindHabitsView();
    state.appBound = true;
  }

  await Promise.all([loadSettings(), loadDashboard()]);
}

function saveRememberedAccount(user, rememberMe) {
  try {
    if (rememberMe && user) {
      localStorage.setItem("smart_inv_last_email", user.email || user.username || "");
    } else if (!rememberMe) {
      localStorage.removeItem("smart_inv_last_email");
    }
  } catch (_) {}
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
    const rememberMe = document.getElementById("loginRememberMe")?.checked ?? true;
    try {
      const res = await api("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username: document.getElementById("loginUsername").value.trim(),
          password: document.getElementById("loginPassword").value,
          remember_me: rememberMe,
        }),
      });
      saveRememberedAccount(res.user, rememberMe);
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
    const rememberMe = document.getElementById("regRememberMe")?.checked ?? true;
    try {
      const res = await api("/api/auth/register", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username: document.getElementById("regUsername").value.trim(),
          display_name: document.getElementById("regDisplayName").value.trim() || null,
          password: document.getElementById("regPassword").value,
          remember_me: rememberMe,
        }),
      });
      saveRememberedAccount(res.user, rememberMe);
      await enterAuthenticatedApp(res.user);
      showToast("建立成功，歡迎開始整理你的居家清單！", "success");
    } catch (err) {
      errBox.hidden = false;
      errBox.textContent = err.message;
    }
  });
}

async function handleGoogleCredentialResponse(googleRes) {
  const errBox = document.getElementById("loginErrorBox");
  if (errBox) errBox.hidden = true;
  const rememberMe = document.getElementById("loginRememberMe")?.checked ?? true;
  try {
    const res = await api("/api/auth/google", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        credential: googleRes.credential,
        remember_me: rememberMe,
      }),
    });
    saveRememberedAccount(res.user, rememberMe);
    await enterAuthenticatedApp(res.user);
    showToast(`已透過 Gmail 登入，歡迎 ${res.user.display_name}！`, "success");
  } catch (err) {
    if (errBox) {
      errBox.hidden = false;
      errBox.textContent = err.message;
    }
    showToast(err.message, "error");
  }
}

function setupGoogleSignIn(clientId) {
  if (!clientId) return;
  const block = document.getElementById("googleAuthBlock");
  const wrap = document.getElementById("googleSignInBtnWrap");
  if (!block || !wrap) return;
  block.hidden = false;

  const renderBtn = () => {
    if (!window.google || !window.google.accounts || !window.google.accounts.id) return;
    window.google.accounts.id.initialize({
      client_id: clientId,
      callback: handleGoogleCredentialResponse,
    });
    wrap.innerHTML = "";
    const btnWidth = Math.min(360, Math.max(260, wrap.clientWidth || 340));
    window.google.accounts.id.renderButton(wrap, {
      theme: "outline",
      size: "large",
      text: "signin_with",
      shape: "pill",
      locale: "zh-TW",
      width: btnWidth,
    });
  };

  if (window.google && window.google.accounts && window.google.accounts.id) {
    renderBtn();
    return;
  }

  const script = document.createElement("script");
  script.src = "https://accounts.google.com/gsi/client";
  script.async = true;
  script.defer = true;
  script.onload = renderBtn;
  document.head.appendChild(script);
}

async function handleLogout() {
  try {
    await api("/api/auth/logout", { method: "POST" });
  } catch (_) {}
  showAuthScreen();
  showToast("已登出");
}

async function initApp() {
  bindAuthEvents();
  try {
    const lastEmail = localStorage.getItem("smart_inv_last_email");
    if (lastEmail) {
      document.getElementById("loginUsername").value = lastEmail;
    }
  } catch (_) {}

  try {
    const cfg = await api("/api/auth/config");
    state.authConfig = cfg;
    if (cfg.google_login_enabled && cfg.google_client_id) {
      setupGoogleSignIn(cfg.google_client_id);
    }
  } catch (_) {}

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
  document.getElementById("invLocationFilter").innerHTML = `<option value="all">放哪裡都看</option>${locOptions}`;

  const reportDaySel = document.getElementById("setMonthlyReportDay");
  if (reportDaySel && !reportDaySel.options.length) {
    reportDaySel.innerHTML = Array.from({ length: 28 }, (_, i) => i + 1)
      .map((d) => `<option value="${d}">每月 ${d} 號</option>`)
      .join("");
  }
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
  document.getElementById("quickAddBtn").addEventListener("click", () => switchView("add:scan"));
  document.getElementById("welcomeLoadDemoBtn").addEventListener("click", handleLoadDemo);
  document.getElementById("logoutBtnSidebar").addEventListener("click", handleLogout);
  document.getElementById("logoutBtnTop").addEventListener("click", handleLogout);
  const monthlyBtn = document.getElementById("openMonthlyReportBtn");
  if (monthlyBtn) monthlyBtn.addEventListener("click", openMonthlyReportModal);
}

/* ---------------- Settings & Gmail Reminders ---------------- */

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
  document.getElementById("sidebarAiLabel").textContent = eng.label || "AI 小幫手已就緒";
  document.getElementById("sidebarAiSub").textContent = eng.detail || "可以直接拍發票或打字記帳";
  document.getElementById("scanProviderBadge").textContent = eng.vision_supported
    ? "📷 可拍發票＋打字"
    : "✏️ 支援打字分類";

  const modalDot = document.getElementById("modalAiDot");
  if (modalDot) modalDot.classList.toggle("ready", Boolean(eng.ready));
  const modalLabel = document.getElementById("modalAiLabel");
  if (modalLabel) modalLabel.textContent = eng.label || "AI 小幫手已就緒";
  const modalDetail = document.getElementById("modalAiDetail");
  if (modalDetail) modalDetail.textContent = eng.detail || "打開就能直接用";

  const emailBadge = document.getElementById("emailServiceBadge");
  if (emailBadge && s.email_service) {
    emailBadge.textContent = s.email_service.label || "寄信設定";
    emailBadge.className = `pill ${s.email_service.configured ? "pill-emerald" : "pill-amber"}`;
  }
}

function openSettingsModal() {
  const s = state.settings;
  if (s) {
    document.getElementById("setUrgentDays").value = s.expiry_urgent_days;
    document.getElementById("setWarnDays").value = s.expiry_warn_days;
    const defaultMail =
      s.reminder_email ||
      (state.user && (state.user.email || (state.user.username.includes("@") ? state.user.username : ""))) ||
      "";
    document.getElementById("setEmailEnabled").checked = Boolean(s.email_reminders_enabled);
    document.getElementById("setReminderEmail").value = defaultMail;
    document.getElementById("setReminderTime").value = s.reminder_time || "09:00";
    document.getElementById("setMonthlyReportEnabled").checked = Boolean(s.monthly_report_enabled);
    document.getElementById("setMonthlyReportDay").value = String(s.monthly_report_day || 1);
    renderAiStatusIndicators();
  }
  document.getElementById("settingsModal").hidden = false;
}

async function saveReminderSettings(closeAfter = true) {
  const payload = {
    expiry_urgent_days: parseInt(document.getElementById("setUrgentDays").value || "3", 10),
    expiry_warn_days: parseInt(document.getElementById("setWarnDays").value || "7", 10),
    email_reminders_enabled: Boolean(document.getElementById("setEmailEnabled").checked),
    reminder_email: document.getElementById("setReminderEmail").value.trim(),
    reminder_time: document.getElementById("setReminderTime").value || "09:00",
    monthly_report_enabled: Boolean(document.getElementById("setMonthlyReportEnabled").checked),
    monthly_report_day: parseInt(document.getElementById("setMonthlyReportDay").value || "1", 10),
  };
  const updated = await api("/api/settings", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  state.settings = updated;
  renderAiStatusIndicators();
  if (closeAfter) {
    document.getElementById("settingsModal").hidden = true;
    showToast("提醒與通知設定已儲存", "success");
    loadDashboard();
  }
}

async function triggerEmailTest(kind = "daily") {
  try {
    if (!document.getElementById("settingsModal").hidden) {
      await saveReminderSettings(false);
    }
    const res = await api("/api/reminders/send-test", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ kind }),
    });
    if (res.sent) {
      showToast(`已寄出到 ${res.to}！沒收到記得看一下垃圾信箱`, "success");
    }
    document.getElementById("settingsModal").hidden = true;
    openActionModal(
      res.sent ? "✉️ 測試信已寄出" : "✉️ 提醒信件預覽",
      `
      <div class="inline-alert ${res.sent ? "inline-alert-success" : ""}" style="margin-top:0;">
        ${
          res.sent
            ? `已成功透過雲端通道寄到 <strong>${escapeHtml(res.to)}</strong>！`
            : `${escapeHtml(res.reason || "網站尚未連接寄信通道，下方是到時候會寄給你的信件畫面：")}<br/><small>預定收件信箱：${escapeHtml(res.to)}</small>`
        }
      </div>
      <div style="font-size:0.86rem;"><strong>信件主旨：</strong>${escapeHtml(res.subject)}</div>
      <div class="email-preview-frame">${res.preview_html || `<pre>${escapeHtml(res.text_body || "")}</pre>`}</div>
      `,
      `<button type="button" class="btn btn-primary" onclick="closeActionModal()">知道了</button>`
    );
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function openMonthlyReportModal() {
  openActionModal("📊 本月消費傾向分析", `<div class="empty-state">正在整理你最近的採買習慣...</div>`, "");
  try {
    const r = await api("/api/reports/monthly");
    const s = r.stats || {};
    const summaryText = r.ai_note || r.headline || "";

    const catsHtml = (r.top_categories || []).length
      ? r.top_categories
          .map(
            (c) => `
          <div class="bar-row">
            <span>${CATEGORY_ICONS[c.category] || "📦"} ${escapeHtml(c.category)}</span>
            <div class="bar-track"><div class="bar-fill" style="width:${c.percent}%"></div></div>
            <strong>${c.percent}%</strong>
          </div>`
          )
          .join("")
      : `<div class="panel-sub">累積幾筆購買紀錄後，就會看到最常買的類別比例囉。</div>`;

    const repeatHtml = (r.top_repeat_items || []).length
      ? r.top_repeat_items
          .map(
            (it) =>
              `<span class="pill pill-teal">${escapeHtml(it.item_name)} · 買 ${it.buy_count} 次${it.cycle_days ? ` (約${it.cycle_days}天補一次)` : ""}</span>`
          )
          .join(" ")
      : `<span class="panel-sub">目前還沒有常回購的紀錄</span>`;

    const tipsHtml = (r.tips || []).map((t) => `<li>${escapeHtml(t)}</li>`).join("");

    const bodyHtml = `
      <div class="kpi-detail-list">
        <div class="report-hero">
          <div class="report-persona">${escapeHtml(r.persona_badge)} ${escapeHtml(r.persona_title)}</div>
          <div style="font-size:0.82rem; color:#0f766e; margin-bottom:6px;">${escapeHtml(r.month_label)} · 統計範圍：${escapeHtml(r.period_label)}</div>
          <div style="font-size:0.92rem; color:#1e293b; line-height:1.6;">${escapeHtml(summaryText)}</div>
        </div>

        <div class="habit-metrics">
          <div class="metric-box">
            <div class="metric-label">購買次數</div>
            <div class="metric-val">${s.total_purchases ?? 0} 筆</div>
          </div>
          <div class="metric-box">
            <div class="metric-label">不同品項</div>
            <div class="metric-val">${s.unique_items_count ?? 0} 種</div>
          </div>
          <div class="metric-box">
            <div class="metric-label">採買間隔</div>
            <div class="metric-val">${s.avg_gap_days ? `約 ${s.avg_gap_days} 天` : "計算中"}</div>
          </div>
        </div>

        <div>
          <div class="kpi-detail-section-title" style="margin-bottom:8px;">📦 最常買哪一類東西</div>
          <div class="chart-container">${catsHtml}</div>
        </div>

        <div>
          <div class="kpi-detail-section-title" style="margin-bottom:8px;">🔁 最常回購的好物</div>
          <div style="display:flex; flex-wrap:wrap; gap:6px;">${repeatHtml}</div>
        </div>

        <div class="alert-row" style="flex-direction:column; align-items:flex-start;">
          <div class="alert-row-title">🕒 採買節奏</div>
          <div class="alert-row-sub" style="font-size:0.86rem;">${escapeHtml(r.shopping_rhythm)}</div>
        </div>

        <div class="alert-row" style="flex-direction:column; align-items:flex-start;">
          <div class="alert-row-title">🗑️ 過期與防浪費體檢</div>
          <div class="alert-row-sub" style="font-size:0.86rem;">${escapeHtml(r.waste_check)}</div>
        </div>

        <div>
          <div class="kpi-detail-section-title" style="margin-bottom:6px;">💡 下個月省錢小建議</div>
          <ul class="report-tip-list">${tipsHtml}</ul>
        </div>
      </div>`;

    const footerHtml = `
      <button type="button" class="btn btn-outline" onclick="triggerEmailTest('monthly')">📩 預覽／寄月報到 Gmail</button>
      <button type="button" class="btn btn-primary" onclick="closeActionModal()">關閉</button>`;

    openActionModal(`📊 ${r.month_label} 消費傾向月報`, bodyHtml, footerHtml);
  } catch (err) {
    openActionModal("📊 本月消費傾向分析", `<div class="inline-alert inline-alert-error">${escapeHtml(err.message)}</div>`, "");
  }
}

function bindSettingsModal() {
  document.getElementById("openSettingsFromSidebar").addEventListener("click", openSettingsModal);
  document.getElementById("openSettingsTopBtn").addEventListener("click", openSettingsModal);
  document.getElementById("closeSettingsBtn").addEventListener("click", () => {
    document.getElementById("settingsModal").hidden = true;
  });

  document.getElementById("saveSettingsBtn").addEventListener("click", async () => {
    try {
      await saveReminderSettings(true);
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("sendTestDailyEmailBtn").addEventListener("click", () => triggerEmailTest("daily"));
  document.getElementById("openMonthlyReportFromSettingsBtn").addEventListener("click", () => {
    document.getElementById("settingsModal").hidden = true;
    openMonthlyReportModal();
  });

  document.getElementById("enableNotifPermBtn").addEventListener("click", async () => {
    if (!("Notification" in window)) {
      showToast("這個瀏覽器不支援桌面通知", "error");
      return;
    }
    const perm = await Notification.requestPermission();
    showToast(perm === "granted" ? "已開啟過期提醒通知" : "未開啟通知", perm === "granted" ? "success" : "info");
  });
}

/* ---------------- Dashboard & Chat ---------------- */

function navigateToInventoryFiltered(expiryFilter = "all") {
  state.inventoryFilters.status = "active";
  state.inventoryFilters.expiry_filter = expiryFilter;
  const statusEl = document.getElementById("invStatusFilter");
  if (statusEl) statusEl.value = "active";
  document.querySelectorAll("#invExpiryChips .chip").forEach((c) => {
    c.classList.toggle("active", c.dataset.exp === expiryFilter);
  });
  switchView("inventory");
}

function navigateToHabitsFiltered(recFilter = "all") {
  state.habitFilter = recFilter;
  document.querySelectorAll("#habitFilterTabs .habit-tab").forEach((t) => {
    t.classList.toggle("active", t.dataset.rec === recFilter);
  });
  switchView("habits");
}

function bindDashboardKpis() {
  document.querySelectorAll(".kpi-clickable").forEach((card) => {
    card.addEventListener("click", () => openKpiDetailModal(card.dataset.kpi));
  });
}

async function openKpiDetailModal(kpiType) {
  const titleMap = {
    active: "📦 家裡還有哪些東西",
    expiring: "⏰ 快過期／已過期細項",
    buy: "🛒 該買了／快用完細項",
    confirm: "❓ 待幫忙確認的品項",
  };
  openActionModal(titleMap[kpiType] || "細項清單", `<div class="empty-state">讀取細項中...</div>`, "");

  try {
    if (kpiType === "active" || kpiType === "expiring") {
      const qs = kpiType === "expiring" ? "status=active&expiry_filter=expiring" : "status=active";
      const data = await api(`/api/items?${qs}`);
      const items = data.items || [];
      const bodyHtml = items.length
        ? `<div class="kpi-detail-list">${items
            .map(
              (it) => `
            <div class="alert-row">
              <div>
                <div class="alert-row-title">${CATEGORY_ICONS[it.category] || "📦"} ${escapeHtml(it.name)} <span class="pill">${escapeHtml(it.storage_location)}</span></div>
                <div class="alert-row-sub">剩 ${it.quantity} ${escapeHtml(it.unit)} · ${escapeHtml(it.category)} · 到期 ${escapeHtml(it.expiry_date || "未設定")}</div>
              </div>
              <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap; justify-content:flex-end;">
                <span class="pill ${expiryPillClass(it.expiry_status)}">${escapeHtml(it.expiry_label)}</span>
                <button class="btn btn-soft btn-sm" onclick="consumeFromKpiModal(${it.id}, '${kpiType}')">✓ 用完了</button>
              </div>
            </div>`
            )
            .join("")}</div>`
        : `<div class="empty-state">${kpiType === "expiring" ? "太棒了！目前沒有快過期或已過期的物品。" : "家裡目前還沒有東西，去「記一筆／匯入」新增吧！"}</div>`;

      const footerHtml =
        kpiType === "expiring"
          ? `<button class="btn btn-primary" onclick="closeActionModal(); navigateToInventoryFiltered('expiring');">在「家裡有什麼」篩選查看 →</button>`
          : `<button class="btn btn-outline" onclick="closeActionModal(); switchView('add:import');">看購買紀錄</button>
             <button class="btn btn-primary" onclick="closeActionModal(); navigateToInventoryFiltered('all');">前往「家裡有什麼」→</button>`;

      openActionModal(`${titleMap[kpiType]}（共 ${items.length} 項）`, bodyHtml, footerHtml);
      return;
    }

    if (kpiType === "buy") {
      const data = await api("/api/habits?recommendation=all");
      const all = data.habits || [];
      const buyNow = all.filter((h) => h.recommendation === "recommend_buy");
      const buySmall = all.filter((h) => h.recommendation === "recommend_small_buy");
      const total = buyNow.length + buySmall.length;

      const renderHabitDetailRow = (h) => `
        <div class="alert-row">
          <div>
            <div class="alert-row-title">${CATEGORY_ICONS[h.category] || "📦"} ${escapeHtml(h.item_name)}</div>
            <div class="alert-row-sub">家裡剩 ${h.current_stock} ${escapeHtml(h.unit)} · ${h.blended_cycle_days ? `約 ${h.blended_cycle_days} 天買一次` : "週期估算中"} · ${escapeHtml(h.reason)}</div>
          </div>
          <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap; justify-content:flex-end;">
            <span class="pill ${habitPillClass(h.recommendation)}">${escapeHtml(h.recommendation_label)}</span>
            <button class="btn btn-outline btn-sm" onclick="openHabitRestockModal('${escapeHtml(h.item_name)}', '${escapeHtml(h.category)}', '${escapeHtml(h.unit)}', ${h.avg_purchase_qty})">+ 已買了</button>
          </div>
        </div>`;

      let bodyHtml = "";
      if (!total) {
        bodyHtml = `<div class="empty-state">目前沒有急著要買的品項！</div>`;
      } else {
        const parts = [];
        if (buyNow.length) {
          parts.push(`<div class="kpi-detail-section-title">🛒 建議購買（${buyNow.length}）</div>`);
          parts.push(buyNow.map(renderHabitDetailRow).join(""));
        }
        if (buySmall.length) {
          parts.push(`<div class="kpi-detail-section-title">🧺 建議少量購買（${buySmall.length}）</div>`);
          parts.push(buySmall.map(renderHabitDetailRow).join(""));
        }
        bodyHtml = `<div class="kpi-detail-list">${parts.join("")}</div>`;
      }

      const footerHtml = `<button class="btn btn-primary" onclick="closeActionModal(); navigateToHabitsFiltered('${buyNow.length ? "recommend_buy" : "recommend_small_buy"}');">前往「該買什麼」→</button>`;
      openActionModal(`${titleMap.buy}（共 ${total} 項）`, bodyHtml, footerHtml);
      return;
    }

    if (kpiType === "confirm") {
      const data = await api("/api/habits?recommendation=needs_confirmation");
      const items = data.habits || [];
      const bodyHtml = items.length
        ? `<div class="kpi-detail-list">${items
            .map(
              (h) => `
            <div class="alert-row">
              <div>
                <div class="alert-row-title">${CATEGORY_ICONS[h.category] || "📦"} ${escapeHtml(h.item_name)}</div>
                <div class="alert-row-sub">系統顯示剩 ${h.current_stock} ${escapeHtml(h.unit)} · ${escapeHtml(h.reason)}</div>
              </div>
              <button class="btn btn-soft btn-sm" onclick="openHabitConfirmModal('${escapeHtml(h.normalized_name)}', '${escapeHtml(h.item_name)}', ${h.current_stock}, '${escapeHtml(h.unit)}', ${h.blended_cycle_days || 14})">幫忙確認剩多少</button>
            </div>`
            )
            .join("")}</div>`
        : `<div class="empty-state">太棒了！目前沒有需要確認的品項。</div>`;

      const footerHtml = `<button class="btn btn-primary" onclick="closeActionModal(); navigateToHabitsFiltered('needs_confirmation');">前往「請使用者確認」清單 →</button>`;
      openActionModal(`${titleMap.confirm}（共 ${items.length} 項）`, bodyHtml, footerHtml);
    }
  } catch (err) {
    openActionModal(titleMap[kpiType] || "細項清單", `<div class="inline-alert inline-alert-error">${escapeHtml(err.message)}</div>`, "");
  }
}

window.consumeFromKpiModal = async (id, kpiType) => {
  await api(`/api/items/${id}/consume`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({}),
  });
  showToast("已記下用完了！", "success");
  await Promise.all([loadDashboard(), openKpiDetailModal(kpiType)]);
};

async function loadDashboard() {
  const data = await api("/api/dashboard");
  state.dashboard = data;
  const k = data.kpis;

  document.getElementById("emptyWelcomeBanner").hidden = !(k.active_items_count === 0 && k.history_count === 0);

  document.getElementById("kpiActiveCount").textContent = k.active_items_count;
  document.getElementById("kpiHistorySub").textContent = `已記過 ${k.history_count} 筆購買紀錄`;

  document.getElementById("kpiExpiringCount").textContent = k.expiring_alerts_count;
  document.getElementById("kpiExpiryBreakdown").textContent =
    `過期 ${k.expired_count} · 緊急 ${k.urgent_expiring_count} · 快到了 ${k.warning_expiring_count}`;

  const buyTotal = k.recommend_buy_count + k.recommend_small_buy_count;
  document.getElementById("kpiBuyCount").textContent = buyTotal;
  document.getElementById("kpiBuyBreakdown").textContent =
    `建議購買 ${k.recommend_buy_count} · 建議少量購買 ${k.recommend_small_buy_count}`;

  document.getElementById("kpiConfirmCount").textContent = k.needs_confirmation_count;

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
    expBox.innerHTML = `<div class="empty-state">太好了！目前沒有快過期的東西。</div>`;
  } else {
    expBox.innerHTML = data.expiry_alerts
      .map(
        (a) => `
      <div class="alert-row">
        <div>
          <div class="alert-row-title">${CATEGORY_ICONS[a.category] || "📦"} ${escapeHtml(a.name)} <span class="pill">${escapeHtml(a.storage_location)}</span></div>
          <div class="alert-row-sub">還剩 ${a.quantity} ${escapeHtml(a.unit)} · 效期 ${escapeHtml(a.expiry_date || "未設定")}</div>
        </div>
        <div style="display:flex; align-items:center; gap:6px;">
          <span class="pill ${expiryPillClass(a.expiry_status)}">${escapeHtml(a.expiry_label)}</span>
          <button class="btn btn-soft btn-sm" onclick="quickConsumeItem(${a.item_id})">用完了</button>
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
    habBox.innerHTML = `<div class="empty-state">目前沒有急著要買或需要確認的品項。</div>`;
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

  // Category Distribution Bars
  const chartBox = document.getElementById("categoryChartContainer");
  if (!data.category_distribution.length) {
    chartBox.innerHTML = `<div class="empty-state">還沒有紀錄家裡有什麼東西</div>`;
  } else {
    const maxCount = Math.max(...data.category_distribution.map((c) => c.count), 1);
    chartBox.innerHTML = data.category_distribution
      .map((c) => {
        const pct = Math.round((c.count / maxCount) * 100);
        return `
        <div class="bar-row">
          <span>${CATEGORY_ICONS[c.category] || "📦"} ${escapeHtml(c.category)}</span>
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
  log.innerHTML = `<div class="chat-bubble chat-ai">嗨！我是你的居家小管家。你可以直接問我「這週應該買什麼？」、「快過期的可以煮什麼？」或查家裡還剩幾瓶牛奶喔！</div>`;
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
  const pendingBubble = appendChatBubble("assistant", "正在翻找你的庫存與購買紀錄...");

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
    btn.textContent = "整理中...";
    const pendingBubble = appendChatBubble("assistant", "正在幫你整理今日採買與防浪費懶人摘要...");
    try {
      const res = await api("/api/ai/advice", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({}),
      });
      pendingBubble.textContent = res.advice;
      state.chatHistory.push({ role: "assistant", content: res.advice });
    } catch (err) {
      pendingBubble.textContent = `暫時無法產生摘要：${err.message}`;
      showToast(err.message, "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "✨ 今日懶人摘要";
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
  body.innerHTML = `<div class="empty-state">讀取提醒中...</div>`;

  const data = await api("/api/reminders");
  const blocks = [];

  if (data.expiry_alerts.length) {
    blocks.push(`<div class="step-title">⏰ 快過期提醒（${data.expiry_alerts.length}）</div>`);
    data.expiry_alerts.forEach((a) => {
      blocks.push(`
        <div class="alert-row">
          <div>
            <div class="alert-row-title">${escapeHtml(a.name)}</div>
            <div class="alert-row-sub">${escapeHtml(a.expiry_label)} · 放在${escapeHtml(a.storage_location)}</div>
          </div>
          <button class="btn btn-outline btn-sm" onclick="snoozeAlert('${escapeHtml(a.alert_key)}')">明天再提醒</button>
        </div>
      `);
    });
  }

  if (data.habit_alerts.length) {
    blocks.push(`<div class="step-title" style="margin-top:8px;">🛒 採買提醒（${data.habit_alerts.length}）</div>`);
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

  body.innerHTML = blocks.length ? blocks.join("") : `<div class="empty-state">目前沒有待處理的提醒！</div>`;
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
  showToast("明天再提醒你");
  openNotificationDrawer();
  loadDashboard();
};

/* ---------------- Merged Add / Scan / Import View ---------------- */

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

function bindAddView() {
  // Sub-tabs
  document.querySelectorAll("#addSubtabBar .subtab-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchAddSubtab(btn.dataset.subtab));
  });

  // Scan / Camera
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
      "剛去全聯買了光泉全脂鮮乳 2 瓶、洗選雞蛋 1 盒、板豆腐 2 盒、奇異果 6 顆、洗碗精補充包 1 袋";
  });

  document.getElementById("runAiRecognizeBtn").addEventListener("click", runAiRecognize);
  document.getElementById("saveAllRecognizedBtn").addEventListener("click", saveAllRecognized);
  document.getElementById("manualItemForm").addEventListener("submit", handleManualAdd);

  // Import & History
  const importDrop = document.getElementById("importDropzone");
  const importFileInput = document.getElementById("importFileInput");

  importDrop.addEventListener("click", () => importFileInput.click());
  importDrop.addEventListener("dragover", (e) => {
    e.preventDefault();
    importDrop.classList.add("dragover");
  });
  importDrop.addEventListener("dragleave", () => importDrop.classList.remove("dragover"));
  importDrop.addEventListener("drop", (e) => {
    e.preventDefault();
    importDrop.classList.remove("dragover");
    if (e.dataTransfer.files[0]) uploadPreviewFile(e.dataTransfer.files[0]);
  });

  importFileInput.addEventListener("change", () => {
    if (importFileInput.files[0]) uploadPreviewFile(importFileInput.files[0]);
  });

  document.getElementById("commitImportBtn").addEventListener("click", commitImport);
  document.getElementById("cancelImportBtn").addEventListener("click", () => {
    state.importPreview = null;
    document.getElementById("importStep2").hidden = true;
    document.getElementById("importFileNameHint").textContent = "還沒選擇檔案";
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

async function setScanImage(rawFile) {
  const nameLower = (rawFile.name || "").toLowerCase();
  if (nameLower.endsWith(".csv") || nameLower.endsWith(".xlsx") || nameLower.endsWith(".json")) {
    showToast("這份看起來是表格檔案，已幫你切到「匯入檔案與紀錄」分頁！", "info");
    switchAddSubtab("import");
    uploadPreviewFile(rawFile);
    return;
  }

  const origKb = Math.round(rawFile.size / 1024);
  const compressed = await compressImageFile(rawFile);
  const newKb = Math.round(compressed.size / 1024);
  state.scanImageFile = compressed;

  const hintEl = document.getElementById("scanCompressionHint");
  if (hintEl) {
    hintEl.textContent =
      compressed !== rawFile
        ? `已自動調整成好辨識的大小 (${origKb} KB → ${newKb} KB)`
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
    errBox.textContent = "請先拍張發票或商品照，或是打字寫一下買了什麼。";
    return;
  }

  const btn = document.getElementById("runAiRecognizeBtn");
  const btnText = document.getElementById("recognizeBtnText");
  btn.disabled = true;
  btnText.textContent = state.scanMode === "receipt" ? "正在看發票明細..." : "AI 辨識整理中...";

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
    btnText.textContent = "✨ 開始自動辨識分類";
  }
}

function renderRecognizedItems(summary) {
  const panel = document.getElementById("recognizedResultsPanel");
  const grid = document.getElementById("recognizedCardsGrid");
  document.getElementById("recognizedSummaryText").textContent = summary || "";

  if (!state.recognizedItems.length) {
    panel.hidden = false;
    grid.innerHTML = `<div class="empty-state">這次沒有看清楚品項，可以換張比較近的照片，或用打字補充喔。</div>`;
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
        <span class="pill pill-teal">${CATEGORY_ICONS[item.category] || "📦"} ${escapeHtml(item.category)}</span>
        <button type="button" class="btn btn-text btn-sm" onclick="removeRecognizedItem(${idx})">移除這項</button>
      </div>
      <div class="form-group">
        <label>品名</label>
        <input class="rec-name" value="${escapeHtml(item.name)}" />
      </div>
      <div class="form-row-2">
        <div class="form-group">
          <label>分類</label>
          <select class="rec-cat">${catOptions(item.category)}</select>
        </div>
        <div class="form-group">
          <label>放哪裡</label>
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
        <label>預估什麼時候過期（${item.expiry_source === "packaging" ? "包裝上的日期" : "幫你預估"}）</label>
        <input class="rec-exp" type="date" value="${escapeHtml(item.suggested_expiry_date || "")}" />
      </div>
      <div class="form-group">
        <label>保存小提醒</label>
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
  showToast(`太好了！已把 ${saved} 項東西放進家裡清單`, "success");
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
    showToast(`已記下「${payload.name}」`, "success");
    e.target.reset();
    document.getElementById("mPurchaseDate").value = todayIso();
    document.getElementById("mQty").value = "1";
    document.getElementById("mUnit").value = "個";
    loadDashboard();
  } catch (err) {
    showToast(err.message, "error");
  }
}

/* ---------------- Inventory View (Card Grid) ---------------- */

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
  renderInventoryGrid();
}

function renderInventoryGrid() {
  const grid = document.getElementById("inventoryCardGrid");
  if (!state.inventory.length) {
    grid.innerHTML = `<div class="panel empty-state" style="grid-column: 1 / -1;">目前這個分類下沒有東西，去「記一筆／匯入」新增看看吧！</div>`;
    return;
  }

  grid.innerHTML = state.inventory
    .map(
      (item) => `
    <div class="inv-card">
      <div class="inv-card-top">
        <div>
          <div class="inv-card-title">${CATEGORY_ICONS[item.category] || "📦"} ${escapeHtml(item.name)}</div>
          <div class="inv-card-sub">${escapeHtml(item.category)} · 放在「${escapeHtml(item.storage_location)}」</div>
        </div>
        <span class="pill ${expiryPillClass(item.expiry_status)}">${escapeHtml(item.expiry_label)}</span>
      </div>

      <div class="inv-card-meta">
        <span style="font-size:0.84rem; color:var(--text-muted);">目前剩下</span>
        <div class="qty-control">
          <button class="qty-btn" onclick="adjustItemQty(${item.id}, -1)">-</button>
          <span><strong>${item.quantity}</strong> ${escapeHtml(item.unit)}</span>
          <button class="qty-btn" onclick="adjustItemQty(${item.id}, 1)">+</button>
        </div>
      </div>

      <div class="inv-card-dates">
        <span>購買日：${escapeHtml(item.purchase_date || "-")}</span>
        <span>到期日：${escapeHtml(item.expiry_date || "未設定")}</span>
      </div>

      ${item.ai_notes ? `<div class="inv-card-note">💡 ${escapeHtml(item.ai_notes)}</div>` : ""}

      <div class="row-actions">
        ${
          item.status === "active"
            ? `<button class="btn btn-soft btn-sm" onclick="quickConsumeItem(${item.id})">✓ 用完了</button>`
            : ""
        }
        <button class="btn btn-outline btn-sm" onclick="openRestockModal(${item.id})">+ 又買了</button>
        <button class="btn btn-outline btn-sm" onclick="openEditItemModal(${item.id})">編輯</button>
        <button class="btn btn-danger-outline btn-sm" onclick="deleteItem(${item.id})">刪除</button>
      </div>
    </div>`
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
  showToast("已記下用完了，之後算補貨時間會更準喔！", "success");
  if (state.currentView === "inventory") loadInventory();
  loadDashboard();
};

window.deleteItem = async (id) => {
  await api(`/api/items/${id}`, { method: "DELETE" });
  showToast("已刪除");
  loadInventory();
  loadDashboard();
};

window.openRestockModal = (id) => {
  const item = state.inventory.find((x) => x.id === id);
  if (!item) return;
  openActionModal(
    `又買了：${item.name}`,
    `
    <div class="form-grid">
      <div class="form-row-2">
        <div class="form-group"><label>這次買幾個 (${escapeHtml(item.unit)})</label><input id="actRestockQty" type="number" step="0.5" min="0.5" value="1" /></div>
        <div class="form-group"><label>哪天買的</label><input id="actRestockDate" type="date" value="${todayIso()}" /></div>
      </div>
      <div class="form-group"><label>新的過期日（可不填）</label><input id="actRestockExp" type="date" value="${escapeHtml(item.expiry_date || "")}" /></div>
      <div class="form-group"><label>備註</label><input id="actRestockNotes" value="補貨" /></div>
    </div>`,
    `<button class="btn btn-primary" id="confirmRestockBtn">儲存到清單</button>`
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
    showToast("已更新庫存與購買紀錄", "success");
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
    `編輯：${item.name}`,
    `
    <div class="form-grid">
      <div class="form-group"><label>品名</label><input id="editName" value="${escapeHtml(item.name)}" /></div>
      <div class="form-row-2">
        <div class="form-group"><label>分類</label><select id="editCat">${catOptions}</select></div>
        <div class="form-group"><label>放哪裡</label><select id="editLoc">${locOptions}</select></div>
      </div>
      <div class="form-row-2">
        <div class="form-group"><label>數量</label><input id="editQty" type="number" step="0.5" min="0" value="${item.quantity}" /></div>
        <div class="form-group"><label>單位</label><input id="editUnit" value="${escapeHtml(item.unit)}" /></div>
      </div>
      <div class="form-row-2">
        <div class="form-group"><label>購買日期</label><input id="editPDate" type="date" value="${escapeHtml(item.purchase_date || "")}" /></div>
        <div class="form-group"><label>過期日</label><input id="editExp" type="date" value="${escapeHtml(item.expiry_date || "")}" /></div>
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
    showToast("已儲存變更", "success");
    loadInventory();
    loadDashboard();
  });
};

/* ---------------- Habits Center (該買什麼) ---------------- */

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
    grid.innerHTML = `<div class="panel empty-state" style="grid-column: 1 / -1;">目前沒有東西需要分析，先到「記一筆／匯入」記幾筆購買紀錄吧！</div>`;
    return;
  }

  grid.innerHTML = state.habits
    .map((h) => {
      const pct = h.cycle_progress !== null ? Math.min(100, Math.round(h.cycle_progress * 100)) : 0;
      const blendedText = h.blended_cycle_days ? `約 ${h.blended_cycle_days} 天` : "還不確定";
      const nextText = h.estimated_next_purchase_date || "待確認";

      return `
      <div class="habit-card">
        <div class="habit-card-top">
          <div>
            <div class="habit-title">${CATEGORY_ICONS[h.category] || "📦"} ${escapeHtml(h.item_name)}</div>
            <div class="alert-row-sub">${escapeHtml(h.category)} · 參考了 ${h.total_records} 筆紀錄（舊紀錄 ${h.initial_record_count} / 平常 ${h.usage_record_count}）</div>
          </div>
          <span class="pill ${habitPillClass(h.recommendation)}">${escapeHtml(h.recommendation_label)}</span>
        </div>

        <div class="habit-reason">${escapeHtml(h.reason)}</div>

        <div class="habit-metrics">
          <div class="metric-box">
            <div class="metric-label">家裡現在還剩</div>
            <div class="metric-val">${h.current_stock} ${escapeHtml(h.unit)}</div>
          </div>
          <div class="metric-box">
            <div class="metric-label">平常多久買一次</div>
            <div class="metric-val">${blendedText}</div>
          </div>
          <div class="metric-box">
            <div class="metric-label">預計下次要買</div>
            <div class="metric-val">${escapeHtml(nextText)}</div>
          </div>
        </div>

        ${
          h.blended_cycle_days
            ? `
        <div class="progress-wrap">
          <div style="display:flex; justify-content:space-between;">
            <span>距離上次買已經過了 ${h.days_since_last_purchase ?? 0} 天</span>
            <span>使用進度 ${pct}%</span>
          </div>
          <div class="progress-track"><div class="progress-fill" style="width:${pct}%"></div></div>
        </div>`
            : ""
        }

        <div class="row-actions">
          <button class="btn btn-soft btn-sm" onclick="openHabitConfirmModal('${escapeHtml(h.normalized_name)}', '${escapeHtml(h.item_name)}', ${h.current_stock}, '${escapeHtml(h.unit)}', ${h.blended_cycle_days || 14})">幫忙確認剩多少</button>
          <button class="btn btn-outline btn-sm" onclick="openHabitRestockModal('${escapeHtml(h.item_name)}', '${escapeHtml(h.category)}', '${escapeHtml(h.unit)}', ${h.avg_purchase_qty})">+ 記一次新購買</button>
          <button class="btn btn-outline btn-sm" onclick="openTimelineModal('${escapeHtml(h.normalized_name)}', '${escapeHtml(h.item_name)}')">以前買過幾次</button>
        </div>
      </div>`;
    })
    .join("");
}

window.openHabitConfirmModal = (norm, name, stock, unit, defaultCycle) => {
  openActionModal(
    `幫忙確認：${name}`,
    `
    <div class="form-grid">
      <p style="margin:0; color:#475569; font-size:0.88rem;">告訴小管家家裡目前的真實情況，之後算什麼時候該買會更準喔！</p>
      <div class="form-group">
        <label>現在的狀況是</label>
        <select id="confirmActionSelect">
          <option value="mark_consumed">家裡已經全部用完了</option>
          <option value="confirm_stock">家裡還有剩（幫我改一下數量）</option>
          <option value="set_cycle">我直接告訴你大概幾天買一次</option>
        </select>
      </div>
      <div class="form-row-2">
        <div class="form-group">
          <label>家裡還剩多少 (${escapeHtml(unit)})</label>
          <input id="confirmActualStock" type="number" step="0.5" min="0" value="${stock}" />
        </div>
        <div class="form-group">
          <label>大概幾天買一次</label>
          <input id="confirmCycleDays" type="number" min="1" value="${Math.round(defaultCycle)}" />
        </div>
      </div>
    </div>`,
    `<button class="btn btn-primary" id="submitHabitConfirmBtn">確定更新</button>`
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
    showToast("已更新！建議已經重新算好了", "success");
    loadHabits();
    loadDashboard();
  });
};

window.openHabitRestockModal = (name, category, unit, avgQty) => {
  openActionModal(
    `記一次新購買：${name}`,
    `
    <div class="form-grid">
      <div class="form-row-2">
        <div class="form-group"><label>買了多少 (${escapeHtml(unit)})</label><input id="hBuyQty" type="number" step="0.5" min="0.5" value="${avgQty || 1}" /></div>
        <div class="form-group"><label>哪天買的</label><input id="hBuyDate" type="date" value="${todayIso()}" /></div>
      </div>
      <div class="form-group"><label>什麼時候過期（可不填）</label><input id="hBuyExp" type="date" /></div>
    </div>`,
    `<button class="btn btn-primary" id="submitHabitBuyBtn">存進家裡清單</button>`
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
        ai_notes: "從採買清單補貨",
      }),
    });
    closeActionModal();
    showToast(`已記下新買的「${name}」`, "success");
    loadHabits();
    loadDashboard();
  });
};

window.openTimelineModal = async (norm, name) => {
  openActionModal(`過去買過紀錄：${name}`, `<div class="empty-state">讀取中...</div>`, "");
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
            ${r.consumed_date ? `用完日期：${escapeHtml(r.consumed_date)}` : "還沒記用完日期"}
            ${r.explicit_cycle_days ? ` · 設定 ${r.explicit_cycle_days} 天買一次` : ""}
            ${r.notes ? ` · ${escapeHtml(r.notes)}` : ""}
          </div>
        </div>
        <span class="pill ${r.source === "initial" ? "pill-indigo" : "pill-teal"}">
          ${r.source === "initial" ? "舊紀錄" : "平常紀錄"}
        </span>
      </div>`
        )
        .join("")
    : `<div class="empty-state">還沒有紀錄</div>`;
};

/* ---------------- File Import & History Helpers ---------------- */

async function uploadPreviewFile(file) {
  document.getElementById("importResultBox").hidden = true;
  document.getElementById("importFileNameHint").textContent = `正在讀取：${file.name}...`;
  const formData = new FormData();
  formData.append("file", file);

  try {
    const preview = await api("/api/import/preview", { method: "POST", body: formData });
    state.importPreview = preview;
    document.getElementById("importFileNameHint").textContent = `${preview.filename}（共 ${preview.total_rows} 筆）`;
    renderImportStep2(preview);
  } catch (err) {
    document.getElementById("importFileNameHint").textContent = "讀取失敗";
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
    box.textContent = `匯入成功！一共放進了 ${res.imported_history_count} 筆購買紀錄，也同步把 ${res.synced_inventory_count} 項東西放進家裡庫存了` +
      (res.skipped_count ? `（略過 ${res.skipped_count} 筆空白資料）` : "");
    document.getElementById("importStep2").hidden = true;
    state.importPreview = null;
    document.getElementById("importFileInput").value = "";
    loadHistory();
    loadDashboard();
    showToast("檔案匯入完成！", "success");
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
    tbody.innerHTML = `<tr><td colspan="9"><div class="empty-state">目前還沒有過去的購買紀錄</div></td></tr>`;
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
          ${h.source === "initial" ? "舊紀錄" : "平常紀錄"}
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
  showToast("已刪除這筆紀錄");
  loadHistory();
  loadDashboard();
};

async function handleLoadDemo() {
  await api("/api/demo/load", { method: "POST" });
  showToast("已載入示範資料！可以點去各頁逛逛", "success");
  loadDashboard();
  if (state.currentView === "inventory") loadInventory();
  if (state.currentView === "habits") loadHabits();
  if (state.currentView === "add") loadHistory();
}

async function handleClearAllHistory() {
  if (!confirm("確定要清除這個帳號全部的購買歷史紀錄嗎？（目前家裡還有哪些庫存會保留，不會不見）")) return;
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
  if (!confirm("確定要清空這個帳號的全部庫存與購買紀錄嗎？")) return;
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
document.getElementById("actionModal").addEventListener("click", (e) => {
  if (e.target === e.currentTarget) closeActionModal();
});
document.getElementById("settingsModal").addEventListener("click", (e) => {
  if (e.target === e.currentTarget) document.getElementById("settingsModal").hidden = true;
});

document.addEventListener("DOMContentLoaded", initApp);
