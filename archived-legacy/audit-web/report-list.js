/* ── report-list.js ── */
/* globals: marked */
"use strict";

var SharedUI = window.AuditUI || null;
var BASE = "reports";

function withApiAuth(init) {
  return SharedUI && SharedUI.withApiAuth ? SharedUI.withApiAuth(init) : (init || {});
}

function appendTokenQuery(url) {
  return SharedUI && SharedUI.appendTokenQuery ? SharedUI.appendTokenQuery(url) : url;
}

// Data
var ALL = []; // full objects
var LIST = []; // list summary
var CUR = null;
var STAGE_RESULTS_UI = {
  items: [],
  activeKey: "",
};
var COVERAGE_TOOLTIP_UI = {
  el: null,
  activeAnchor: null,
};

// UI State
var UI = {
  query: "",
  sort: "added_desc",
  sortKey: "added",
  sortDir: "desc",
  audience: "all",
  audienceTags: [],
  issueRange: "all",
  caseView: "all_cases",
  typeTags: [],
  pageSize: 8,
  page: 1,
  totalPages: 1,
  listReady: false,
  loading: false,
  lastError: "",
};

// Auth / report meta（统一走 shared-ui）
var AUTH_KEY = SharedUI && SharedUI.AUTH_KEY ? SharedUI.AUTH_KEY : "audit_auth_v1";
var META_KEY = SharedUI && SharedUI.META_KEY ? SharedUI.META_KEY : "audit_report_meta_v1";
var CURRENT_USER = null; // { username, role }

function loadAuth() {
  if (SharedUI && SharedUI.getCurrentUser) {
    CURRENT_USER = SharedUI.getCurrentUser();
  } else {
    try {
      var raw = localStorage.getItem(AUTH_KEY);
      if (raw) CURRENT_USER = JSON.parse(raw);
      else CURRENT_USER = null;
    } catch (e) {
      CURRENT_USER = null;
    }
  }
  updateAuthUI();
}

function saveAuth(user) {
  if (SharedUI && SharedUI.saveCurrentUser) {
    CURRENT_USER = SharedUI.saveCurrentUser(user);
  } else {
    CURRENT_USER = user;
    if (user) localStorage.setItem(AUTH_KEY, JSON.stringify(user));
    else localStorage.removeItem(AUTH_KEY);
  }
  updateAuthUI();
  if (typeof renderList === "function") {
    UI.page = 1;
    renderList();
  }
}

function updateAuthUI() {
  var btn = $("userBtn");
  var nameEl = $("userName");
  var iconEl = $("userIcon");
  if (!btn || !nameEl || !iconEl) return;

  var icon = ICON_SVG.user;
  if (CURRENT_USER && CURRENT_USER.role === "admin") icon = ICON_SVG.crown;
  else if (CURRENT_USER && CURRENT_USER.role === "manager")
    icon = ICON_SVG.briefcase;

  iconEl.innerHTML = icon;
  if (CURRENT_USER && CURRENT_USER.username) {
    nameEl.textContent = CURRENT_USER.username;
  } else {
    nameEl.textContent = "未登录";
  }
}

function setHiddenState(el, hidden) {
  if (!el) return;
  el.classList.toggle("hidden", !!hidden);
  if (hidden) el.setAttribute("aria-hidden", "true");
  else el.removeAttribute("aria-hidden");
}

function isActuallyHidden(el) {
  if (!el) return true;
  return el.hidden || el.classList.contains("hidden") || el.style.display === "none";
}

function toggleAuthModal() {
  var modal = $("authModal");
  var mask = $("authMask");
  if (!modal || !mask) return;
  var isOpen = !isActuallyHidden(modal);
  if (isOpen) {
    setHiddenState(modal, true);
    setHiddenState(mask, true);
    return;
  }
  if (CURRENT_USER) {
    $("authUsername").value = CURRENT_USER.username || "";
    $("authRole").value = CURRENT_USER.role || "user";
  } else {
    $("authUsername").value = "";
    $("authRole").value = "user";
  }
  setHiddenState(mask, false);
  setHiddenState(modal, false);
}

function closeAuthModal(event) {
  if (event && event.target !== event.currentTarget) return;
  var modal = $("authModal");
  var mask = $("authMask");
  setHiddenState(modal, true);
  setHiddenState(mask, true);
}

function confirmAuth() {
  var username = $("authUsername").value.trim();
  var role = $("authRole").value;
  if (!username) {
    toast("请输入用户名", "error");
    return;
  }
  saveAuth({ username: username, role: role });
  closeAuthModal();
  toast("已切换为: " + username + " (" + role + ")", "success");
}

function logoutAuth() {
  saveAuth(null);
  closeAuthModal();
  toast("已退出登录", "success");
}

function isAdminOrManager() {
  return (
    CURRENT_USER &&
    (CURRENT_USER.role === "admin" || CURRENT_USER.role === "manager")
  );
}

function canViewReport(vid) {
  if (isAdminOrManager()) return true;
  if (!CURRENT_USER || !CURRENT_USER.username) return false;
  var meta = getReportMeta(vid);
  return meta && meta.created_by === CURRENT_USER.username;
}

function getReportMeta(vid) {
  if (SharedUI && SharedUI.getReportMeta) return SharedUI.getReportMeta(vid);
  try {
    var raw = localStorage.getItem(META_KEY);
    var all = raw ? JSON.parse(raw) : {};
    return all[vid] || null;
  } catch (e) {
    return null;
  }
}

// Trash / Purge (local, user-scoped)
function getTrashKey() {
  return (
    TRASH_KEY +
    (CURRENT_USER && CURRENT_USER.username ? "::" + CURRENT_USER.username : "")
  );
}
function getPurgedKey() {
  return (
    PURGED_KEY +
    (CURRENT_USER && CURRENT_USER.username ? "::" + CURRENT_USER.username : "")
  );
}

// Trash / Purge (local)
var TRASH_KEY = "audit_report_trash_v1";
var PURGED_KEY = "audit_report_purged_v1";
var TRASH = {}; // { vid: {...} }
var PURGED = {}; // { vid: 1 }

// Player / subs / heatmap
var player = null;
var subTimer = null;
var subAutoScroll = true;
var subLastIdx = -1;
var hmCanvas = null;
var hmCtx = null;
var calData = null;

// 文本字幕高亮缓存：按报告缓存精彩段落时间范围与关键词
var highlightCache = {};

// 任务流状态（提交即见 + 实时进度）
var TASKS = {
  items: [],
  map: {},
  limit: 12,
  focusedTaskId: "",
  detailTaskId: "",
  detailLogs: {},
  detailLoading: false,
  retryingTaskId: "",
  sse: null,
  sseConnected: false,
  sseRetryTimer: null,
  pollTimer: null,
  listRefreshTimer: null,
};

// URL 状态，避免重复自动打开详情
var URL_STATE = {
  initialVidHandled: false,
  initialTaskHandled: false,
};

// YouTube IFrame API
var ytReady = new Promise(function (resolve) {
  window.onYouTubeIframeAPIReady = resolve;
});
(function () {
  var s = document.createElement("script");
  s.src = "https://www.youtube.com/iframe_api";
  document.head.appendChild(s);
})();

function $(id) {
  return document.getElementById(id);
}

var ICON_SVG = {
  user: '<svg class="icon-inline" viewBox="0 0 24 24" fill="none" aria-hidden="true"><circle cx="12" cy="8" r="4" stroke="currentColor" stroke-width="1.8"/><path d="M4 20a8 8 0 0 1 16 0" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>',
  crown:
    '<svg class="icon-inline" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M3 7l4.5 4L12 5l4.5 6L21 7l-2 12H5L3 7z" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/><path d="M8 17h8" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>',
  briefcase:
    '<svg class="icon-inline" viewBox="0 0 24 24" fill="none" aria-hidden="true"><rect x="3" y="7" width="18" height="12" rx="2" stroke="currentColor" stroke-width="1.8"/><path d="M9 7V5a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2" stroke="currentColor" stroke-width="1.8"/><path d="M3 12h18" stroke="currentColor" stroke-width="1.8"/></svg>',
  play: '<svg class="icon-inline" viewBox="0 0 24 24" fill="none" aria-hidden="true"><polygon points="10 8 16 12 10 16 10 8" fill="currentColor" stroke="none"/><circle cx="12" cy="12" r="10" stroke="currentColor" stroke-width="1.8"/></svg>',
  thumbsUp:
    '<svg class="icon-inline" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M7 11v9H4v-9h3zm2 9h6.4a2 2 0 0 0 1.97-1.66l1.1-6A2 2 0 0 0 16.5 10H13V6.8a2.8 2.8 0 0 0-2.8-2.8L9 7.5V20z" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"/></svg>',
  comment:
    '<svg class="icon-inline" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M4 5h16a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H9l-5 4v-4H4a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2z" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"/></svg>',
  trend:
    '<svg class="icon-inline" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M4 16l5-5 4 4 7-7" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/><path d="M15 8h5v5" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  heart:
    '<svg class="icon-inline" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M12 20s-7-4.35-9-8.4C1.5 8.2 3.55 5 7 5c2.05 0 3.25 1.05 5 3 1.75-1.95 2.95-3 5-3 3.45 0 5.5 3.2 4 6.6C19 15.65 12 20 12 20z" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"/></svg>',
  file: '<svg class="icon-inline" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M7 3h7l5 5v13H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"/><path d="M14 3v6h6" stroke="currentColor" stroke-width="1.7"/></svg>',
  tv: '<svg class="icon-inline" viewBox="0 0 24 24" fill="none" aria-hidden="true"><rect x="3" y="5" width="18" height="12" rx="2" stroke="currentColor" stroke-width="1.7"/><path d="M9 20h6M12 17v3" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/></svg>',
  clock:
    '<svg class="icon-inline" viewBox="0 0 24 24" fill="none" aria-hidden="true"><circle cx="12" cy="12" r="9" stroke="currentColor" stroke-width="1.7"/><path d="M12 7v5l3 2" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  calendar:
    '<svg class="icon-inline" viewBox="0 0 24 24" fill="none" aria-hidden="true"><rect x="3" y="5" width="18" height="16" rx="2" stroke="currentColor" stroke-width="1.7"/><path d="M8 3v4M16 3v4M3 10h18" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/></svg>',
  target:
    '<svg class="icon-inline" viewBox="0 0 24 24" fill="none" aria-hidden="true"><circle cx="12" cy="12" r="9" stroke="currentColor" stroke-width="1.7"/><circle cx="12" cy="12" r="4.5" stroke="currentColor" stroke-width="1.7"/><circle cx="12" cy="12" r="1.5" fill="currentColor"/></svg>',
  edit: '<svg class="icon-inline" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M4 20h4l11-11-4-4L4 16v4z" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"/><path d="M13 7l4 4" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/></svg>',
  users:
    '<svg class="icon-inline" viewBox="0 0 24 24" fill="none" aria-hidden="true"><circle cx="9" cy="8" r="3.2" stroke="currentColor" stroke-width="1.7"/><circle cx="16.5" cy="9" r="2.5" stroke="currentColor" stroke-width="1.6"/><path d="M3.5 19a5.5 5.5 0 0 1 11 0" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/><path d="M14 19a4.2 4.2 0 0 1 6.5-3.5" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg>',
  globe:
    '<svg class="icon-inline" viewBox="0 0 24 24" fill="none" aria-hidden="true"><circle cx="12" cy="12" r="9" stroke="currentColor" stroke-width="1.7"/><path d="M3 12h18M12 3c2.8 2.8 2.8 15.2 0 18M12 3c-2.8 2.8-2.8 15.2 0 18" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/></svg>',
  image:
    '<svg class="icon-inline" viewBox="0 0 24 24" fill="none" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="2" stroke="currentColor" stroke-width="1.7"/><circle cx="8.5" cy="9" r="1.5" fill="currentColor"/><path d="M21 16l-5-5-5 6-3-3-5 6" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  clipboard:
    '<svg class="icon-inline" viewBox="0 0 24 24" fill="none" aria-hidden="true"><rect x="6" y="5" width="12" height="16" rx="2" stroke="currentColor" stroke-width="1.7"/><path d="M9 5.5h6v-2h-6z" stroke="currentColor" stroke-width="1.7"/></svg>',
  book: '<svg class="icon-inline" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/><path d="M6.5 2H20v18H6.5A2.5 2.5 0 0 1 4 17.5v-13A2.5 2.5 0 0 1 6.5 2z" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"/></svg>',
  barChart:
    '<svg class="icon-inline" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M3 20h18M7 16v-4M12 16V8M17 16v-7" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>',
};

function iconWithLabel(key, label, extraClass) {
  return (
    '<span class="icon-label' +
    (extraClass ? " " + extraClass : "") +
    '">' +
    (ICON_SVG[key] || "") +
    "<span>" +
    esc(label) +
    "</span></span>"
  );
}

function toast(msg, type) {
  if (SharedUI && SharedUI.toast) return SharedUI.toast(msg, type);
  var el = $("toast");
  if (!el) return;
  el.textContent = msg;
  el.className = "toast show" + (type ? " " + type : "");
  clearTimeout(el._tid);
  el._tid = setTimeout(function () {
    el.className = "toast";
  }, 2200);
}

// ── Theme / Present mode ──
function applyThemeFromStorage() {
  if (SharedUI && SharedUI.applyThemeFromStorage) return SharedUI.applyThemeFromStorage();
  var t = localStorage.getItem("theme");
  if (!t) {
    try {
      t =
        window.matchMedia &&
        window.matchMedia("(prefers-color-scheme: dark)").matches
          ? "dark"
          : "light";
    } catch (_) {
      t = "light";
    }
  }
  document.documentElement.setAttribute("data-theme", t);
}
function applyPresentFromStorage() {
  if (SharedUI && SharedUI.applyPresentFromStorage) return SharedUI.applyPresentFromStorage();
  var p = localStorage.getItem("present");
  document.documentElement.setAttribute(
    "data-mode",
    p === "1" ? "present" : "",
  );
  var btn = $("presentBtn");
  if (btn) btn.setAttribute("aria-pressed", p === "1" ? "true" : "false");
}
window.toggleTheme = function () {
  if (SharedUI && SharedUI.toggleTheme) return SharedUI.toggleTheme();
  var cur = document.documentElement.getAttribute("data-theme") || "light";
  var next = cur === "dark" ? "light" : "dark";
  document.documentElement.setAttribute("data-theme", next);
  localStorage.setItem("theme", next);
  toast(next === "dark" ? "已切换到暗色主题" : "已切换到浅色主题");
};
window.togglePresent = function () {
  if (SharedUI && SharedUI.togglePresent) return SharedUI.togglePresent();
  var cur = localStorage.getItem("present") === "1";
  var next = !cur;
  localStorage.setItem("present", next ? "1" : "0");
  document.documentElement.setAttribute("data-mode", next ? "present" : "");
  var btn = $("presentBtn");
  if (btn) btn.setAttribute("aria-pressed", next ? "true" : "false");
  toast(next ? "已开启演示模式" : "已关闭演示模式");
};

// ── Utilities ──
function fmtN(n) {
  if (SharedUI && SharedUI.formatNumber) return SharedUI.formatNumber(n);
  if (n == null || n === "" || n === 0) return "—";
  n = +n;
  if (!Number.isFinite(n)) return "—";
  if (n >= 1e9) return (n / 1e9).toFixed(1) + "B";
  if (n >= 1e6) return (n / 1e6).toFixed(1) + "M";
  if (n >= 1e3) return (n / 1e3).toFixed(1) + "K";
  return n.toLocaleString();
}
function fmtDur(s) {
  if (SharedUI && SharedUI.formatDuration) return SharedUI.formatDuration(s);
  if (!s) return "—";
  s = +s;
  var h = Math.floor(s / 3600),
    m = Math.floor((s % 3600) / 60),
    ss = Math.floor(s % 60);
  if (h)
    return (
      h + ":" + String(m).padStart(2, "0") + ":" + String(ss).padStart(2, "0")
    );
  return m + ":" + String(ss).padStart(2, "0");
}
function fmtDate(d) {
  if (!d || String(d).length !== 8) return "—";
  d = String(d);
  return d.slice(0, 4) + "-" + d.slice(4, 6) + "-" + d.slice(6, 8);
}
function daysSince(d) {
  if (!d || String(d).length !== 8) return 0;
  d = String(d);
  var t = new Date(d.slice(0, 4) + "-" + d.slice(4, 6) + "-" + d.slice(6, 8));
  return Math.max(1, Math.floor((Date.now() - t) / 864e5));
}
function likeRate(l, v) {
  return !v || !l ? "—" : ((l / v) * 100).toFixed(2) + "%";
}
function normalizeScoreText(s) {
  var t = String(s == null ? "" : s)
    .trim()
    .toUpperCase();
  return t || "—";
}
function scoreGrade(s) {
  if (SharedUI && SharedUI.scoreGrade) return SharedUI.scoreGrade(s);
  var m = normalizeScoreText(s).match(/SSS|S|[A-F][+-]?/);
  return m ? m[0] : "—";
}
function scoreLetter(s) {
  if (SharedUI && SharedUI.scoreLetter) return SharedUI.scoreLetter(s);
  var grade = scoreGrade(s);
  return grade === "—" ? "—" : grade.charAt(0);
}
function scoreClass(s) {
  if (SharedUI && SharedUI.scoreClass) return SharedUI.scoreClass(s);
  var letter = scoreLetter(s);
  if (letter === "S") return "score-S";
  return letter === "—" ? "score-B" : "score-" + letter;
}
function scoreSemanticLabel(s) {
  if (SharedUI && SharedUI.scoreSemanticLabel) return SharedUI.scoreSemanticLabel(s);
  var l = scoreLetter(s);
  var map = {"S":"卓越","A":"优秀","B":"良好","C":"一般","D":"待改进","E":"较差","F":"较差"};
  return map[l] || "";
}
function isTextVid(vid) {
  if (SharedUI && SharedUI.isTextVid) return SharedUI.isTextVid(vid);
  return String(vid || "").indexOf("txt_") === 0;
}
function thumbUrl(vid) {
  if (SharedUI && SharedUI.thumbUrl) return SharedUI.thumbUrl(vid);
  if (isTextVid(vid)) return "assets/icons/icon-data.svg";
  return "https://i.ytimg.com/vi/" + vid + "/hqdefault.jpg";
}
function esc(s) {
  return String(s == null ? "" : s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}
function normalize(s) {
  return String(s || "")
    .toLowerCase()
    .trim();
}
function splitAudience(raw) {
  if (SharedUI && SharedUI.splitAudience) return SharedUI.splitAudience(raw);
  return String(raw || "")
    .split(/[\/,,，;；、\s]+/)
    .map(function (x) {
      return x.trim();
    })
    .filter(Boolean);
}

function parseTaskTime(value) {
  if (!value) return 0;
  var t = Date.parse(value);
  return Number.isFinite(t) ? t : 0;
}

function taskAgeMs(task) {
  if (!task) return 0;
  var updated = parseTaskTime(task.updated_at);
  var created = parseTaskTime(task.created_at);
  var base = updated || created;
  if (!base) return 0;
  return Math.max(0, Date.now() - base);
}

function truncateTaskText(value, maxLen) {
  var text = String(value == null ? "" : value);
  var limit = Math.max(8, parseInt(maxLen, 10) || 0);
  if (!limit || text.length <= limit) return text;
  return text.slice(0, Math.max(0, limit - 1)).trimEnd() + "…";
}

function parseTaskProgress(value) {
  var n = parseInt(value, 10);
  if (!Number.isFinite(n)) n = 0;
  return Math.max(0, Math.min(100, n));
}

function taskStatusText(status) {
  var s = String(status || "").toLowerCase();
  if (s === "queued") return "排队中";
  if (s === "running") return "进行中";
  if (s === "completed") return "已完成";
  if (s === "failed") return "失败";
  return "未知";
}

function taskStageText(stage) {
  var s = String(stage || "").toLowerCase();
  if (!s) return "准备中";
  if (s === "queued") return "排队中，即将开始...";
  if (s === "starting") return "正在启动分析...";
  if (s === "ingest") return "正在下载视频信息和字幕...";
  if (s === "stt" || s === "whisper") return "正在用 AI 识别语音内容...";
  if (s === "step0") return "正在提取视频字幕，约需 1-2 分钟...";
  if (s === "step0.5") return "正在识别场景结构...";
  if (s === "step0.8") return "正在计算关键指标...";
  if (s === "step1" || s === "step1_story" || s === "step1_data")
    return "AI 正在从编剧、数据、运营三个角度深度分析...";
  if (s === "step1_ops") return "正在汇总运营策略分析...";
  if (s === "step1_cover") return "正在分析封面视觉效果...";
  if (s === "step3") return "报告正在生成中，马上就好...";
  if (s === "step3.5") return "AI 正在做最后的质量检查...";
  if (s === "step3.6") return "正在修正评分和评级...";
  if (s === "write_report") return "正在写入最终报告...";
  if (s === "pipeline_done") return "分析完成，正在整理结果...";
  if (s === "sync_assets") return "正在同步到报告页面...";
  if (s === "sync_assets_retrying") return "同步遇到问题，正在重试...";
  if (s === "completed") return "分析完成";
  if (s === "failed") return "分析失败";
  return stage;
}

function taskErrorCodeText(code) {
  var c = String(code || "").toLowerCase();
  if (c === "sync_assets_failed") return "前端资源同步失败";
  return code || "—";
}

function taskFailureHint(task) {
  if (!task || task.status !== "failed") return "";
  if (task.error_code === "sync_assets_failed") {
    return "主流程通常已经完成，当前失败点在“同步前端资源”。可以先查看日志，再点“重试同步”，不用重跑整条 pipeline。";
  }
  return "这是任务执行失败。请先看失败原因和日志，确认是模型、网络还是输入数据问题。";
}

function buildTaskUrl(taskId, vid) {
  var q = "report-list.html";
  var params = [];
  if (vid) params.push("vid=" + encodeURIComponent(vid));
  if (taskId) params.push("taskId=" + encodeURIComponent(taskId));
  if (params.length) q += "?" + params.join("&");
  return q;
}

function setTaskHistoryState(taskId, vid, replace) {
  var next = buildTaskUrl(taskId, vid);
  var state = { taskId: taskId || "", vid: vid || "" };
  if (replace) history.replaceState(state, "", next);
  else history.pushState(state, "", next);
}

function normalizeTask(raw) {
  if (!raw || !raw.task_id) return null;
  var status = String(raw.status || "queued").toLowerCase();
  if (!/^(queued|running|completed|failed)$/.test(status)) status = "queued";

  var prev = raw && raw.task_id ? TASKS.map[String(raw.task_id)] : null;
  var task = {
    task_id: String(raw.task_id),
    vid: String(raw.vid || ""),
    type: String(raw.type || "").toLowerCase() === "text" ? "text" : "video",
    title: String(raw.title || raw.vid || raw.task_id),
    status: status,
    progress: parseTaskProgress(raw.progress),
    stage: String(raw.stage || status),
    line: String(raw.line || raw.last_line || ""),
    error: String(raw.error || ""),
    error_code: String(raw.error_code || ""),
    can_retry_sync: !!raw.can_retry_sync,
    artifact_summary:
      raw && raw.artifact_summary && typeof raw.artifact_summary === "object"
        ? raw.artifact_summary
        : prev && prev.artifact_summary
          ? prev.artifact_summary
          : null,
    logs: Array.isArray(raw.logs)
      ? raw.logs.map(function (line) {
          return String(line || "");
        }).filter(Boolean)
      : [],
    created_at: raw.created_at || "",
    started_at: raw.started_at || "",
    finished_at: raw.finished_at || "",
    updated_at: raw.updated_at || raw.created_at || "",
  };

  if (task.status === "completed") {
    task.progress = 100;
    task.stage = "completed";
  }

  return task;
}

function taskSortValue(task) {
  return parseTaskTime(task.updated_at) || parseTaskTime(task.created_at) || 0;
}

function updateTaskStore(items) {
  TASKS.items = [];
  TASKS.map = {};
  for (var i = 0; i < (items || []).length; i++) {
    var t = normalizeTask(items[i]);
    if (!t) continue;
    TASKS.items.push(t);
    TASKS.map[t.task_id] = t;
  }
  TASKS.items.sort(function (a, b) {
    return taskSortValue(b) - taskSortValue(a);
  });
}

function upsertTask(item) {
  var t = normalizeTask(item);
  if (!t) return;

  var old = TASKS.map[t.task_id];
  if (old) {
    for (var k in t) old[k] = t[k];
  } else {
    TASKS.map[t.task_id] = t;
    TASKS.items.push(t);
  }

  TASKS.items.sort(function (a, b) {
    return taskSortValue(b) - taskSortValue(a);
  });
  if (TASKS.items.length > TASKS.limit) {
    TASKS.items = TASKS.items.slice(0, TASKS.limit);
    var nextMap = {};
    for (var i = 0; i < TASKS.items.length; i++)
      nextMap[TASKS.items[i].task_id] = TASKS.items[i];
    TASKS.map = nextMap;
  }
}

function isTaskReady(task) {
  if (!task || !task.vid) return false;
  return LIST.some(function (v) {
    return v.vid === task.vid;
  });
}

// 将进行中的任务直接混入列表顶部，避免额外面板
function buildInlineTaskItems() {
  var items = [];
  var staleFailedMs = 24 * 3600 * 1000;
  for (var i = 0; i < TASKS.items.length; i++) {
    var task = TASKS.items[i];
    if (!task || !task.task_id) continue;
    if (task.vid && (isTrashed(task.vid) || isPurged(task.vid))) continue;
    if (task.status === "completed" && isTaskReady(task)) continue;
    if (
      task.status === "failed" &&
      task.task_id !== TASKS.focusedTaskId &&
      taskAgeMs(task) > staleFailedMs
    ) {
      continue;
    }
    items.push(task);
  }
  items.sort(function (a, b) {
    return taskSortValue(b) - taskSortValue(a);
  });
  return items;
}

function renderInlineTaskCard(task) {
  var pct = parseTaskProgress(task.progress);
  var statusText = taskStatusText(task.status);
  var stageText =
    task.status === "completed" && !isTaskReady(task)
      ? "等待入列"
      : taskStageText(task.stage);
  var typeText = task.type === "text" ? "文本任务" : "视频任务";
  var thumb = task.vid ? thumbUrl(task.vid) : "assets/icons/icon-data.svg";
  var createdText = fmtDt(task.created_at);
  var dateText =
    createdText && createdText !== "—" ? "提交 " + createdText : "刚刚提交";
  var lineText = truncateTaskText(
    task.line ||
      (task.status === "failed"
        ? task.error || "任务执行失败，请稍后重试"
        : task.status === "completed"
          ? "报告已生成并同步，可在列表查看"
          : task.stage === "sync_assets"
            ? "报告已生成，正在同步到前端…"
            : task.stage === "pipeline_done"
              ? "主流程已完成，准备同步前端…"
              : "任务已提交，正在处理中…"),
    task.status === "failed" ? 120 : 160,
  );
  var taskStateClass = String(task.status || "").toLowerCase();
  
  var borderClass = 'border-border/50';
  var bgClass = 'bg-card';
  if(taskStateClass === 'running') {
    bgClass = 'bg-primary-weak/30';
    borderClass = 'border-primary/30';
  } else if(taskStateClass === 'failed') {
    bgClass = 'bg-danger-weak/30';
    borderClass = 'border-danger/30';
  } else if(taskStateClass === 'completed') {
    bgClass = 'bg-success-weak/30';
    borderClass = 'border-success/30';
  }

  if (TASKS.focusedTaskId && task.task_id === TASKS.focusedTaskId) {
    borderClass = 'border-primary/60 shadow-[inset_0_0_0_1px_rgba(var(--primary-rgb),0.3)]';
  }

  return (
    '<div class="group flex flex-col md:flex-row gap-4 p-4 rounded-3xl border ' + borderClass + ' ' + bgClass + ' hover:border-primary/40 hover:shadow-bento transition-all duration-300 cursor-pointer overflow-hidden relative" role="button" tabindex="0" data-task-id="' +
    esc(task.task_id) +
    '" aria-label="查看任务 ' +
    esc(task.title || task.vid || task.task_id) +
    '">' +
    '<div class="absolute top-3 right-5 text-4xl font-black tracking-tighter text-muted/20 pointer-events-none z-0">' +
    pct +
    '%</div>' +
    '<div class="relative w-full md:w-[280px] aspect-video bg-secondary rounded-2xl overflow-hidden border border-border/40 shrink-0 z-10">' +
    '<img src="' +
    esc(thumb) +
    '" alt="" loading="lazy" class="w-full h-full object-cover opacity-80 group-hover:opacity-100 transition-opacity">' +
    '<div class="absolute inset-0 bg-gradient-to-t from-black/50 to-transparent"></div>' +
    '<div class="absolute bottom-2 right-2 px-2 py-0.5 rounded-md bg-black/60 text-white text-[10px] font-bold border border-white/10 backdrop-blur-md">' +
    esc(typeText) +
    '</div>' +
    '</div>' +
    '<div class="flex flex-col flex-1 min-w-0 z-10 py-1">' +
    '<div class="flex items-start justify-between gap-3">' +
    '<div class="flex-1 min-w-0">' +
    '<div class="text-[15px] font-black tracking-tight leading-snug truncate">' +
    esc(task.title || task.vid || task.task_id) +
    '</div>' +
    '<div class="mt-1 text-[12px] font-bold text-muted truncate">' +
    esc(task.vid || task.task_id) +
    '</div>' +
    '</div>' +
    '<span class="shrink-0 px-2.5 py-1 rounded-md bg-secondary border border-border/60 text-[11px] font-black text-muted">' +
    esc(typeText) +
    '</span>' +
    '</div>' +
    '<div class="mt-3 flex items-center gap-2 text-[12px] font-bold text-muted/80">' +
    '<span>' +
    esc(stageText) +
    '</span><span class="opacity-50">·</span><span>' +
    esc(dateText) +
    '</span>' +
    '</div>' +
    '<div class="mt-4 flex items-center justify-between gap-3 text-[12px] font-black">' +
    '<span class="' + (taskStateClass === 'failed' ? 'text-danger' : taskStateClass === 'completed' ? 'text-success' : 'text-primary') + '">' +
    esc(statusText) +
    '</span>' +
    '<span class="text-muted">' +
    pct +
    '%</span>' +
    '</div>' +
    '<div class="mt-1.5 h-1.5 w-full bg-secondary rounded-full overflow-hidden border border-border/40">' +
    '<div class="h-full bg-gradient-to-r from-primary to-primary-2 transition-all duration-300" style="width:' +
    pct +
    '%"></div>' +
    '</div>' +
    '<div class="mt-3 p-2.5 rounded-xl bg-surface/50 border border-border/40 text-[12px] font-bold text-foreground leading-relaxed line-clamp-2">' +
    esc(lineText) +
    '</div>' +
    (task.status === "failed" && task.error
      ? '<div class="mt-2 text-[11px] font-bold text-danger leading-relaxed">' + esc(truncateTaskText(task.error, 120)) + '</div>'
      : '') +
    '</div>' +
    '</div>'
  );
}

function focusTaskInList(taskId) {
  TASKS.focusedTaskId = taskId || "";
  var task = TASKS.map[TASKS.focusedTaskId || ""];
  if (task && task.vid && task.status === "completed" && isTaskReady(task)) {
    openDetailByVid(task.vid);
    return;
  }
  renderList();
  if (taskId) openTaskDrawer(taskId, { keepVid: !!(CUR && CUR.vid) });
}

function scheduleListReload(delay) {
  if (TASKS.listRefreshTimer) clearTimeout(TASKS.listRefreshTimer);
  TASKS.listRefreshTimer = setTimeout(
    function () {
      loadList();
    },
    Math.max(800, delay || 1200),
  );
}

function maybeOpenTaskReport(task) {
  if (!task || !task.vid) return;
  if (task.status !== "completed") return;
  if (!TASKS.focusedTaskId || TASKS.focusedTaskId !== task.task_id) return;

  if (isTaskReady(task)) {
    openDetailByVid(task.vid);
    return;
  }
  scheduleListReload(1000);
}

function stopTaskPolling() {
  if (TASKS.pollTimer) {
    clearInterval(TASKS.pollTimer);
    TASKS.pollTimer = null;
  }
}

function startTaskPolling() {
  if (TASKS.pollTimer) return;
  TASKS.pollTimer = setInterval(function () {
    fetchTasks(false);
  }, 5000);
}

function stopTaskSse() {
  if (TASKS.sseRetryTimer) {
    clearTimeout(TASKS.sseRetryTimer);
    TASKS.sseRetryTimer = null;
  }
  if (TASKS.sse) {
    try {
      TASKS.sse.close();
    } catch (_) {}
    TASKS.sse = null;
  }
  TASKS.sseConnected = false;
}

function connectTaskSse() {
  stopTaskSse();
  var es;
  try {
    es = new EventSource(appendTokenQuery("/api/tasks/events"));
  } catch (_) {
    startTaskPolling();
    return;
  }

  TASKS.sse = es;

  es.onopen = function () {
    TASKS.sseConnected = true;
    stopTaskPolling();
    renderList();
  };

  es.onmessage = function (ev) {
    if (!ev || !ev.data) return;
    try {
      var data = JSON.parse(ev.data);
      if (data && data.type === "snapshot" && Array.isArray(data.tasks)) {
        updateTaskStore(data.tasks);
        renderList();
        renderTaskDrawer();
        return;
      }
      upsertTask(data);
      if (data && data.task_id) {
        var eventTask = TASKS.map[data.task_id];
        if (eventTask && data.line) {
          var nextLogs = (getTaskLogsCache(data.task_id) || []).slice();
          if (!nextLogs.length || nextLogs[nextLogs.length - 1] !== String(data.line)) {
            nextLogs.push(String(data.line));
            if (nextLogs.length > 200) nextLogs = nextLogs.slice(nextLogs.length - 200);
            TASKS.detailLogs[data.task_id] = nextLogs;
          }
        }
      }
      renderList();
      renderTaskDrawer();
      var task = TASKS.map[(data && data.task_id) || ""];
      if (task) {
        if (task.status === "completed") scheduleListReload(1200);
        maybeOpenTaskReport(task);
      }
    } catch (_) {}
  };

  es.onerror = function () {
    TASKS.sseConnected = false;
    renderList();
    try {
      es.close();
    } catch (_) {}
    TASKS.sse = null;
    startTaskPolling();
    if (!TASKS.sseRetryTimer) {
      TASKS.sseRetryTimer = setTimeout(function () {
        TASKS.sseRetryTimer = null;
        connectTaskSse();
      }, 3000);
    }
  };
}

async function fetchTasks(showErrorToast) {
  try {
    var data = await fetch(
      "/api/tasks?limit=" + TASKS.limit + "&_=" + Date.now(),
      withApiAuth({ cache: "no-store" }),
    ).then(function (r) {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    });
    var items = (data && data.tasks) || [];
    updateTaskStore(items);
    renderList();

    for (var i = 0; i < TASKS.items.length; i++) {
      if (TASKS.items[i].status === "completed") {
        scheduleListReload(1600);
        break;
      }
    }
  } catch (e) {
    if (showErrorToast) toast("任务加载失败：" + (e.message || e), "error");
  }
}

function initTaskStream() {
  var qs = new URLSearchParams(location.search || "");
  TASKS.focusedTaskId = qs.get("taskId") || "";
  TASKS.detailTaskId = TASKS.focusedTaskId || "";
  connectTaskSse();
  fetchTasks(false);
  startTaskPolling();
}

function getTaskLogsCache(taskId) {
  return TASKS.detailLogs[taskId] || [];
}

async function fetchTaskDetail(taskId) {
  if (!taskId) return null;
  var data = await fetch(
    "/api/tasks/" + encodeURIComponent(taskId) + "?_=" + Date.now(),
    withApiAuth({ cache: "no-store" }),
  ).then(function (r) {
    if (!r.ok) throw new Error("HTTP " + r.status);
    return r.json();
  });
  if (data && data.task) {
    upsertTask(data.task);
    return TASKS.map[taskId] || normalizeTask(data.task);
  }
  return TASKS.map[taskId] || null;
}

async function fetchTaskLogs(taskId, silent) {
  if (!taskId) return [];
  try {
    var data = await fetch(
      "/api/tasks/" + encodeURIComponent(taskId) + "/logs?limit=200&_=" + Date.now(),
      withApiAuth({ cache: "no-store" }),
    ).then(function (r) {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    });
    var logs = Array.isArray(data && data.logs)
      ? data.logs.map(function (line) {
          return String(line || "");
        }).filter(Boolean)
      : [];
    TASKS.detailLogs[taskId] = logs;
    return logs;
  } catch (e) {
    if (!silent) toast("任务日志加载失败：" + (e.message || e), "error");
    return getTaskLogsCache(taskId);
  }
}

function closeTaskDrawer(skipHistory) {
  var drawer = $("taskDrawer");
  var mask = $("taskMask");
  setHiddenState(drawer, true);
  setHiddenState(mask, true);
  TASKS.detailTaskId = "";
  TASKS.focusedTaskId = "";
  renderList();
  if (skipHistory) return;
  if (CUR && CUR.vid) {
    setTaskHistoryState("", CUR.vid, false);
    return;
  }
  setTaskHistoryState("", "", false);
}

function renderTaskDrawer() {
  var drawer = $("taskDrawer");
  var body = $("taskDrawerBody");
  var sub = $("taskDrawerSub");
  var retryBtn = $("taskRetrySyncBtn");
  var refreshBtn = $("taskRefreshBtn");
  if (!drawer || !body || !sub || !retryBtn || !refreshBtn) return;

  var taskId = TASKS.detailTaskId;
  var task = taskId ? TASKS.map[taskId] : null;
  var mask = $("taskMask");
  if (!taskId || !task) {
    setHiddenState(drawer, true);
    setHiddenState(mask, true);
    return;
  }

  setHiddenState(drawer, false);
  setHiddenState(mask, false);
  var logs = getTaskLogsCache(taskId);
  var statusText = taskStatusText(task.status);
  var stageText =
    task.status === "completed" && !isTaskReady(task)
      ? "等待入列"
      : taskStageText(task.stage);
  var pct = parseTaskProgress(task.progress);
  var errorText = task.error || task.line || "—";
  var canRetry = !!task.can_retry_sync;
  var isRetrying = TASKS.retryingTaskId === taskId;

  sub.textContent =
    task.status === "failed"
      ? "可查看失败原因、最近日志，并在支持时仅重试同步"
      : "可查看当前阶段、最近日志和同步状态";

  retryBtn.hidden = !canRetry;
  retryBtn.disabled = isRetrying;
  retryBtn.textContent = isRetrying ? "重试中..." : "重试同步";
  refreshBtn.disabled = TASKS.detailLoading;

  var artifactMetricsHtml = buildTaskArtifactMetricCards(task);

  body.innerHTML =
    '<div class="task-drawer-card">' +
    '<div class="task-drawer-title">' + esc(task.title || task.vid || task.task_id) + "</div>" +
    '<div class="task-drawer-meta">' +
    '<span class="tag task-tag">' + esc(statusText) + "</span>" +
    '<span class="tag task-tag">' + esc(stageText) + "</span>" +
    (task.error_code
      ? '<span class="tag task-tag">' + esc(taskErrorCodeText(task.error_code)) + "</span>"
      : "") +
    "</div>" +
    '</div>' +
    '<div class="task-drawer-card task-drawer-progress">' +
    '<div class="task-drawer-progress-head"><span>任务进度</span><span>' +
    pct +
    '%</span></div>' +
    '<div class="task-progress-track"><div class="task-progress-bar" style="width:' +
    pct +
    '%"></div></div>' +
    '<div class="task-drawer-hint">' +
    esc(task.line || (task.status === "completed" ? "任务已完成" : "暂无最近进展")) +
    "</div>" +
    "</div>" +
    '<div class="task-drawer-grid">' +
    '<div class="task-drawer-kv"><div class="k">任务 ID</div><div class="v">' +
    esc(task.task_id) +
    "</div></div>" +
    '<div class="task-drawer-kv"><div class="k">视频 ID</div><div class="v">' +
    esc(task.vid || "—") +
    "</div></div>" +
    '<div class="task-drawer-kv"><div class="k">提交时间</div><div class="v">' +
    esc(fmtDt(task.created_at)) +
    "</div></div>" +
    '<div class="task-drawer-kv"><div class="k">最近更新</div><div class="v">' +
    esc(fmtDt(task.updated_at)) +
    "</div></div>" +
    "</div>" +
    artifactMetricsHtml +
    (task.status === "failed"
      ? '<div class="task-drawer-card">' +
        '<div class="task-drawer-title">失败原因</div>' +
        '<div class="task-drawer-error">' + esc(errorText) + "</div>" +
        (taskFailureHint(task)
          ? '<div class="task-drawer-hint">' + esc(taskFailureHint(task)) + "</div>"
          : "") +
        "</div>"
      : "") +
    '<div class="task-log-box">' +
    '<div class="task-log-head"><span class="task-log-title">最近日志</span><span class="task-log-meta">' +
    esc(logs.length ? ("共 " + logs.length + " 行") : "暂无日志") +
    "</span></div>" +
    '<div class="task-log-body">' +
    (logs.length
      ? logs.map(function (line) {
          return '<div class="task-log-line">' + esc(line) + "</div>";
        }).join("")
      : '<div class="task-log-empty">还没有可显示的任务日志。</div>') +
    "</div></div>";
}

async function openTaskDrawer(taskId, opts) {
  opts = opts || {};
  if (!taskId) return;
  TASKS.detailTaskId = taskId;
  TASKS.focusedTaskId = taskId;
  TASKS.detailLoading = true;
  renderList();
  renderTaskDrawer();
  try {
    await fetchTaskDetail(taskId);
    await fetchTaskLogs(taskId, true);
  } catch (e) {
    toast("任务详情加载失败：" + (e.message || e), "error");
  } finally {
    TASKS.detailLoading = false;
    renderList();
    renderTaskDrawer();
  }

  if (!opts.skipHistory) {
    var task = TASKS.map[taskId];
    setTaskHistoryState(taskId, opts.keepVid ? (task && task.vid) || (CUR && CUR.vid) : "", false);
  }
}

async function refreshTaskDrawer(taskId, silent) {
  var id = taskId || TASKS.detailTaskId || TASKS.focusedTaskId;
  if (!id) return;
  TASKS.detailLoading = true;
  renderTaskDrawer();
  try {
    await fetchTaskDetail(id);
    await fetchTaskLogs(id, !!silent);
  } catch (e) {
    if (!silent) toast("任务刷新失败：" + (e.message || e), "error");
  } finally {
    TASKS.detailLoading = false;
    renderList();
    renderTaskDrawer();
  }
}

async function retryTaskSync(taskId) {
  var id = taskId || TASKS.detailTaskId || TASKS.focusedTaskId;
  if (!id || TASKS.retryingTaskId) return;
  TASKS.retryingTaskId = id;
  renderTaskDrawer();
  try {
    var data = await fetch(
      "/api/tasks/" + encodeURIComponent(id) + "/retry-sync",
      withApiAuth({ method: "POST" }),
    ).then(async function (r) {
      var text = await r.text();
      var body = {};
      try {
        body = text ? JSON.parse(text) : {};
      } catch (_) {
        body = {};
      }
      if (!r.ok) {
        var msg = (body && body.error) || ("HTTP " + r.status);
        if (body && body.task) upsertTask(body.task);
        throw new Error(msg);
      }
      return body;
    });
    if (data && data.task) upsertTask(data.task);
    await refreshTaskDrawer(id, true);
    toast("已触发同步重试");
    scheduleListReload(1200);
  } catch (e) {
    await refreshTaskDrawer(id, true);
    toast("重试同步失败：" + (e.message || e), "error");
  } finally {
    TASKS.retryingTaskId = "";
    renderList();
    renderTaskDrawer();
  }
}

// Views tiers
function getTierLevel(n, t1, t2, t3) {
  if (!n || !Number.isFinite(+n)) return 0;
  if (n >= t3) return 3;
  if (n >= t2) return 2;
  if (n >= t1) return 1;
  return 0;
}
function getViewsTier(n) {
  return getTierLevel(n, 500000, 2000000, 5000000);
}
function getDailyTier(n) {
  return getTierLevel(n, 100000, 500000, 1000000);
}

function hotBadge(level) {
  return level >= 3 ? '<span class="pill mid">爆款</span>' : "";
}

function nowIso() {
  return new Date().toISOString();
}
function fmtDt(iso) {
  if (!iso) return "—";
  var d = new Date(iso);
  if (isNaN(d.getTime())) return "—";
  return d.toLocaleString();
}
function formatTaskMetricNumber(value, digits) {
  if (value == null || value === "") return "—";
  var n = Number(value);
  if (!Number.isFinite(n)) return "—";
  return n.toFixed(Math.max(0, digits == null ? 0 : digits));
}
function formatTaskMetricPercent(value) {
  if (value == null || value === "") return "—";
  var n = Number(value);
  if (!Number.isFinite(n)) return "—";
  return (n * 100).toFixed(1) + "%";
}
function buildTaskArtifactMetricCards(task) {
  var summary = task && task.artifact_summary;
  if (!summary || typeof summary !== "object" || !summary.available) return "";

  var pipeline = summary.pipeline_metrics || null;
  var translation = summary.translation_metrics || null;
  var alert = summary.alert || null;
  var cards = [];
  var stageTableHtml = "";

  if (pipeline && pipeline.stages && typeof pipeline.stages === "object") {
    var retryStages = Array.isArray(pipeline.retry_stages) ? pipeline.retry_stages : [];
    var tokens = 0;
    var hasTokens = false;
    var stageKeys = Object.keys(pipeline.stages);
    for (var i = 0; i < stageKeys.length; i++) {
      var item = pipeline.stages[stageKeys[i]] || {};
      var tokenValue = Number(item.tokens);
      if (Number.isFinite(tokenValue)) {
        tokens += tokenValue;
        hasTokens = true;
      }
    }

    cards.push(
      '<div class="task-drawer-kv"><div class="k">Pipeline 总耗时</div><div class="v">' +
        esc(formatMetricSec(pipeline.total_sec || 0)) +
        "</div></div>",
    );
    cards.push(
      '<div class="task-drawer-kv"><div class="k">阶段数</div><div class="v">' +
        esc(String(Number(pipeline.stage_count || stageKeys.length || 0))) +
        "</div></div>",
    );
    cards.push(
      '<div class="task-drawer-kv"><div class="k">累计 tokens</div><div class="v">' +
        esc(hasTokens ? fmtN(tokens) : "—") +
        "</div></div>",
    );
    cards.push(
      '<div class="task-drawer-kv"><div class="k">返工阶段</div><div class="v">' +
        esc(retryStages.length ? retryStages.length + " 个" : "无") +
        "</div></div>",
    );

    var preferred = [
      "step1_story",
      "step1_data",
      "step1_cover",
      "step1_ops",
      "step3",
      "step3_5",
      "step3_7",
      "step3_retry",
      "step3_5_retry",
      "write_report",
    ];
    var stageOrder = [];
    var seen = {};
    for (var p = 0; p < preferred.length; p++) {
      if (
        Object.prototype.hasOwnProperty.call(pipeline.stages, preferred[p]) &&
        !seen[preferred[p]]
      ) {
        stageOrder.push(preferred[p]);
        seen[preferred[p]] = true;
      }
    }
    for (var stageKey in pipeline.stages) {
      if (!Object.prototype.hasOwnProperty.call(pipeline.stages, stageKey) || seen[stageKey]) continue;
      stageOrder.push(stageKey);
      seen[stageKey] = true;
    }
    if (stageOrder.length) {
      var stageRows = "";
      for (var s = 0; s < stageOrder.length; s++) {
        var stageName = stageOrder[s];
        var stageItem = pipeline.stages[stageName] || {};
        var stageTokenText = formatMetricTokens(stageItem.tokens);
        stageRows +=
          '<div class="metrics-row' +
          (stageName.indexOf("retry") >= 0 ? ' is-retry' : '') +
          '">' +
          '<div class="metrics-stage">' + esc(pipelineStageLabel(stageName)) + '</div>' +
          '<div class="metrics-sec">' + esc(formatMetricSec(stageItem.sec)) + '</div>' +
          '<div class="metrics-tokens">' + (stageTokenText ? esc(stageTokenText) : '—') + '</div>' +
          '</div>';
      }
      stageTableHtml =
        '<div class="task-drawer-card">' +
        '<div class="task-drawer-title">阶段耗时明细</div>' +
        '<div class="metrics-table task-metrics-table">' +
        '<div class="metrics-row metrics-header">' +
        '<div class="metrics-stage">阶段</div>' +
        '<div class="metrics-sec">耗时</div>' +
        '<div class="metrics-tokens">tokens</div>' +
        '</div>' +
        stageRows +
        '</div></div>';
    }
  }

  if (translation) {
    cards.push(
      '<div class="task-drawer-kv"><div class="k">术语一致率</div><div class="v">' +
        esc(formatTaskMetricPercent(translation.term_consistency)) +
        "</div></div>",
    );
    cards.push(
      '<div class="task-drawer-kv"><div class="k">时间戳有效率</div><div class="v">' +
        esc(formatTaskMetricPercent(translation.timestamp_validity)) +
        "</div></div>",
    );
    cards.push(
      '<div class="task-drawer-kv"><div class="k">碎片比例</div><div class="v">' +
        esc(formatTaskMetricPercent(translation.fragment_ratio)) +
        "</div></div>",
    );
    cards.push(
      '<div class="task-drawer-kv"><div class="k">翻译返工</div><div class="v">' +
        esc(
          translation.rework_triggered
            ? "已触发（" + String(Number(translation.rework_round_count || 0)) + " 轮）"
            : "未触发",
        ) +
        "</div></div>",
    );
  }

  if (alert) {
    cards.push(
      '<div class="task-drawer-kv"><div class="k">告警状态</div><div class="v">' +
        esc(alert.has_alerts ? "有告警" : alert.exists ? "无告警" : "未生成") +
        "</div></div>",
    );
    cards.push(
      '<div class="task-drawer-kv"><div class="k">告警数量</div><div class="v">' +
        esc(String(Number(alert.count || 0))) +
        "</div></div>",
    );
  }

  if (!cards.length && !stageTableHtml) return "";
  return (
    '<div class="task-drawer-card">' +
    '<div class="task-drawer-title">产物指标摘要</div>' +
    '<div class="task-drawer-grid">' +
    cards.join("") +
    "</div></div>" +
    stageTableHtml
  );
}
function countObj(o) {
  return Object.keys(o || {}).length;
}
function isTrashed(vid) {
  return !!TRASH[vid];
}
function isPurged(vid) {
  return !!PURGED[vid];
}

function loadTrashState() {
  var tk = getTrashKey();
  var pk = getPurgedKey();
  try {
    TRASH = JSON.parse(localStorage.getItem(tk) || "{}") || {};
  } catch (_) {
    TRASH = {};
  }
  try {
    PURGED = JSON.parse(localStorage.getItem(pk) || "{}") || {};
  } catch (_) {
    PURGED = {};
  }
}
function saveTrashState() {
  var tk = getTrashKey();
  var pk = getPurgedKey();
  localStorage.setItem(tk, JSON.stringify(TRASH));
  localStorage.setItem(pk, JSON.stringify(PURGED));
}
function updateTrashBtnCount() {
  var btn = $("trashBtn");
  if (!btn) return;
  btn.textContent = "回收站（" + countObj(TRASH) + "）";
}
function markRemoved(v) {
  if (!v || !v.vid) return;
  TRASH[v.vid] = {
    vid: v.vid,
    titleZh: v.titleZh || "",
    titleEn: v.titleEn || v.vid,
    channel: v.channel || "",
    deletedAt: nowIso(),
  };
  delete PURGED[v.vid];
  saveTrashState();
  updateTrashBtnCount();
}
function restoreFromTrash(vid) {
  if (!TRASH[vid]) return;
  delete TRASH[vid];
  delete PURGED[vid];
  saveTrashState();
  updateTrashBtnCount();
}
function purgeFromTrash(vid) {
  if (!TRASH[vid]) return;
  delete TRASH[vid];
  PURGED[vid] = 1;
  saveTrashState();
  updateTrashBtnCount();
}
function clearTrashToPurged() {
  var vids = Object.keys(TRASH);
  for (var i = 0; i < vids.length; i++) PURGED[vids[i]] = 1;
  TRASH = {};
  saveTrashState();
  updateTrashBtnCount();
}
function restoreAllPurged() {
  PURGED = {};
  saveTrashState();
  updateTrashBtnCount();
}

function parseMeta(md) {
  var m = md.match(/<!--meta:(.*?)-->/);
  if (!m) return {};
  try {
    return JSON.parse(m[1]);
  } catch (e) {
    return {};
  }
}
function parseAuditVerdict(md) {
  var m = md.match(/<!--audit-verdict:(.*?)-->/);
  if (!m) return {};
  try {
    return JSON.parse(m[1]);
  } catch (e) {
    return {};
  }
}
function toCount(value) {
  if (value == null || value === "") return 0;
  var n = Number(value);
  return Number.isFinite(n) ? n : 0;
}
function getReportImprovementCount(metaObj, fallbackValue) {
  if (fallbackValue != null && fallbackValue !== "") return toCount(fallbackValue);
  if (!metaObj || typeof metaObj !== "object") return 0;
  if (metaObj.improvement_count != null && metaObj.improvement_count !== "") {
    return toCount(metaObj.improvement_count);
  }
  return toCount(metaObj.issues);
}
function getAuditIssueCount(auditObj, fallbackValue) {
  if (fallbackValue != null && fallbackValue !== "") return toCount(fallbackValue);
  if (!auditObj || typeof auditObj !== "object") return 0;
  return Array.isArray(auditObj.issues) ? auditObj.issues.length : 0;
}
function getAuditVerdictLabel(auditObj, fallbackLabel) {
  if (fallbackLabel != null && fallbackLabel !== "" && String(fallbackLabel) !== "待判断") {
    return String(fallbackLabel);
  }
  var verdict = "";
  if (auditObj && typeof auditObj === "object") {
    verdict = String(auditObj.verdict || "").trim().toUpperCase();
  }
  var map = {
    PASS: "通过",
    WARN: "预警",
    FAIL: "不通过",
    SKIP: "程序修正",
    UNKNOWN: "待判断",
  };
  return map[verdict] || String(fallbackLabel || "待判断");
}
function isProgrammaticStep35(item) {
  return getAuditVerdictLabel(item && item.auditVerdict, item && item.auditVerdictLabel) === "程序修正";
}
function getDisplayedAuditIssueCount(item) {
  return isProgrammaticStep35(item) ? 0 : toCount(item && item.auditIssueCount);
}
function getStep35BadgeText(item) {
  var label = getAuditVerdictLabel(item && item.auditVerdict, item && item.auditVerdictLabel);
  return label === "程序修正" ? "Step3.5 程序修正" : ("自审 " + label);
}
function parsePipelineModels(md) {
  var m = md.match(/<!--pipeline-models:(.*?)-->/);
  if (!m) return {};
  try {
    return JSON.parse(m[1]);
  } catch (e) {
    return {};
  }
}

function normalizePipelineMetrics(raw) {
  if (!raw || typeof raw !== "object") return null;
  var stages = raw.stages;
  if (!stages || typeof stages !== "object") return null;

  var outStages = {};
  for (var k in stages) {
    if (!Object.prototype.hasOwnProperty.call(stages, k)) continue;
    var item = stages[k] || {};
    var sec = Number(item.sec);
    var stageObj = {
      sec: Number.isFinite(sec) ? sec : 0,
    };
    if (item.tokens != null && item.tokens !== "") {
      stageObj.tokens = item.tokens;
    }
    if (item.used_model) stageObj.used_model = String(item.used_model);
    if (item.used_endpoint) stageObj.used_endpoint = String(item.used_endpoint);
    if (item.used_base_url) stageObj.used_base_url = String(item.used_base_url);
    if (item.candidate_index != null && item.candidate_index !== "") {
      stageObj.candidate_index = item.candidate_index;
    }
    outStages[k] = stageObj;
  }

  var total = Number(raw.total_sec);
  return {
    vid: String(raw.vid || ""),
    generated_at: String(raw.generated_at || ""),
    total_sec: Number.isFinite(total) ? total : 0,
    stages: outStages,
  };
}

function getModelForSection(secType, pipelineModels, itemCoverModel) {
  if (secType === "cover" && itemCoverModel) {
    return String(itemCoverModel).split("@")[0] || "";
  }
  if (!pipelineModels || !Object.keys(pipelineModels).length) return "";
  var map = {
    summary_overview: "step3",
    conclusion: "step3",
    story_overview: "step3",
    story_experience: "step3",
    highlights: "step1_a",
    diagnosis: "step1_a",
    insights: "step3",
    reference: "step3",
    audience: "step3",
    data: "step3",
    route: "step3",
    fix: "step1_a",
    combo: "step1_a",
    bonus: "step1_a",
    title: "step3",
    tags: "step3",
    patterns: "step1_a",
    cover: "cover",
    default: "step3",
  };
  var stageKey = map[secType] || "step3";
  var val = pipelineModels[stageKey] || "";
  var modelName = val.split("@")[0] || "";
  return modelName ? ("配置模型 · " + modelName) : "";
}

function parseOneliner(md) {
  var m =
    md.match(/## 快速定位\s*\n+(.+)/) || md.match(/## 一句话结论\s*\n+(.+)/);
  return m ? m[1].trim() : "";
}

function parseCoverGrade(md) {
  var m =
    md.match(/\*\*总评\*\*\s*[：:]\s*(SSS|S|[A-D][+\-]?)\s*级?/i) ||
    md.match(/\*\*总评\s*[：:]\s*(SSS|S|[A-D][+\-]?)\s*级?/i);
  return m ? m[1].toUpperCase() : "";
}

function scoreRank(score) {
  if (!score || score === "—") return -9999;
  var s = String(score).trim().toUpperCase();
  var directMap = {
    SSS: 99,
    S: 90,
    A: 80,
    B: 70,
    C: 60,
    D: 50,
  };
  if (Object.prototype.hasOwnProperty.call(directMap, s)) return directMap[s];
  var base = s.charCodeAt(0);
  if (base < 65 || base > 90) return -9999;
  var letter = 90 - base;
  var bonus = 0;
  if (s.indexOf("+") >= 0) bonus = 0.3;
  if (s.indexOf("-") >= 0) bonus = -0.3;
  return letter + bonus;
}

function issueOk(v) {
  if (UI.issueRange === "all") return true;
  var n = toCount(v.reportImprovementCount);
  if (UI.issueRange === "0") return n === 0;
  if (UI.issueRange === "1-2") return n >= 1 && n <= 2;
  if (UI.issueRange === "3+") return n >= 3;
  return true;
}
function audienceOk(v) {
  // 兼容旧的单选模式 + 新的多选标签
  if (UI.audienceTags && UI.audienceTags.length > 0) {
    var items = splitAudience(v.audience).map(normalize);
    return UI.audienceTags.some(function (t) {
      return items.indexOf(normalize(t)) >= 0;
    });
  }
  if (UI.audience === "all") return true;
  var items = splitAudience(v.audience).map(normalize);
  return items.indexOf(normalize(UI.audience)) >= 0;
}
function typeOk(v) {
  if (!UI.typeTags || UI.typeTags.length === 0) return true;
  var items = splitAudience(v.audience || "").map(normalize);
  return UI.typeTags.some(function (t) {
    return items.indexOf(normalize(t)) >= 0;
  });
}
function caseViewOk(v) {
  var mode = UI.caseView || "all_cases";
  if (mode === "all_cases") return true;
  if (mode === "good_cases") return (v.caseLabel || "") === "good_cases";
  if (mode === "bad_cases") return (v.caseLabel || "") === "bad_cases";
  if (mode === "recent_cases") return true;
  return true;
}
function ownerOk(v) {
  if (isAdminOrManager()) return true;
  if (!CURRENT_USER || !CURRENT_USER.username) return true; // 未登录时显示全部（便于 Demo）
  return canViewReport(v.vid);
}
function queryOk(v) {
  var q = normalize(UI.query);
  if (!q) return true;
  var hay = [v.titleZh, v.titleEn, v.channel, v.oneliner, v.audience]
    .map(normalize)
    .join(" ");
  return hay.indexOf(q) >= 0;
}

function applySort(list) {
  var sortKey = UI.sortKey || "added";
  var sortDir = UI.sortDir || "desc";

  function toEpoch(v) {
    if (!v) return 0;
    var s = String(v);
    if (/^\d{8}$/.test(s)) {
      var d = new Date(
        s.slice(0, 4) + "-" + s.slice(4, 6) + "-" + s.slice(6, 8),
      );
      return isNaN(d.getTime()) ? 0 : d.getTime();
    }
    var t = new Date(s).getTime();
    return isNaN(t) ? 0 : t;
  }

  var out = list.slice();
  out.sort(function (a, b) {
    var av, bv;
    if (sortKey === "views") {
      av = a.views || 0;
      bv = b.views || 0;
    } else if (sortKey === "score") {
      av = scoreRank(a.score);
      bv = scoreRank(b.score);
    } else if (sortKey === "auditIssues") {
      av = toCount(a.auditIssueCount);
      bv = toCount(b.auditIssueCount);
    } else if (sortKey === "upload") {
      av = toEpoch(a.uploadDate || "");
      bv = toEpoch(b.uploadDate || "");
    } else if (sortKey === "added") {
      var ma = getReportMeta(a.vid);
      var mb = getReportMeta(b.vid);
      av = toEpoch(
        ma && ma.submitted_at ? ma.submitted_at : a.uploadDate || "",
      );
      bv = toEpoch(
        mb && mb.submitted_at ? mb.submitted_at : b.uploadDate || "",
      );
    } else {
      av = 0;
      bv = 0;
    }
    var cmp = av - bv;
    return sortDir === "desc" ? -cmp : cmp;
  });
  return out;
}

function computeList() {
  var filtered = LIST.filter(function (v) {
    if (isTrashed(v.vid) || isPurged(v.vid)) return false;
    return queryOk(v) && audienceOk(v) && typeOk(v) && issueOk(v) && caseViewOk(v) && ownerOk(v);
  });
  if ((UI.caseView || "all_cases") === "recent_cases") {
    filtered = filtered.sort(function (a, b) {
      return reportTimestamp(b) - reportTimestamp(a);
    }).slice(0, 12);
    return filtered;
  }
  filtered = applySort(filtered);
  return filtered;
}

function updateCountLabel(reportTotal, taskCount, page, totalPages) {
  var label = $("countLabel");
  if (!label) return;
  if (!UI.listReady && taskCount <= 0) {
    label.textContent = "正在读取案例库…";
    return;
  }
  if (!UI.listReady && taskCount > 0) {
    label.textContent = "案例库加载中，当前有 " + taskCount + " 个任务在跑";
    return;
  }
  var viewLabelMap = {
    all_cases: "全部案例",
    good_cases: "靓题库",
    bad_cases: "错题库",
    recent_cases: "最近新增",
  };
  var parts = [
    (viewLabelMap[UI.caseView || "all_cases"] || "全部案例") + " · 共 " + reportTotal + " 条",
    "第 " + page + "/" + totalPages + " 页",
  ];
  if (taskCount > 0) parts.push(taskCount + " 个任务进行中");
  label.textContent = parts.join(" · ");
}

function reportTimestamp(v) {
  if (!v) return 0;
  var meta = getReportMeta(v.vid) || {};
  if (meta && meta.submitted_at) return parseTaskTime(meta.submitted_at);
  var upload = v.uploadDate ? String(v.uploadDate) : "";
  if (/^\d{8}$/.test(upload)) {
    var d = new Date(
      upload.slice(0, 4) + "-" + upload.slice(4, 6) + "-" + upload.slice(6, 8),
    );
    return isNaN(d.getTime()) ? 0 : d.getTime();
  }
  var t = Date.parse(upload);
  return Number.isFinite(t) ? t : 0;
}

function updateWorkspaceOverview(reports, tasks) {
  reports = Array.isArray(reports) ? reports : [];
  tasks = Array.isArray(tasks) ? tasks : [];

  var statReports = $("workspaceStatReports");
  var statTasks = $("workspaceStatTasks");
  var statTasksMeta = $("workspaceStatTasksMeta");
  var statLatestTitle = $("workspaceStatLatestTitle");
  var statLatestMeta = $("workspaceStatLatestMeta");

  var goodCases = reports.filter(function (item) {
    return (item.caseLabel || "") === "good_cases";
  });
  var badCases = reports.filter(function (item) {
    return (item.caseLabel || "") === "bad_cases";
  });

  if (statReports) statReports.textContent = UI.listReady ? String(goodCases.length) : "—";
  if (statTasks) statTasks.textContent = UI.listReady ? String(badCases.length) : "—";

  if (statTasksMeta) {
    if (!UI.listReady) {
      statTasksMeta.textContent = "正在分析高风险案例与复盘价值。";
    } else if (!badCases.length) {
      statTasksMeta.textContent = "当前没有明显错题案例，可继续关注新入库内容。";
    } else {
      var highRisk = badCases.filter(function (item) {
        return (item.riskLevel || "") === "high";
      }).length;
      var taskSuffix = tasks.length ? " · " + tasks.length + " 个任务进行中" : "";
      statTasksMeta.textContent = "高风险 " + highRisk + " 条，待闭坑 " + badCases.length + " 条" + taskSuffix;
    }
  }

  if (!statLatestTitle || !statLatestMeta) return;

  if (!UI.listReady && !reports.length) {
    statLatestTitle.textContent = "加载中…";
    statLatestMeta.textContent = "正在读取最近入库的案例。";
    return;
  }

  if (!reports.length) {
    statLatestTitle.textContent = "暂无";
    statLatestMeta.textContent = "当前筛选条件下还没有可复盘的案例。";
    return;
  }

  var latest = reports.slice().sort(function (a, b) {
    return reportTimestamp(b) - reportTimestamp(a);
  })[0];
  var latestInfo = getReportMeta(latest.vid) || {};
  var latestAt = latestInfo && latestInfo.submitted_at
    ? fmtDt(latestInfo.submitted_at)
    : fmtDate(latest.uploadDate);
  var latestChannel = latest.channel || (isTextVid(latest.vid) ? "文本输入" : "未知来源");

  statLatestTitle.textContent = latest.titleZh || latest.titleEn || latest.vid;
  statLatestMeta.textContent = latestChannel + (
    latestAt && latestAt !== "—"
      ? " · " + latestAt + " 入库"
      : " · 已同步到案例库"
  );
}

function setLoading(text) {
  var el = $("loadingLabel");
  if (!el) return;
  el.textContent = text || "";
}

function renderAudienceOptions(list) {
  var sel = $("audienceSelect");
  if (!sel) return;
  var set = {};
  list.forEach(function (v) {
    var items = splitAudience(v.audience);
    for (var i = 0; i < items.length; i++) set[items[i]] = true;
  });
  var opts = Object.keys(set).sort(function (a, b) {
    return a.localeCompare(b);
  });
  var cur = UI.audience;
  sel.innerHTML = ['<option value="all">全部</option>']
    .concat(
      opts.map(function (a) {
        return '<option value="' + esc(a) + '">' + esc(a) + "</option>";
      }),
    )
    .join("");
  if (opts.indexOf(cur) >= 0 || cur === "all") sel.value = cur;
  else {
    sel.value = "all";
    UI.audience = "all";
  }
}

function estimateHitRate(v) {
  if (!v || !v.heatmap || !v.heatmap.length) return null;
  var ranges = parseHighlightRanges(v);
  if (!ranges.length) return null;
  var threshold = 0.35;
  var hitCount = 0;
  for (var i = 0; i < ranges.length; i++) {
    var rs = Math.max(0, ranges[i].start - 15);
    var re = ranges[i].end + 15;
    var maxVal = 0;
    for (var j = 0; j < v.heatmap.length; j++) {
      var h = v.heatmap[j];
      if (h.start_time < re && h.end_time > rs) {
        maxVal = Math.max(maxVal, Number(h.value) || 0);
      }
    }
    if (maxVal > threshold) hitCount++;
  }
  return ranges.length ? hitCount / ranges.length : null;
}
function resolveHitRate(v) {
  if (v && Number.isFinite(v.hitRate)) return v.hitRate;
  if (v && v.cal && Number.isFinite(v.cal.hit_rate)) return v.cal.hit_rate;
  var estimated = estimateHitRate(v);
  return Number.isFinite(estimated) ? estimated : null;
}

function renderList() {
  var reports = computeList();
  var taskList = buildInlineTaskItems();
  var taskItems = taskList.map(function (task) {
    return { __kind: "task", data: task };
  });
  var displayList = taskItems.concat(
    reports.map(function (v) {
      return { __kind: "report", data: v };
    }),
  );
  var totalCards = displayList.length;
  UI.totalPages = Math.max(1, Math.ceil(totalCards / UI.pageSize));
  if (UI.page > UI.totalPages) UI.page = 1;
  var start = (UI.page - 1) * UI.pageSize;
  var end = start + UI.pageSize;
  var visible = displayList.slice(start, end);
  updateCountLabel(reports.length, taskItems.length, UI.page, UI.totalPages);
  updateWorkspaceOverview(reports, taskList);

  var el = $("vidList");
  if (!el) return;

  if (!UI.listReady && !taskItems.length) {
    el.innerHTML = '<div class="empty">加载中…</div>';
    renderPager(0);
    return;
  }
  if (UI.lastError && !totalCards) {
    el.innerHTML =
      '<div class="empty">加载失败：' + esc(UI.lastError) + "</div>";
    renderPager(0);
    return;
  }
  if (!totalCards) {
    el.innerHTML = '<div class="empty">没有匹配的报告</div>';
    renderPager(0);
    return;
  }

  var html = "";
  for (var i = 0; i < visible.length; i++) {
    var item = visible[i];
    if (item && item.__kind === "task") {
      html += renderInlineTaskCard(item.data);
      continue;
    }

    var v = item && item.data ? item.data : item;
    var viewsTier = getViewsTier(v.views);
    var dailyTier = getDailyTier(v.dailyViews);
    var scoreText = scoreGrade(v.score);
    var semanticText = scoreSemanticLabel(v.score);

    var cardHitRate = resolveHitRate(v);
    var cardHitText =
      cardHitRate == null
        ? "命中率 —"
        : "命中率 " + Math.round(cardHitRate * 100) + "%";
    var cardHitClass = "none";
    if (cardHitRate != null) {
      if (cardHitRate >= 0.5) cardHitClass = "good";
      else if (cardHitRate >= 0.3) cardHitClass = "mid";
      else cardHitClass = "bad";
    }

    var isText = isTextVid(v.vid);
    var metaInfo = getReportMeta(v.vid) || {};
    var addedAt =
      metaInfo && metaInfo.submitted_at ? fmtDt(metaInfo.submitted_at) : "";
    if (addedAt === "—") addedAt = "";
    var dateLabel = addedAt
      ? "添加 " + addedAt
      : "发布 " + fmtDate(v.uploadDate);
    var channelText = v.channel || (isText ? "文本输入" : "未知来源");
    var audienceTags = splitAudience(v.audience)
      .map(function (a) {
        return '<span class="tag aud">' + esc(a) + "</span>";
      })
      .join("");
    var issueCount = toCount(v.reportImprovementCount);
    var coverBadge = v.coverGrade
      ? '<div class="cover-grade-badge ' + scoreClass(v.coverGrade) + '">封面 ' + esc(scoreGrade(v.coverGrade)) + "</div>"
      : "";
    var textMeta = metaInfo && metaInfo.text_length
      ? iconWithLabel(
          "edit",
          "字数 " + String(metaInfo.text_length),
          "stats-item",
        )
      : "";
    var caseLabelTextMap = {
      good_cases: "靓题库",
      bad_cases: "错题库",
      all_cases: "案例",
    };
    var riskLabelMap = {
      low: "低风险",
      medium: "中风险",
      high: "高风险",
    };
    var learningLabelMap = {
      low: "低学习价值",
      medium: "中学习价值",
      high: "高学习价值",
    };
    var displayedAuditIssueCount = getDisplayedAuditIssueCount(v);
    var step35Programmatic = isProgrammaticStep35(v);
    var casePills =
      '<span class="tag case-tag case-' + esc(v.caseLabel || "all_cases") + '">' + esc(caseLabelTextMap[v.caseLabel || "all_cases"] || "案例") + '</span>' +
      '<span class="tag risk-tag risk-' + esc(v.riskLevel || "medium") + '">' + esc(riskLabelMap[v.riskLevel || "medium"] || "中风险") + '</span>' +
      '<span class="tag learning-tag learning-' + esc(v.learningValue || "medium") + '">' + esc(learningLabelMap[v.learningValue || "medium"] || "中学习价值") + '</span>' +
      '<span class="tag audit-judgement">' + esc(getStep35BadgeText(v)) + '</span>';

    html +=
      '<div class="vid-card" role="button" tabindex="0" data-vid="' +
      esc(v.vid) +
      '" aria-label="打开报告 ' +
      esc(v.titleZh || v.titleEn || v.vid) +
      '">' +
      '<div class="thumb">' +
      '<img src="' +
      thumbUrl(v.vid) +
      '" alt="" loading="lazy">' +
      '<div class="thumb-overlay"></div>' +
      '<div class="score-float ' +
      scoreClass(v.score) +
      '">' +
      esc(scoreText) +
      '<span class="score-semantic">' + esc(semanticText || "待判断") + '</span>' +
      "</div>" +
      coverBadge +
      '<div class="dur-badge">' +
      fmtDur(v.duration) +
      "</div>" +
      '<div class="hitrate-badge ' +
      cardHitClass +
      '">' +
      esc(cardHitText) +
      "</div>" +
      "</div>" +
      '<div class="vid-info">' +
      '<div class="card-headline">' +
      '<div class="title-wrap">' +
      '<div class="title-zh">' +
      esc(v.titleZh || v.titleEn || v.vid) +
      "</div>" +
      '<div class="title-en">' +
      esc(v.titleEn || v.vid) +
      "</div>" +
      '</div>' +
      '<div class="headline-actions">' +
      '<span class="score-summary-pill ' + scoreClass(v.score) + '">' +
      '综合 ' + esc(scoreText) +
      (v.coverGrade ? '<span>· 封面 ' + esc(scoreGrade(v.coverGrade)) + '</span>' : '') +
      '</span>' +
      '<button class="mini-del" type="button" data-del="' +
      esc(v.vid) +
      '" aria-label="删除报告"><img src="assets/icons/trash.svg" alt="" /></button>' +
      "</div>" +
      "</div>" +
      '<div class="channel-row">' +
      '<span class="channel-name">' + esc(channelText) + '</span>' +
      '<span class="dot">·</span>' +
      '<span>' + esc(dateLabel) + '</span>' +
      (metaInfo && metaInfo.created_by
        ? '<span class="dot">·</span><span>提交人 ' + esc(metaInfo.created_by) + '</span>'
        : "") +
      "</div>" +
      '<div class="stats-row">' +
      iconWithLabel("play", fmtN(v.views) + ' · 日均 ' + fmtN(v.dailyViews), "stats-item stats-item-wide") +
      hotBadge(viewsTier) +
      iconWithLabel("thumbsUp", fmtN(v.likes), "stats-item") +
      iconWithLabel("comment", fmtN(v.comments), "stats-item") +
      iconWithLabel(
        "heart",
        likeRate(v.likes, v.views),
        "stats-item like-rate-item",
      ) +
      textMeta +
      "</div>" +
      '<div class="oneliner">' +
      esc(v.oneliner || "暂无一句话结论，建议打开详情页查看完整分析。") +
      "</div>" +
      '<div class="tags">' +
      casePills +
      audienceTags +
      ('<span class="tag issues">' + issueCount + " 个改进点</span>") +
      (step35Programmatic
        ? ""
        : (displayedAuditIssueCount
          ? '<span class="tag audit">自审问题 ' + displayedAuditIssueCount + ' 项</span>'
          : '<span class="tag audit quiet">自审未报问题</span>')) +
      "</div>" +
      "</div>" +
      "</div>";
  }

  el.innerHTML = html;

  var cards = el.querySelectorAll(".vid-card");
  for (var j = 0; j < cards.length; j++) {
    cards[j].addEventListener("click", function (e) {
      if (e.target && e.target.closest && e.target.closest("[data-del]"))
        return;
      var tid = this.getAttribute("data-task-id");
      if (tid) {
        focusTaskInList(tid);
        return;
      }
      openDetailByVid(this.getAttribute("data-vid"));
    });
    cards[j].addEventListener("keydown", function (e) {
      if (e.key !== "Enter" && e.key !== " ") return;
      if (e.target && e.target.closest && e.target.closest("[data-del]"))
        return;
      e.preventDefault();
      var tid = this.getAttribute("data-task-id");
      if (tid) {
        focusTaskInList(tid);
        return;
      }
      openDetailByVid(this.getAttribute("data-vid"));
    });
  }

  var delBtns = el.querySelectorAll("[data-del]");
  for (var k = 0; k < delBtns.length; k++) {
    delBtns[k].addEventListener("click", function (e) {
      e.stopPropagation();
      deleteReportByVid(this.getAttribute("data-del"));
    });
  }

  renderPager(totalCards);
}

function renderPager(total) {
  var topContainer = $("listMetaRight");
  var bottomContainer = $("listMetaBottom");
  if (!topContainer && !bottomContainer) return;

  if (total === 0) {
    if (topContainer) topContainer.innerHTML = "";
    if (bottomContainer) bottomContainer.innerHTML = "";
    return;
  }

  var p = UI.page;
  var tp = UI.totalPages;
  var html = "";
  html +=
    '<button class="btn sm" ' +
    (p <= 1 ? "disabled" : 'onclick="goToPage(' + (p - 1) + ')"') +
    ">上一页</button>";
  html += '<span class="pager-info">' + p + " / " + tp + "</span>";
  html +=
    '<button class="btn sm" ' +
    (p >= tp ? "disabled" : 'onclick="goToPage(' + (p + 1) + ')"') +
    ">下一页</button>";
  html += '<select class="pager-size" onchange="changePageSize(this.value)">';
  [4, 8, 12, 20, 50].forEach(function (sz) {
    html +=
      '<option value="' +
      sz +
      '"' +
      (UI.pageSize === sz ? " selected" : "") +
      ">" +
      sz +
      "/页</option>";
  });
  html += "</select>";

  if (topContainer) topContainer.innerHTML = html;
  if (bottomContainer) bottomContainer.innerHTML = html;
}

function goToPage(p) {
  if (p < 1 || p > UI.totalPages) return;
  UI.page = p;
  renderList();
}

function changePageSize(sz) {
  UI.pageSize = parseInt(sz, 10) || 8;
  UI.page = 1;
  renderList();
}

// ── Subs parse ──
function parseSubs(text) {
  if (!text) return [];
  var lines = text.split("\n"),
    result = [];
  for (var i = 0; i < lines.length; i++) {
    var m = lines[i].match(/^\[(\d{1,3}):(\d{2})\]\s*(.+)/);
    if (m)
      result.push({
        sec: parseInt(m[1]) * 60 + parseInt(m[2]),
        text: m[3].trim(),
      });
  }
  return result;
}

// ── Sections ──
var SEC_MAP = [
  // 新版教育型报告结构（优先匹配）
  {
    re: /总评总览|总评表|总评概览/,
    type: "summary_overview",
    icon: '<svg class="sec-icon-svg" viewBox="0 0 24 24" fill="none"><path d="M4 19h16" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/><path d="M7 15l3-3 2 2 5-6" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/><circle cx="7" cy="15" r="1" fill="currentColor"/><circle cx="10" cy="12" r="1" fill="currentColor"/><circle cx="12" cy="14" r="1" fill="currentColor"/><circle cx="17" cy="8" r="1" fill="currentColor"/></svg>',
  },
  {
    re: /快速定位|一句话结论/,
    type: "conclusion",
    icon: '<svg class="sec-icon-svg" viewBox="0 0 24 24" fill="none"><path d="M9 21h6M12 21v-4M12 3a7 7 0 0 1 7 7c0 2.38-1.19 4.47-3 5.74V17a1 1 0 0 1-1 1H9a1 1 0 0 1-1-1v-1.26C6.19 14.47 5 12.38 5 10a7 7 0 0 1 7-7z" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  },
  {
    re: /故事速览/,
    type: "story_overview",
    icon: '<svg class="sec-icon-svg" viewBox="0 0 24 24" fill="none"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/><path d="M6.5 2H20v18H6.5A2.5 2.5 0 0 1 4 17.5v-13A2.5 2.5 0 0 1 6.5 2z" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/></svg>',
  },
  {
    re: /故事线\s*[×xX]\s*观众体验|故事线.*观众体验/,
    type: "story_experience",
    icon: '<svg class="sec-icon-svg" viewBox="0 0 24 24" fill="none"><path d="M3 12h4l3-8 4 16 3-8h4" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  },
  {
    re: /亮点深拆|精彩段落/,
    type: "highlights",
    icon: '<svg class="sec-icon-svg" viewBox="0 0 24 24" fill="none"><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/></svg>',
  },
  {
    re: /问题诊断|最佳改法/,
    type: "diagnosis",
    icon: '<svg class="sec-icon-svg" viewBox="0 0 24 24" fill="none"><circle cx="12" cy="12" r="9" stroke="currentColor" stroke-width="1.5"/><path d="M12 8v5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/><circle cx="12" cy="16.5" r="1" fill="currentColor"/></svg>',
  },
  {
    re: /可复用的认知|锦上添花/,
    type: "insights",
    icon: '<svg class="sec-icon-svg" viewBox="0 0 24 24" fill="none"><path d="M12 3l2.7 5.5L21 9.3l-4.5 4.3L17.6 21 12 18l-5.6 3 1.1-7.4L3 9.3l6.3-.8L12 3z" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/></svg>',
  },
  {
    re: /延伸参考/,
    type: "reference",
    icon: '<svg class="sec-icon-svg" viewBox="0 0 24 24" fill="none"><path d="M10 13a5 5 0 0 0 7.07 0l2.83-2.83a5 5 0 1 0-7.07-7.07L11 5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/><path d="M14 11a5 5 0 0 0-7.07 0L4.1 13.83a5 5 0 0 0 7.07 7.07L13 19" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>',
  },

  // 旧版结构兼容
  {
    re: /目标观众/,
    type: "audience",
    icon: '<svg class="sec-icon-svg" viewBox="0 0 24 24" fill="none"><circle cx="9" cy="7" r="4" stroke="currentColor" stroke-width="1.5"/><path d="M3 21v-2a4 4 0 0 1 4-4h4a4 4 0 0 1 4 4v2" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>',
  },
  {
    re: /数据解读/,
    type: "data",
    icon: '<svg class="sec-icon-svg" viewBox="0 0 24 24" fill="none"><path d="M3 20h18M3 20l4-12h10l4 12M7 12l2 6 2-6 2 6 2-6" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  },
  {
    re: /内核路线/,
    type: "route",
    icon: '<svg class="sec-icon-svg" viewBox="0 0 24 24" fill="none"><path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z" stroke="currentColor" stroke-width="1.5"/><circle cx="12" cy="10" r="3" stroke="currentColor" stroke-width="1.5"/></svg>',
  },
  {
    re: /推荐组合/,
    type: "combo",
    icon: '<svg class="sec-icon-svg" viewBox="0 0 24 24" fill="none"><rect x="3" y="3" width="18" height="18" rx="2" stroke="currentColor" stroke-width="1.5"/><path d="M8 12h8M12 8v8" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>',
  },
  {
    re: /标题备选/,
    type: "title",
    icon: '<svg class="sec-icon-svg" viewBox="0 0 24 24" fill="none"><path d="M20.59 13.41l-7.17 7.17a2 2 0 0 1-2.83 0L2 12V2h10l8.59 8.59a2 2 0 0 1 0 2.82z" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/><path d="M7 7h.01" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  },
  {
    re: /选题标签/,
    type: "tags",
    icon: '<svg class="sec-icon-svg" viewBox="0 0 24 24" fill="none"><path d="M20.59 13.41l-7.17 7.17a2 2 0 0 1-2.83 0L2 12V2h10l8.59 8.59a2 2 0 0 1 0 2.82z" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/><path d="M7 7h.01" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  },
  {
    re: /好桥段/,
    type: "patterns",
    icon: '<svg class="sec-icon-svg" viewBox="0 0 24 24" fill="none"><rect x="2" y="4" width="20" height="16" rx="2" stroke="currentColor" stroke-width="1.5"/><path d="M2 8h20M8 4v16" stroke="currentColor" stroke-width="1.5"/><circle cx="5" cy="6" r="1" fill="currentColor"/><circle cx="5" cy="12" r="1" fill="currentColor"/><circle cx="5" cy="18" r="1" fill="currentColor"/></svg>',
  },
  {
    re: /封面分析|封面评分|第一眼冲击|情绪传达|信息层次|点击欲望|竞品对标|信息缺口|改进建议|情绪与受众|眯眼|UI.*避让|好奇心缺口|情绪.*对比/,
    type: "cover",
    icon: '<svg class="sec-icon-svg" viewBox="0 0 24 24" fill="none"><rect x="3" y="3" width="18" height="18" rx="2" stroke="currentColor" stroke-width="1.5"/><circle cx="8.5" cy="8.5" r="1.5" fill="currentColor"/><path d="M21 15l-5-5L5 21" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  },
];
function classifySec(t) {
  for (var i = 0; i < SEC_MAP.length; i++) {
    if (SEC_MAP[i].re.test(t)) return SEC_MAP[i];
  }
  return { type: "default", icon: ICON_SVG.file };
}

function parseSections(md) {
  var clean = String(md || "").replace(/<!--meta:.*?-->\s*\n?/, "");
  var lines = clean.split("\n"),
    secs = [],
    cur = null;
  for (var i = 0; i < lines.length; i++) {
    var hm = lines[i].match(/^## (.+)/);
    if (hm) {
      if (cur) secs.push(cur);
      cur = { title: hm[1].replace(/^[^\u4e00-\u9fa5A-Za-z0-9]+\s*/, "").trim(), lines: [] };
    } else if (cur) {
      cur.lines.push(lines[i]);
    }
  }
  if (cur) secs.push(cur);
  return secs;
}

function stripStep37SupplementBlocks(text) {
  return String(text || "")
    .replace(
      /<!-- 来源：重播热点校准 -->[\s\S]*?<!-- \/来源：重播热点校准 -->/g,
      "",
    )
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

function extractStep37SupplementBody(text) {
  var match = String(text || "").match(
    /<!-- 来源：重播热点校准 -->([\s\S]*?)<!-- \/来源：重播热点校准 -->/,
  );
  if (!match) return "";
  return String(match[1] || "")
    .replace(/^###\s*重播热点校准补充\s*/m, "")
    .replace(/^（以下内容由管线基于 heatmap 数据自动补充[^）]*）\s*/m, "")
    .trim();
}

function renderHighlightSection(raw) {
  var mainRaw = stripStep37SupplementBlocks(raw);
  var supplementBody = extractStep37SupplementBody(raw);
  var mainHtml = mainRaw ? renderTS(marked.parse(mainRaw)) : "";
  if (!supplementBody) return mainHtml;
  var supplementHtml = renderTS(marked.parse(supplementBody));
  return (
    mainHtml +
    '<div style="margin-top:16px;padding:14px 16px;border:1px dashed rgba(124,92,255,.32);border-radius:14px;background:rgba(124,92,255,.06)">' +
    '<div style="font-size:12px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:#7c5cff;margin-bottom:8px">热点校准补充</div>' +
    '<div style="font-size:13px;color:var(--muted);margin-bottom:10px">以下内容基于 heatmap 自动补充，非主编原文。</div>' +
    supplementHtml +
    "</div>"
  );
}

// ── Timestamp links ──
function renderTS(html) {
  html = html.replace(
    /\[(\d{1,3}:\d{2}(?::\d{2})?(?:\s*[-–]\s*\d{1,3}:\d{2}(?::\d{2})?)?)\]/g,
    '<span class="ts" onclick="seekTS(this)" data-ts="$1">[$1]</span>',
  );
  html = html.replace(
    /【(\d{1,3}:\d{2}(?::\d{2})?(?:\s*[-–]\s*\d{1,3}:\d{2}(?::\d{2})?)?)】/g,
    '<span class="ts" onclick="seekTS(this)" data-ts="$1">[$1]</span>',
  );
  html = html.replace(
    /(\d{1,3}:\d{2}(?::\d{2})?\s*[-–]\s*\d{1,3}:\d{2}(?::\d{2})?)/g,
    function (match, ts, offset, str) {
      var before = str.substring(Math.max(0, offset - 40), offset);
      if (before.indexOf('data-ts="') >= 0 || before.indexOf("seekTS") >= 0)
        return match;
      return (
        '<span class="ts" onclick="seekTS(this)" data-ts="' +
        ts +
        '">[' +
        ts +
        "]</span>"
      );
    },
  );
  return html;
}
function tsToSec(ts) {
  var parts = ts.split(/[-–]/)[0].trim().split(":").map(Number);
  if (parts.length === 3) return parts[0] * 3600 + parts[1] * 60 + parts[2];
  return parts[0] * 60 + (parts[1] || 0);
}
window.seekTS = function (el) {
  var sec = tsToSec(el.getAttribute("data-ts"));
  if (CUR && isTextVid(CUR.vid)) {
    toast("文本报告无视频，无法跳转");
    return;
  }
  safeSeek(sec);
};

// ── Data loading ──
async function loadList() {
  UI.loading = true;
  UI.lastError = "";
  UI.listReady = false;
  setLoading("加载报告清单…");
  renderList();

  // optional calibration data
  try {
    calData = await fetch(
      BASE + "/heatmap-calibration.json?_=" + Date.now(),
    ).then(function (r) {
      return r.ok ? r.json() : null;
    });
  } catch (e) {
    calData = null;
  }

  var calMap = {};
  if (Array.isArray(calData)) {
    for (var ci = 0; ci < calData.length; ci++) {
      var item = calData[ci];
      if (!item || !item.vid) continue;
      calMap[item.vid] = item;
    }
  }

  try {
    var mf = await fetch(BASE + "/manifest.json", { cache: "no-store" }).then(
      function (r) {
        if (!r.ok) throw new Error("HTTP " + r.status);
        return r.json();
      },
    );

    var vids = mf.videos || mf || [];

    LIST = vids.map(function (v) {
      return {
        vid: v.vid,
        titleEn: v.titleEn || v.title || v.vid,
        titleZh: v.titleZh || v.title_zh || "",
        channel: v.channel || "",
        duration: v.duration || 0,
        views: v.views || v.view_count || 0,
        likes: v.likes || v.like_count || 0,
        comments: v.comments || v.comment_count || 0,
        uploadDate: v.uploadDate || v.upload_date || "",
        dailyViews: v.dailyViews || v.daily_views || 0,
        score: v.score || (v.meta ? v.meta.score : "—") || "—",
        weighted: v.weighted,
        audience: v.audience || (v.meta ? v.meta.audience : "") || "",
        reportImprovementCount: getReportImprovementCount(v.meta, v.report_improvement_count != null ? v.report_improvement_count : (v.issues != null ? v.issues : null)),
        auditIssueCount: v.audit_issue_count != null ? toCount(v.audit_issue_count) : null,
        oneliner: v.oneliner || "",
        coverModel: v.coverModel || v.cover_model || "",
        coverGrade: v.coverGrade || v.cover_grade || "",
        caseLabel: v.case_label || "all_cases",
        scoreNumeric: v.score_numeric,
        riskLevel: v.risk_level || "medium",
        learningValue: v.learning_value || "medium",
        auditVerdictLabel: getAuditVerdictLabel(null, v.audit_verdict_label || "待判断"),
        cal: calMap[v.vid] || null,
        hitRate:
          calMap[v.vid] && Number.isFinite(calMap[v.vid].hit_rate)
            ? calMap[v.vid].hit_rate
            : null,
      };
    });

    var needBackfill = LIST.some(function (v) {
      return (
        (!v.oneliner && !v.score) ||
        (!v.titleZh && !v.channel)
      );
    });

    if (needBackfill) {
      setLoading("清单缺少摘要字段，正在补齐（首次较慢）…");
      await backfillListSummaries(LIST);
    }

    renderAudienceOptions(
      LIST.filter(function (v) {
        return !isTrashed(v.vid) && !isPurged(v.vid);
      }),
    );

    UI.listReady = true;
    UI.loading = false;
    UI.page = 1;
    UI.sortKey = UI.sortKey || "added";
    UI.sortDir = UI.sortDir || "desc";
    setLoading("已加载：" + LIST.length + " 个视频");
    renderList();

    checkUrl();
  } catch (e) {
    UI.loading = false;
    UI.lastError = e.message || String(e);
    UI.listReady = true;
    setLoading("加载失败");
    renderList();
  }
}

async function backfillListSummaries(list) {
  var concurrency = 4;
  var idx = 0;
  var done = 0;

  async function worker() {
    while (idx < list.length) {
      var i = idx++;
      var v = list[i];
      try {
        var ts = "?_=" + Date.now();
        var md = await fetch(BASE + "/" + v.vid + ".report.md" + ts).then(
          function (r) {
            return r.ok ? r.text() : "";
          },
        );
        if (md) {
          var rm = parseMeta(md);
          var auditVerdict = parseAuditVerdict(md);
          v.score =
            v.score && v.score !== "—" ? v.score : rm.score || v.score || "—";
          v.audience = v.audience || rm.audience || "";
          v.reportImprovementCount =
            v.reportImprovementCount == null
              ? getReportImprovementCount(rm, null)
              : v.reportImprovementCount;
          v.auditIssueCount =
            v.auditIssueCount == null
              ? getAuditIssueCount(auditVerdict, null)
              : v.auditIssueCount;
          v.auditVerdictLabel = getAuditVerdictLabel(auditVerdict, v.auditVerdictLabel);
          v.titleZh = v.titleZh || rm.title_zh || "";
          v.oneliner = v.oneliner || parseOneliner(md);
          v.coverGrade = v.coverGrade || parseCoverGrade(md);
        }
        var meta = await fetch(BASE + "/" + v.vid + ".meta.json" + ts).then(
          function (r) {
            return r.ok ? r.json() : {};
          },
        );
        v.titleEn = v.titleEn || meta.title || v.vid;
        v.titleZh = v.titleZh || meta.title_zh || "";
        v.channel = v.channel || meta.channel || "";
        v.duration = v.duration || meta.duration || 0;
        v.views = v.views || meta.view_count || 0;
        v.likes = v.likes || meta.like_count || 0;
        v.comments = v.comments || meta.comment_count || 0;
        v.uploadDate = v.uploadDate || meta.upload_date || "";
        var days = daysSince(v.uploadDate);
        v.dailyViews = v.views ? Math.round(v.views / days) : 0;
      } catch (_) {}

      done++;
      if (done % 3 === 0) {
        setLoading("补齐摘要：" + done + " / " + list.length);
        renderList();
      }
    }
  }

  var workers = [];
  for (var k = 0; k < concurrency; k++) workers.push(worker());
  await Promise.all(workers);
}

// ── Detail loading ──
async function openDetailByVid(vid, opts) {
  opts = opts || {};
  if (isTrashed(vid) || isPurged(vid)) {
    toast("该报告已删除，可在回收站恢复");
    return;
  }
  var v = LIST.find(function (x) {
    return x.vid === vid;
  });
  if (!v) {
    setLoading("报告未就绪，正在刷新列表…");
    scheduleListReload(600);
    return;
  }

  var cachedIndex = -1;
  var cached = null;
  for (var ci = 0; ci < ALL.length; ci++) {
    if (ALL[ci] && ALL[ci].vid === vid) {
      cachedIndex = ci;
      cached = ALL[ci];
      break;
    }
  }
  if (cached && cached.md && cached.stageResultsLoaded) {
    await showDetailObject(cached, !!opts.skipHistory);
    return;
  }

  try {
    var ts = "?_=" + Date.now();
    var md = await fetch(BASE + "/" + vid + ".report.md" + ts).then(
      function (r) {
        return r.ok ? r.text() : "";
      },
    );
    var meta = await fetch(BASE + "/" + vid + ".meta.json" + ts).then(
      function (r) {
        return r.ok ? r.json() : {};
      },
    );

    var subs = [];
    var subsEn = [];
    var subText = "";
    var subEnText = "";
    var sceneText = "";
    try {
      if (isTextVid(vid)) {
        sceneText = await fetch(BASE + "/" + vid + ".scene.txt" + ts).then(
          function (r) {
            return r.ok ? r.text() : "";
          },
        );
      }
    } catch (e) {}
    try {
      subText = await fetch(BASE + "/" + vid + ".zh.txt" + ts).then(
        function (r) {
          return r.ok ? r.text() : "";
        },
      );
      if (sceneText) subText = sceneText;
      subs = parseSubs(subText);
    } catch (e) {}
    try {
      subEnText = await fetch(BASE + "/" + vid + ".en.txt" + ts).then(
        function (r) {
          return r.ok ? r.text() : "";
        },
      );
      subsEn = parseSubs(subEnText);
    } catch (e) {}

    var rm = md ? parseMeta(md) : {};
    var auditVerdict = md ? parseAuditVerdict(md) : {};
    var metrics = null;
    try {
      var metricsRaw = await fetch(
        BASE + "/" + vid + ".pipeline_metrics.json" + ts,
      ).then(function (r) {
        return r.ok ? r.json() : null;
      });
      metrics = normalizePipelineMetrics(metricsRaw);
    } catch (e) {}

    var stageResults = {};
    var stageFiles = [
      "step1_story",
      "step1_data",
      "step1_cover",
      "step1_ops",
      "step3",
      "step3_5",
      "step3_retry",
      "step3_5_retry",
    ];
    await Promise.all(
      stageFiles.map(async function (stageKey) {
        try {
          var text = await fetch(
            BASE + "/" + vid + "." + stageKey + ".md" + ts,
          ).then(function (r) {
            return r.ok ? r.text() : "";
          });
          if (text) stageResults[stageKey] = text;
        } catch (e) {}
      }),
    );

    var days = daysSince(meta.upload_date);
    var dv = meta.view_count ? Math.round(meta.view_count / days) : 0;

    // calibration
    var cal = null;
    if (calData) {
      for (var i = 0; i < calData.length; i++) {
        if (calData[i].vid === vid) {
          cal = calData[i];
          break;
        }
      }
    }

    var full = {
      vid: vid,
      md: md,
      meta: meta,
      rm: rm,
      metrics: metrics,
      stageResults: stageResults,
      stageResultsLoaded: true,
      subs: subs,
      subsEn: subsEn,
      subText: subText,
      subEnText: subEnText,
      sceneText: sceneText,
      subLang: "zh",
      cal: cal,
      oneliner: parseOneliner(md || ""),
      titleEn: meta.title || vid,
      titleZh: meta.title_zh || rm.title_zh || "",
      channel: meta.channel || "",
      duration: meta.duration || 0,
      views: meta.view_count || 0,
      likes: meta.like_count || 0,
      comments: meta.comment_count || 0,
      uploadDate: meta.upload_date || "",
      dailyViews: dv,
      score: v.score || rm.score || "—",
      audience: rm.audience || "",
      reportImprovementCount: getReportImprovementCount(rm, v.reportImprovementCount),
      auditIssueCount: getAuditIssueCount(auditVerdict, v.auditIssueCount),
      auditVerdictLabel: getAuditVerdictLabel(auditVerdict, v.auditVerdictLabel),
      auditVerdict: auditVerdict,
      heatmap: meta.heatmap || [],
      coverModel: v.coverModel || "",
      coverGrade: v.coverGrade || parseCoverGrade(md || ""),
    };

    if (cachedIndex >= 0) ALL[cachedIndex] = full;
    else ALL.push(full);
    await showDetailObject(full, !!opts.skipHistory);
  } catch (e2) {
    toast("加载详情失败：" + (e2.message || e2), "error");
  }
}

function stopDetailPlayback() {
  stopSubSync();
  if (!player) return;

  try {
    if (typeof player.pauseVideo === "function") player.pauseVideo();
    if (typeof player.stopVideo === "function") player.stopVideo();
  } catch (_) {}

  try {
    if (typeof player.destroy === "function") player.destroy();
  } catch (_) {}

  player = null;
}

function showList(skipHistory) {
  stopDetailPlayback();
  CUR = null;
  STAGE_RESULTS_UI.items = [];
  STAGE_RESULTS_UI.activeKey = "";
  closeStageResultsModal();
  var pageDetail = $("pageDetail");
  var pageList = $("pageList");
  if (pageDetail) {
    pageDetail.style.display = "";
    setHiddenState(pageDetail, true);
  }
  if (pageList) {
    pageList.style.display = "";
    setHiddenState(pageList, false);
  }
  if (skipHistory) return;
  setTaskHistoryState(TASKS.detailTaskId || "", "", false);
}
window.showList = showList;

async function showDetailObject(v, skipHistory) {
  CUR = v;
  STAGE_RESULTS_UI.items = [];
  STAGE_RESULTS_UI.activeKey = "";
  var pageList = $("pageList");
  var pageDetail = $("pageDetail");
  if (pageList) {
    pageList.style.display = "";
    setHiddenState(pageList, true);
  }
  if (pageDetail) {
    pageDetail.style.display = "";
    setHiddenState(pageDetail, false);
  }
  window.scrollTo(0, 0);
  if (!skipHistory) setTaskHistoryState(TASKS.detailTaskId || "", v.vid, false);

  renderKpis(v);
  renderVideoPanel(v);
  renderReportPanel(v);

  if (!isTextVid(v.vid)) {
    await ytReady;
    initPlayer(v.vid);
  }
}

function renderKpis(v) {
  var row = $("kpiRow");
  if (!row) return;

  function kpi(title, valueHtml, subHtml, cardCls, valueCls) {
    return (
      '<div class="kpi ' +
      (cardCls || "") +
      '">' +
      '<div class="k">' +
      esc(title) +
      "</div>" +
      '<div class="v ' +
      (valueCls || "") +
      '">' +
      (valueHtml || "—") +
      "</div>" +
      '<div class="s">' + (subHtml || "") + "</div>" +
      "</div>"
    );
  }

  var score = v.score || "—";
  var scoreGradeText = scoreGrade(score);
  var scoreSemantic = scoreSemanticLabel(score) || "待判断";
  var coverGradeText = scoreGrade(v.coverGrade || "—");
  var views = v.views || 0;
  var daily = v.dailyViews || 0;
  var improvementCount = toCount(v.reportImprovementCount);
  var step35Programmatic = isProgrammaticStep35(v);
  var auditIssueCount = getDisplayedAuditIssueCount(v);
  var riskCount = improvementCount + auditIssueCount;
  var audienceParts = splitAudience(v.audience || "");
  var audiencePrimary = audienceParts.slice(0, 1).join("") || "—";
  var audienceSecondary =
    audienceParts.slice(1).join(" / ") || "结合详情章节继续判断";

  row.innerHTML =
    kpi(
      "评分总览",
      '<span class="kpi-pair"><span class="kpi-pair-col"><span class="kpi-pair-label">综合</span><span class="kpi-pair-value ' + scoreClass(score) + '">' + esc(scoreGradeText) + '</span></span><span class="kpi-pair-col"><span class="kpi-pair-label">封面</span><span class="kpi-pair-value ' + scoreClass(v.coverGrade || "—") + '">' + esc(coverGradeText) + '</span></span></span>',
      esc(scoreSemantic) + ' · 封面单独判断',
      "kpi-score-overview",
      ""
    ) +
    kpi(
      "流量体量",
      '<span class="kpi-pair"><span class="kpi-pair-col"><span class="kpi-pair-label">总播放</span><span class="kpi-pair-value">' + esc(fmtN(views)) + '</span></span><span class="kpi-pair-col"><span class="kpi-pair-label">日均</span><span class="kpi-pair-value">' + esc(fmtN(daily)) + '</span></span></span>',
      '整体规模 · 最近表现',
      "kpi-traffic",
      "kpi-number-compact"
    ) +
    kpi(
      "目标受众",
      '<span class="kpi-audience-compact"><span class="kpi-audience-main">' + esc(audiencePrimary) + '</span><span class="kpi-audience-sub">' + esc(audienceSecondary) + '</span></span>',
      "",
      "kpi-audience",
      ""
    ) +
    kpi(
      "待关注项",
      '<span class="kpi-risk-compact"><span class="kpi-risk-total">' + esc(String(riskCount)) + '</span><span class="kpi-risk-breakdown"><span>改进 ' + esc(String(improvementCount)) + '</span>' + (step35Programmatic ? '<span>Step3.5 程序修正</span>' : '<span>自审 ' + esc(String(auditIssueCount)) + '</span>') + '</span></span>',
      "",
      "kpi-risk",
      ""
    );
}

function renderVideoPanel(v) {
  var el = $("videoPanel");
  if (!el) return;
  subLastIdx = -1;
  var isText = isTextVid(v.vid);
  var hasHeatmap = !isText && !!(v.heatmap && v.heatmap.length);
  var hitRate = resolveHitRate(v);
  var f1 = v && v.cal && Number.isFinite(v.cal.f1) ? v.cal.f1 : null;
  var coverRate =
    v && v.cal && Number.isFinite(v.cal.coverage) ? v.cal.coverage : null;
  var segCount =
    v && v.cal && Array.isArray(v.cal.hits) ? v.cal.hits.length : null;
  el.classList.toggle("has-heatmap", hasHeatmap);

  function coverageMetric(label, valueText, descText) {
    return '<span class="coverage-mini-item"><span class="coverage-mini-label">' +
      esc(label) +
      '</span><span class="coverage-mini-value">' +
      esc(valueText) +
      '</span><span class="coverage-help" tabindex="0" role="button" data-tooltip="' + esc(descText) + '" aria-label="查看' + esc(label) + '说明">?</span></span>';
  }

  var html = "";
  if (isText) {
    var meta = getReportMeta(v.vid) || {};
    html +=
      '<div class="vp-wrap vp-text">' +
      '<div class="text-card">' +
      '<div class="text-title">文本分析</div>' +
      '<div class="text-row"><span class="label">标题</span><span class="value">' +
      esc(v.titleZh || v.titleEn || v.vid) +
      "</span></div>" +
      '<div class="text-row"><span class="label">来源</span><span class="value">' +
      esc(v.channel || "文本输入") +
      "</span></div>" +
      '<div class="text-row"><span class="label">字数</span><span class="value">' +
      esc(String(meta.text_length || "—")) +
      "</span></div>" +
      '<div class="text-row"><span class="label">提交人</span><span class="value">' +
      esc(meta.created_by || "—") +
      "</span></div>" +
      '<div class="text-row"><span class="label">提交时间</span><span class="value">' +
      esc(fmtDt(meta.submitted_at || "")) +
      "</span></div>" +
      '<div class="text-row"><span class="label">模式</span><span class="value">纯文本分析（无视频播放）</span></div>' +
      "</div>" +
      "</div>";
  } else {
    html +=
      '<div class="vp-wrap"><div id="ytPlayerWrap"><div id="ytPlayer"></div></div></div>';

    if (hasHeatmap) {
      html +=
        '<div class="hm-bar">' +
        '<div class="hm-canvas-wrap">' +
        '<canvas id="hmCanvas" height="34"></canvas>' +
        '<div class="hm-playhead" id="hmPlayhead"></div>' +
        '<div class="hm-highlights" id="hmHighlights"></div>' +
        '<div class="hm-cross" id="hmCross"></div>' +
        '<div class="hm-cross-label" id="hmCrossLabel"></div>' +
        "</div>" +
        '<div class="hm-ticks" id="hmTicks"></div>' +
        '<div class="hm-legend">' +
        '<span class="hm-legend-item"><i class="hm-legend-swatch heat-low"></i>低热</span>' +
        '<span class="hm-legend-item"><i class="hm-legend-swatch heat-high"></i>高热</span>' +
        '<span class="hm-legend-item"><i class="hm-legend-swatch heat-highlight"></i>精彩段落</span>' +
        "</div>" +
        '<div class="coverage-mini-row">' +
        coverageMetric("覆盖率", coverRate == null ? "—" : Math.round(coverRate * 100) + "%", "精彩段落覆盖率：命中的精彩片段占全部标注精彩片段的比例。越高说明报告挑出的高光越覆盖真实高热区。") +
        coverageMetric("命中率", hitRate == null ? "—" : Math.round(hitRate * 100) + "%", "命中率：报告标出的精彩片段里，有多少真正落在热力图高热区域附近。越高越准。") +
        coverageMetric("F1", f1 == null ? "—" : Math.round(f1 * 100) + "%", "F1：综合覆盖率和命中率后的平衡分。适合用来整体看“抓得全不全、抓得准不准”。") +
        coverageMetric("命中段数", segCount == null ? "—" : segCount + " 段", "命中段数：当前报告命中的精彩片段数量。用于辅助理解上面三个比例指标，不单独代表质量。") +
        "</div>" +
        "</div>";
    }
  }

  var hasEn = v.subsEn && v.subsEn.length > 0;

  html +=
    '<div class="sub-section">' +
    '<div class="sub-label">' +
    '<span class="sub-lang-tabs">' +
    '<button class="sub-lang-btn active" id="subLangZh" onclick="switchSubLang(\'zh\')" type="button">中文</button>' +
    (hasEn
      ? '<button class="sub-lang-btn" id="subLangEn" onclick="switchSubLang(\'en\')" type="button">原文</button>'
      : "") +
    "</span>" +
    '<span class="sub-count" id="subCountLabel">' +
    (v.subs ? v.subs.length : 0) +
    " 行</span>" +
    '<div class="spacer"></div>' +
    '<button class="sub-copy-btn" id="copyZhBtn" onclick="copySubsByLang(\'zh\')" type="button">复制中文</button>' +
    (hasEn
      ? '<button class="sub-copy-btn" id="copyEnBtn" onclick="copySubsByLang(\'en\')" type="button">复制原文</button>'
      : "") +
    '<button class="sub-scroll-toggle" id="subScrollToggle" onclick="toggleSubScroll()" title="自动滚动" type="button">自动滚动</button>' +
    "</div>" +
    '<div class="sub-panel" id="subPanel">' +
    renderSubLines(v.subs, v) +
    "</div></div>";

  el.innerHTML = html;

  if (hasHeatmap) {
    setTimeout(function () {
      initHeatmap(v);
      drawHighlightsOnHeatmap(v);
      bindCoverageTooltips(el);
    }, 50);
  } else {
    hideCoverageTooltip();
  }
}

function renderSubLines(subs, v) {
  if (v && isTextVid(v.vid)) {
    var raw = v.subLang === "en" ? v.subEnText : v.subText;
    return renderRawText(raw || "", v);
  }
  if (!subs || !subs.length) return '<div class="empty">暂无字幕</div>';

  var ranges = [];
  if (v && v.md) {
    var hl = extractHighlightFromMd(v.md);
    ranges = hl.ranges || [];
  }

  var html = "";
  for (var i = 0; i < subs.length; i++) {
    var s = subs[i];
    var sec = Number(s.sec || 0);
    var mm = Math.floor(sec / 60),
      ss = Math.floor(sec % 60);

    var nextSec = i + 1 < subs.length ? Number(subs[i + 1].sec || 0) : sec + 5;
    var hit = false;
    for (var ri = 0; ri < ranges.length; ri++) {
      if (sec < ranges[ri].end && nextSec > ranges[ri].start) {
        hit = true;
        break;
      }
    }

    html +=
      '<div class="sub-line' +
      (hit ? " sub-highlight" : "") +
      '" data-sec="' +
      sec +
      '" onclick="seekSub(' +
      sec +
      ')">' +
      '<span class="sub-ts">[' +
      String(mm).padStart(2, "0") +
      ":" +
      String(ss).padStart(2, "0") +
      "]</span>" +
      '<span class="sub-text">' +
      esc(s.text || "") +
      "</span>" +
      "</div>";
  }
  return html;
}

function normalizeLineText(text) {
  return String(text || "")
    .replace(/\[[^\]]+\]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

function parseClockToSec(clock) {
  if (!clock) return null;
  var parts = String(clock)
    .trim()
    .split(":")
    .map(function (p) {
      return Number(p);
    });
  if (
    parts.length === 2 &&
    Number.isFinite(parts[0]) &&
    Number.isFinite(parts[1])
  ) {
    return parts[0] * 60 + parts[1];
  }
  if (
    parts.length === 3 &&
    Number.isFinite(parts[0]) &&
    Number.isFinite(parts[1]) &&
    Number.isFinite(parts[2])
  ) {
    return parts[0] * 3600 + parts[1] * 60 + parts[2];
  }
  return null;
}

function extractHighlightFromMd(md) {
  var key = stripStep37SupplementBlocks(String(md || ""));
  if (!key) return { ranges: [], sceneRanges: [], keywords: [] };
  if (highlightCache[key]) return highlightCache[key];

  var secs = parseSections(key);
  var result = { ranges: [], sceneRanges: [], keywords: [] };
  var keywordSet = {};

  function addKeyword(token) {
    var k = String(token || "")
      .replace(/^[\s\-•*|]+|[\s\-•*|]+$/g, "")
      .replace(/[“”"'‘’`]/g, "")
      .replace(/[：:]/g, "")
      .trim();
    if (k.length < 2) return;
    if (/^\d+$/.test(k)) return;
    if (
      /^(时间|情绪|亮点评分|评分|观众反应原因|补充说明|其他信息|场景|模式|复用法)$/.test(
        k,
      )
    )
      return;
    if (/^(紧张|惊讶|惊吓|爆笑|搞笑|感动|刺激|好奇|爽|震惊|反转|反杀)$/.test(k))
      return;
    keywordSet[k] = 1;
  }

  function addSceneRange(start, end) {
    if (!Number.isFinite(start) || !Number.isFinite(end)) return;
    if (end < start) return;
    result.sceneRanges.push({ start: start, end: end });
  }

  for (var i = 0; i < secs.length; i++) {
    var info = classifySec(secs[i].title);
    if (info.type !== "highlights") continue;

    for (var j = 0; j < secs[i].lines.length; j++) {
      var line = String(secs[i].lines[j] || "").trim();
      if (!line) continue;

      var rangeRe =
        /(\d{1,3}:\d{2}(?::\d{2})?)\s*[-–—~～]\s*(\d{1,3}:\d{2}(?::\d{2})?)/g;
      var rm;
      while ((rm = rangeRe.exec(line)) !== null) {
        var start = parseClockToSec(rm[1]);
        var end = parseClockToSec(rm[2]);
        if (start != null && end != null && end > start) {
          result.ranges.push({ start: start, end: end });
        }
      }

      var sceneRangeRe = /\[S(\d{2})(?:\s*[-–—~～]\s*S?(\d{2}))?\]/gi;
      var sm;
      while ((sm = sceneRangeRe.exec(line)) !== null) {
        var ss = parseInt(sm[1], 10);
        var se = parseInt(sm[2] || sm[1], 10);
        addSceneRange(ss, se);
      }

      var cleaned = line
        .replace(/\[[^\]]+\]/g, " ")
        .replace(
          /\d{1,3}:\d{2}(?::\d{2})?\s*[-–—~～]\s*\d{1,3}:\d{2}(?::\d{2})?/g,
          " ",
        )
        .replace(/\d+\s*\/\s*100/g, " ")
        .replace(/\b\d{2,3}\b/g, " ")
        .replace(/[()（）]/g, " ")
        .replace(/[，,。！？!?.、；;：:\/]/g, " ")
        .replace(/\s+/g, " ")
        .trim();
      if (!cleaned) continue;

      var words = cleaned.split(" ");
      for (var w = 0; w < words.length; w++) {
        addKeyword(words[w]);
      }

      var phraseMatches = cleaned.match(/[\u4e00-\u9fa5]{2,}/g) || [];
      for (var p = 0; p < phraseMatches.length; p++) {
        var phrase = phraseMatches[p];
        if (phrase.length >= 2 && phrase.length <= 12) addKeyword(phrase);
      }
    }
  }

  result.keywords = Object.keys(keywordSet)
    .sort(function (a, b) {
      return b.length - a.length;
    })
    .slice(0, 32);
  highlightCache[key] = result;
  return result;
}

function splitTextParagraphs(raw) {
  return String(raw || "")
    .replace(/\r\n/g, "\n")
    .split(/\n\s*\n+/)
    .map(function (part) {
      return String(part || "").trim();
    })
    .filter(function (part) {
      return !!part;
    });
}

function renderRawText(raw, v) {
  if (!raw) return '<div class="empty">暂无文本</div>';
  var highlight = extractHighlightFromMd(v && v.md ? v.md : "");
  var ranges = highlight.ranges || [];
  var sceneRanges = highlight.sceneRanges || [];
  var keywords = highlight.keywords || [];
  var parts = splitTextParagraphs(raw);
  var html = '<div class="sub-raw">';

  var paraTimeRangeRe =
    /(\d{1,3}:\d{2}(?::\d{2})?)\s*[-–—~～]\s*(\d{1,3}:\d{2}(?::\d{2})?)/;
  var paraTimePointRe = /(\d{1,3}:\d{2}(?::\d{2})?)/;
  var paraSceneRe = /^\[S(\d{2})\]/i;

  var currentSceneNo = -1;

  for (var i = 0; i < parts.length; i++) {
    var text = (parts[i] || "").trim();
    if (!text) continue;

    var hitByScene = false;
    var hitByTime = false;
    var hitByKeyword = false;
    var norm = normalizeLineText(text);

    var sceneMatch = text.match(paraSceneRe);
    if (sceneMatch) {
      currentSceneNo = parseInt(sceneMatch[1], 10);
    }

    if (sceneRanges.length && currentSceneNo >= 0) {
      for (var si = 0; si < sceneRanges.length; si++) {
        if (
          currentSceneNo >= sceneRanges[si].start &&
          currentSceneNo <= sceneRanges[si].end
        ) {
          hitByScene = true;
          break;
        }
      }
    }

    if (!hitByScene && ranges.length) {
      var r = text.match(paraTimeRangeRe);
      if (r) {
        var ps = parseClockToSec(r[1]);
        var pe = parseClockToSec(r[2]);
        if (ps != null && pe != null) {
          for (var ri = 0; ri < ranges.length; ri++) {
            if (ps < ranges[ri].end && pe > ranges[ri].start) {
              hitByTime = true;
              break;
            }
          }
        }
      } else {
        var p = text.match(paraTimePointRe);
        if (p) {
          var sec = parseClockToSec(p[1]);
          if (sec != null) {
            for (var rj = 0; rj < ranges.length; rj++) {
              if (sec >= ranges[rj].start && sec <= ranges[rj].end) {
                hitByTime = true;
                break;
              }
            }
          }
        }
      }
    }

    if (!hitByScene && !hitByTime && keywords.length && norm) {
      for (var k = 0; k < keywords.length; k++) {
        if (norm.indexOf(keywords[k]) >= 0) {
          hitByKeyword = true;
          break;
        }
      }
    }

    var cls = "sub-para";
    if (hitByScene || hitByTime || hitByKeyword) cls += " sub-para-highlight";
    if (hitByScene) cls += " by-scene";
    else if (hitByTime) cls += " by-time";
    else if (hitByKeyword) cls += " by-keyword";

    html += '<p class="' + cls + '">' + esc(text) + "</p>";
  }
  html += "</div>";
  return html;
}

function ensureCoverageTooltipEl() {
  if (COVERAGE_TOOLTIP_UI.el && document.body.contains(COVERAGE_TOOLTIP_UI.el)) {
    return COVERAGE_TOOLTIP_UI.el;
  }
  var el = document.createElement("div");
  el.className = "coverage-tooltip-floating";
  el.setAttribute("aria-hidden", "true");
  document.body.appendChild(el);
  COVERAGE_TOOLTIP_UI.el = el;
  return el;
}

function hideCoverageTooltip() {
  var el = COVERAGE_TOOLTIP_UI.el;
  if (!el) return;
  el.classList.remove("show");
  el.setAttribute("aria-hidden", "true");
  COVERAGE_TOOLTIP_UI.activeAnchor = null;
}

function positionCoverageTooltip(anchor) {
  if (!anchor) return;
  var el = ensureCoverageTooltipEl();
  var text = anchor.getAttribute("data-tooltip") || "";
  if (!text) {
    hideCoverageTooltip();
    return;
  }
  el.textContent = text;
  el.classList.add("show");
  el.setAttribute("aria-hidden", "false");
  var rect = anchor.getBoundingClientRect();
  var tipRect = el.getBoundingClientRect();
  var margin = 12;
  var left = rect.left + rect.width / 2 - tipRect.width / 2;
  left = Math.max(margin, Math.min(left, window.innerWidth - tipRect.width - margin));
  var top = rect.top - tipRect.height - 12;
  var placeBelow = false;
  if (top < margin) {
    top = rect.bottom + 12;
    placeBelow = true;
  }
  el.style.left = left + "px";
  el.style.top = top + "px";
  el.classList.toggle("is-below", placeBelow);
  COVERAGE_TOOLTIP_UI.activeAnchor = anchor;
}

function bindCoverageTooltips(root) {
  var scope = root || document;
  var items = scope.querySelectorAll(".coverage-help[data-tooltip]");
  for (var i = 0; i < items.length; i++) {
    var node = items[i];
    if (node.dataset.tooltipBound === "1") continue;
    node.dataset.tooltipBound = "1";
    node.addEventListener("mouseenter", function () {
      positionCoverageTooltip(this);
    });
    node.addEventListener("focus", function () {
      positionCoverageTooltip(this);
    });
    node.addEventListener("mouseleave", function () {
      if (COVERAGE_TOOLTIP_UI.activeAnchor === this) hideCoverageTooltip();
    });
    node.addEventListener("blur", function () {
      if (COVERAGE_TOOLTIP_UI.activeAnchor === this) hideCoverageTooltip();
    });
  }
}

function formatSubTs(sec) {
  var total = Math.max(0, Number(sec) || 0);
  var mm = Math.floor(total / 60);
  var ss = Math.floor(total % 60);
  return String(mm).padStart(2, "0") + ":" + String(ss).padStart(2, "0");
}

function subsToPlainText(subs) {
  var lines = [];
  for (var i = 0; i < subs.length; i++) {
    var s = subs[i] || {};
    lines.push("[" + formatSubTs(s.sec) + "] " + (s.text || ""));
  }
  return lines.join("\n").trim();
}

window.copySubsByLang = function (lang) {
  if (!CUR) {
    toast("暂无字幕可复制");
    return;
  }
  var target = lang === "en" ? "en" : "zh";
  var subs = target === "en" ? CUR.subsEn || [] : CUR.subs || [];
  if (!subs.length) {
    if (isTextVid(CUR.vid)) {
      var raw = target === "en" ? CUR.subEnText || "" : CUR.subText || "";
      if (!raw) {
        toast(target === "en" ? "原文文本为空" : "中文文本为空");
        return;
      }
    } else {
      toast(target === "en" ? "原文字幕为空" : "中文字幕为空");
      return;
    }
  }

  var title = CUR.titleZh || CUR.titleEn || CUR.vid || "";
  var label = target === "en" ? "原文字幕" : "中文字幕";
  var body = "";
  if (isTextVid(CUR.vid)) {
    body = target === "en" ? CUR.subEnText || "" : CUR.subText || "";
  } else {
    body = subsToPlainText(subs);
  }
  var text = (title ? "【" + title + "】\n" : "") + label + "\n\n" + body;

  // 支持一键复制整段字幕（中文/原文分别复制）
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard
      .writeText(text)
      .then(function () {
        toast("已复制" + label);
      })
      .catch(function () {
        toast("复制失败", "error");
      });
    return;
  }

  var ta = document.createElement("textarea");
  ta.value = text;
  ta.style.position = "fixed";
  ta.style.left = "-9999px";
  document.body.appendChild(ta);
  ta.focus();
  ta.select();
  try {
    document.execCommand("copy");
    toast("已复制" + label);
  } catch (_) {
    toast("复制失败", "error");
  }
  document.body.removeChild(ta);
};

window.seekSub = function (sec) {
  if (CUR && isTextVid(CUR.vid)) {
    toast("文本报告无视频，无法跳转");
    return;
  }
  safeSeek(sec);
};

window.switchSubLang = function (lang) {
  if (!CUR) return;
  CUR.subLang = lang === "en" ? "en" : "zh";
  var subs = CUR.subLang === "en" ? CUR.subsEn || [] : CUR.subs || [];
  subLastIdx = -1;
  var panel = $("subPanel");
  if (panel) {
    panel.scrollTop = 0;
    panel.innerHTML = renderSubLines(subs, CUR);
  }
  var countLabel = $("subCountLabel");
  if (countLabel) {
    if (isTextVid(CUR.vid)) {
      var raw = CUR.subLang === "en" ? CUR.subEnText : CUR.subText;
      var paraCount = splitTextParagraphs(raw).length;
      countLabel.textContent = paraCount + " 段";
    } else {
      countLabel.textContent = subs.length + " 行";
    }
  }

  var zhBtn = $("subLangZh");
  var enBtn = $("subLangEn");
  if (zhBtn) zhBtn.classList.toggle("active", CUR.subLang === "zh");
  if (enBtn) enBtn.classList.toggle("active", CUR.subLang === "en");

  if (player && player.getCurrentTime)
    updateSubHighlight(player.getCurrentTime());
};

window.toggleSubScroll = function () {
  subAutoScroll = !subAutoScroll;
  var btn = $("subScrollToggle");
  if (btn) {
    btn.textContent = subAutoScroll ? "自动滚动" : "手动滚动";
    btn.classList.toggle("off", !subAutoScroll);
  }
};

function updateSubHighlight(t) {
  var panel = $("subPanel");
  if (!panel || !CUR) return;

  var subs = CUR.subLang === "en" ? CUR.subsEn || [] : CUR.subs || [];
  if (!subs.length) return;

  var lines = panel.querySelectorAll(".sub-line");
  if (!lines || !lines.length) return;

  // 用字幕数据做二分定位，找到当前时间对应的字幕行
  var lo = 0;
  var hi = subs.length - 1;
  var activeIdx = 0;
  while (lo <= hi) {
    var mid = (lo + hi) >> 1;
    var midSec = Number(subs[mid] && subs[mid].sec) || 0;
    if (midSec <= t) {
      activeIdx = mid;
      lo = mid + 1;
    } else {
      hi = mid - 1;
    }
  }

  if (subLastIdx !== activeIdx) {
    if (subLastIdx >= 0 && lines[subLastIdx])
      lines[subLastIdx].classList.remove("sub-active");
    if (activeIdx >= 0 && lines[activeIdx])
      lines[activeIdx].classList.add("sub-active");
    subLastIdx = activeIdx;
  }

  // 精确滚动：基于面板与行的真实几何位置计算滚动偏移
  if (subAutoScroll && activeIdx >= 0 && lines[activeIdx]) {
    var activeLine = lines[activeIdx];
    var panelHeight = panel.clientHeight;
    var panelRect = panel.getBoundingClientRect();
    var lineRect = activeLine.getBoundingClientRect();

    var deltaTop = lineRect.top - panelRect.top;
    var lineCenter = deltaTop + lineRect.height / 2;
    var targetScroll = panel.scrollTop + lineCenter - panelHeight / 2;
    var maxScroll = Math.max(0, panel.scrollHeight - panelHeight);
    targetScroll = Math.max(0, Math.min(targetScroll, maxScroll));
    panel.scrollTop = targetScroll;
  }
}

function updatePlayhead(t) {
  var ph = $("hmPlayhead");
  if (!ph || !CUR || !CUR.duration) return;
  var pct = Math.min(100, (t / CUR.duration) * 100);
  ph.style.left = pct + "%";
  ph.style.display = "block";
}

function startSubSync() {
  stopSubSync();
  subTimer = setInterval(function () {
    if (!player || !player.getCurrentTime || !CUR) return;
    var t = player.getCurrentTime();
    updateSubHighlight(t);
    updatePlayhead(t);
  }, 280);
}
function stopSubSync() {
  if (subTimer) {
    clearInterval(subTimer);
    subTimer = null;
  }
}

// ── Heatmap highlight parsing ──
function parseHighlightRanges(v) {
  if (!v.md || !v.duration) return [];
  var secs = parseSections(stripStep37SupplementBlocks(v.md));
  var ranges = [];
  for (var i = 0; i < secs.length; i++) {
    var info = classifySec(secs[i].title);
    if (info.type !== "highlights") continue;
    var text = secs[i].lines.join("\n");
    var re =
      /(\d{1,3}):(\d{2})(?::(\d{2}))?[\s]*[-–—~～][\s]*(\d{1,3}):(\d{2})(?::(\d{2}))?/g;
    var m;
    while ((m = re.exec(text)) !== null) {
      var startSec = m[3]
        ? parseInt(m[1]) * 3600 + parseInt(m[2]) * 60 + parseInt(m[3])
        : parseInt(m[1]) * 60 + parseInt(m[2]);
      var endSec = m[6]
        ? parseInt(m[4]) * 3600 + parseInt(m[5]) * 60 + parseInt(m[6])
        : parseInt(m[4]) * 60 + parseInt(m[5]);
      if (endSec > startSec) ranges.push({ start: startSec, end: endSec });
    }
  }
  return ranges;
}

function drawHighlightsOnHeatmap(v) {
  var container = document.getElementById("hmHighlights");
  if (!container || !v.duration) return;
  container.innerHTML = "";
  var ranges = parseHighlightRanges(v);
  for (var i = 0; i < ranges.length; i++) {
    var r = ranges[i];
    var leftPct = (r.start / v.duration) * 100;
    var widthPct = ((r.end - r.start) / v.duration) * 100;
    var marker = document.createElement("div");

    // 用显著描边 + 轻底色表达“精彩段落区间”，与热度柱颜色解耦。
    marker.className = "hm-highlight-mark";
    marker.style.left = leftPct + "%";
    marker.style.width = Math.max(widthPct, 0.5) + "%";
    marker.title =
      "精彩段落 " + formatSubTs(r.start) + " - " + formatSubTs(r.end);
    marker.onclick = (function (sec) {
      return function () {
        safeSeek(sec);
      };
    })(r.start);
    container.appendChild(marker);
  }
}

function pickTimeTickInterval(durationSec, width) {
  var dur = Number(durationSec || 0);
  var availableWidth = Number(width || 0);
  if (!Number.isFinite(dur) || dur <= 0) return 30;
  if (!Number.isFinite(availableWidth) || availableWidth <= 0) availableWidth = 320;

  var maxTickCount = Math.max(2, Math.floor(availableWidth / 72));
  var intervals = [15, 20, 30, 45, 60, 90, 120, 180, 300, 600, 900];
  for (var i = 0; i < intervals.length; i++) {
    if (Math.ceil(dur / intervals[i]) + 1 <= maxTickCount) return intervals[i];
  }
  return intervals[intervals.length - 1];
}

function formatTickClock(sec) {
  var total = Math.max(0, Math.round(Number(sec || 0)));
  var hh = Math.floor(total / 3600);
  var mm = Math.floor((total % 3600) / 60);
  var ss = total % 60;
  if (hh > 0) return hh + ":" + String(mm).padStart(2, "0") + ":" + String(ss).padStart(2, "0");
  return mm + ":" + String(ss).padStart(2, "0");
}

function hideOverlappingTimeTicks(el) {
  if (!el) return;
  var ticks = Array.prototype.slice.call(el.querySelectorAll(".hm-tick"));
  if (!ticks.length) return;

  ticks.forEach(function (tick) {
    tick.classList.remove("is-hidden");
  });

  var prevVisible = null;
  var gap = 8;
  for (var i = 0; i < ticks.length; i++) {
    var tick = ticks[i];
    var rect = tick.getBoundingClientRect();
    if (!prevVisible) {
      prevVisible = tick;
      continue;
    }
    var prevRect = prevVisible.getBoundingClientRect();
    if (rect.left < prevRect.right + gap) {
      if (tick.classList.contains("is-end") && !prevVisible.classList.contains("is-start")) {
        prevVisible.classList.add("is-hidden");
        prevVisible = tick;
      } else if (!tick.classList.contains("is-start") && !tick.classList.contains("is-end")) {
        tick.classList.add("is-hidden");
      } else {
        prevVisible = tick;
      }
    } else {
      prevVisible = tick;
    }
  }
}

function renderTimeTicks(v) {
  var el = document.getElementById("hmTicks");
  if (!el || !v.duration) return;

  var dur = Number(v.duration || 0);
  if (!Number.isFinite(dur) || dur <= 0) {
    el.innerHTML = "";
    return;
  }

  var width = el.clientWidth || (hmCanvas && hmCanvas.getBoundingClientRect().width) || 0;
  var interval = pickTimeTickInterval(dur, width);
  var ticks = [];
  for (var t = 0; t < dur; t += interval) ticks.push(t);
  if (!ticks.length || ticks[0] !== 0) ticks.unshift(0);
  if (ticks[ticks.length - 1] !== dur) ticks.push(dur);

  el.innerHTML = ticks
    .map(function (tick, index) {
      var cls = "hm-tick";
      if (index === 0) cls += " is-start";
      else if (index === ticks.length - 1) cls += " is-end";
      return (
        '<span class="' + cls + '" style="left:' + (tick / dur) * 100 + '%">' +
        formatTickClock(tick) +
        "</span>"
      );
    })
    .join("");

  hideOverlappingTimeTicks(el);
}

function initHeatmap(v) {
  var canvas = document.getElementById("hmCanvas");
  if (!canvas) return;
  hmCanvas = canvas;
  hmCtx = canvas.getContext("2d");

  var dpr = window.devicePixelRatio || 1;
  var rect = canvas.parentElement.getBoundingClientRect();
  canvas.width = rect.width * dpr;
  canvas.height = 34 * dpr;
  hmCtx.setTransform(dpr, 0, 0, dpr, 0, 0);

  drawHeatmap(v);
  renderTimeTicks(v);

  var cross = document.getElementById("hmCross");
  var crossLabel = document.getElementById("hmCrossLabel");

  canvas.onclick = function (e) {
    var r = canvas.getBoundingClientRect();
    var pct = (e.clientX - r.left) / r.width;
    safeSeek(pct * (v.duration || 1));
  };

  canvas.onmousemove = function (e) {
    var r = canvas.getBoundingClientRect();
    var pct = (e.clientX - r.left) / r.width;
    var sec = Math.floor(pct * (v.duration || 1));
    var mm = Math.floor(sec / 60),
      ss = sec % 60;

    if (cross) {
      cross.style.left = Math.max(0, Math.min(pct * 100, 100)) + "%";
      cross.style.opacity = "1";
    }
    if (crossLabel) {
      crossLabel.textContent =
        String(mm).padStart(2, "0") + ":" + String(ss).padStart(2, "0");
      crossLabel.style.left = Math.max(0, Math.min(pct * 100, 100)) + "%";
      crossLabel.style.opacity = "1";
    }
  };

  canvas.onmouseleave = function () {
    var cross = document.getElementById("hmCross");
    var crossLabel = document.getElementById("hmCrossLabel");
    if (cross) cross.style.opacity = "0";
    if (crossLabel) crossLabel.style.opacity = "0";
  };

  window.addEventListener(
    "resize",
    function () {
      if (!CUR || !CUR.heatmap) return;
      setTimeout(function () {
        initHeatmap(CUR);
        drawHighlightsOnHeatmap(CUR);
      }, 80);
    },
    { passive: true },
  );
}

function clamp01(n) {
  if (!Number.isFinite(n)) return 0;
  if (n <= 0) return 0;
  if (n >= 1) return 1;
  return n;
}

function sampleHeatColor(t) {
  // 极淡蓝→浅蓝→浅黄→蓝色
  var stops = [
    [0.0, [235, 245, 255]], // 极淡蓝-接近白
    [0.35, [173, 216, 230]], // 浅蓝
    [0.65, [255, 250, 205]], // 浅黄
    [1.0, [30, 144, 255]], // 蓝色
  ];
  var x = clamp01(t);

  for (var i = 1; i < stops.length; i++) {
    if (x <= stops[i][0]) {
      var l = stops[i - 1];
      var r = stops[i];
      var p = (x - l[0]) / (r[0] - l[0] || 1);
      var rr = Math.round(l[1][0] + (r[1][0] - l[1][0]) * p);
      var gg = Math.round(l[1][1] + (r[1][1] - l[1][1]) * p);
      var bb = Math.round(l[1][2] + (r[1][2] - l[1][2]) * p);
      return "rgba(" + rr + ", " + gg + ", " + bb + ", 0.98)";
    }
  }

  return "rgba(255, 245, 157, 0.98)";
}

function computeP95(values) {
  if (!values || !values.length) return 0;
  var sorted = values.slice().sort(function (a, b) {
    return a - b;
  });
  var idx = Math.max(
    0,
    Math.min(sorted.length - 1, Math.floor((sorted.length - 1) * 0.95)),
  );
  return sorted[idx];
}

function drawHeatmap(v) {
  if (!hmCanvas || !hmCtx || !v.heatmap || !v.heatmap.length) return;
  var w = hmCanvas.getBoundingClientRect().width;
  var h = 34;

  hmCtx.clearRect(0, 0, w, h);

  var values = [];
  for (var i = 0; i < v.heatmap.length; i++) {
    var rawVal = Number(v.heatmap[i].value) || 0;
    if (rawVal > 0) values.push(rawVal);
  }

  var maxVal = values.length ? Math.max.apply(null, values) : 0;
  var p95 = computeP95(values);
  var scale = p95 > 0 ? p95 : maxVal;
  if (!scale || !Number.isFinite(scale)) scale = 1;

  var minBarH = 3;
  var drawableH = h - 2;

  for (var j = 0; j < v.heatmap.length; j++) {
    var x0 = (j / v.heatmap.length) * w;
    var x1 = ((j + 1) / v.heatmap.length) * w;
    var barW = Math.max(1, x1 - x0);
    var val = Number(v.heatmap[j].value) || 0;
    var norm = clamp01(val / scale);
    var barH = minBarH + norm * (drawableH - minBarH);
    var y = h - barH;
    var color = sampleHeatColor(norm);

    hmCtx.fillStyle = color;
    hmCtx.fillRect(x0, y, barW, barH);
  }

  // Baseline improves weak-signal readability.
  hmCtx.fillStyle = "rgba(100, 116, 139, 0.26)";
  hmCtx.fillRect(0, h - 1, w, 1);
}

// ── Report rendering ──
function extractRouteParts(raw) {
  var src = String(raw || "");
  var lines = src.split("\n");
  var hasAny = lines.some(function (l) {
    return l.trim();
  });
  if (!hasAny) return { flowSteps: [], rest: "" };

  function stripMdPrefix(line) {
    return String(line || "")
      .replace(/^\s*[-*]\s+/, "")
      .replace(/^\s*>\s*/, "")
      .replace(/\*\*/g, "")
      .trim();
  }

  function trimBlankEdges(text) {
    return String(text || "")
      .replace(/^(?:\s*\n)+/, "")
      .replace(/(?:\n\s*)+$/, "")
      .trim();
  }

  function supportInlineToMarkdown(text) {
    var cleaned = String(text || "")
      .replace(/^[：:\s]+/, "")
      .trim();
    if (!cleaned) return [];

    var numbered = [];
    var re = /(?:^|\s)(\d+)[\.、)]\s*([\s\S]*?)(?=(?:\s\d+[\.、)]\s)|$)/g;
    var m;
    while ((m = re.exec(cleaned)) !== null) {
      var item = (m[2] || "").trim();
      if (item) numbered.push(m[1] + ". " + item);
    }
    if (numbered.length) return numbered;

    var chunks = cleaned
      .split(/[；;]\s*/)
      .map(function (x) {
        return x.trim();
      })
      .filter(Boolean);
    if (chunks.length >= 2) {
      return chunks.map(function (x, i) {
        return i + 1 + ". " + x;
      });
    }

    return ["1. " + cleaned];
  }

  var chainIdx = -1;
  for (var i = 0; i < lines.length; i++) {
    var plain = stripMdPrefix(lines[i]);
    if (/(主因果链|因果链|主线|主剧情)\s*[：:]/.test(plain)) {
      chainIdx = i;
      break;
    }
  }
  if (chainIdx === -1) {
    for (var j = 0; j < lines.length; j++) {
      if (/(?:→|->|➜|—>)/.test(stripMdPrefix(lines[j]))) {
        chainIdx = j;
        break;
      }
    }
  }

  if (chainIdx === -1) return { flowSteps: [], rest: trimBlankEdges(src) };

  var chainLine = stripMdPrefix(lines[chainIdx]);
  var supportInlineMd = [];
  var supportInlineMatch = chainLine.match(
    /(支撑点|情绪支撑点|2-4条支撑点)\s*[：:](.*)$/,
  );
  if (supportInlineMatch) {
    supportInlineMd = supportInlineToMarkdown(supportInlineMatch[2]);
    chainLine = chainLine.slice(0, supportInlineMatch.index).trim();
  }

  chainLine = chainLine
    .replace(/^(主因果链|因果链|主线|主剧情)\s*[：:]\s*/, "")
    .replace(/^[-–—>\s]+/, "")
    .trim();

  var flowSteps = chainLine
    ? chainLine
        .split(/\s*(?:→|->|➜|—>)\s*/)
        .map(function (s) {
          return s.replace(/^[\s。，.]+|[\s。，.]+$/g, "").trim();
        })
        .filter(Boolean)
    : [];

  if (flowSteps.length < 2) return { flowSteps: [], rest: trimBlankEdges(src) };

  var restLines = [];
  for (var k = 0; k < lines.length; k++)
    if (k !== chainIdx) restLines.push(lines[k]);

  if (supportInlineMd.length) {
    var hasSupportHeading = restLines.some(function (l) {
      var plain = stripMdPrefix(l);
      return /^(支撑点|情绪支撑点|2-4条支撑点)\s*[：:]?\s*$/.test(plain);
    });

    if (hasSupportHeading) {
      var inserted = false;
      var merged = [];
      for (var p = 0; p < restLines.length; p++) {
        var line = restLines[p];
        merged.push(line);
        if (!inserted) {
          var plain2 = stripMdPrefix(line);
          if (/^(支撑点|情绪支撑点|2-4条支撑点)\s*[：:]?\s*$/.test(plain2)) {
            for (var x = 0; x < supportInlineMd.length; x++)
              merged.push(supportInlineMd[x]);
            inserted = true;
          }
        }
      }
      restLines = merged;
    } else {
      restLines = ["**支撑点**："]
        .concat(supportInlineMd)
        .concat([""])
        .concat(restLines);
    }
  }

  return { flowSteps: flowSteps, rest: trimBlankEdges(restLines.join("\n")) };
}

function renderCoverCard(bodyHtml, vid) {
  var sourceHtml = String(bodyHtml || "");

  function htmlText(html) {
    var d = document.createElement("div");
    d.innerHTML = String(html || "");
    return (d.textContent || "").replace(/\s+/g, " ").trim();
  }

  function normalizeCoverContent(html) {
    var next = String(html || "");
    next = next.replace(/<strong>/g, '<br class="cover-br"><strong>');
    next = next.replace(/^(<[^>]*>)*\s*<br class="cover-br">/, "$1");
    next = next.replace(/<(ul|ol)>/g, '<$1 class="cover-list">');
    return next;
  }

  function collectFallbackRowsFromText(text) {
    var lines = String(text || "")
      .split(/\n+/)
      .map(function (line) {
        return line.trim();
      })
      .filter(function (line) {
        return !!line;
      });
    var result = [];
    for (var i = 0; i < lines.length; i++) {
      var plain = lines[i].replace(/^[-*•\d.\s]+/, "").trim();
      var m = plain.match(/^([^：:]{2,18})\s*[：:]\s*(.+)$/);
      if (!m) continue;
      result.push({ label: m[1].trim(), content: '<p>' + esc(m[2].trim()) + '</p>' });
    }
    return result;
  }

  var tempDiv = document.createElement("div");
  tempDiv.innerHTML = sourceHtml;
  var h3s = tempDiv.querySelectorAll("h3");
  var rows = [];
  for (var i = 0; i < h3s.length; i++) {
    var label = h3s[i].textContent.replace(/^#+\s*/, "").trim();
    var content = "";
    var node = h3s[i].nextSibling;
    while (node && !(node.nodeType === 1 && node.tagName === "H3")) {
      if (node.nodeType === 1 && node.tagName === "HR") {
        node = node.nextSibling;
        continue;
      }
      if (node.outerHTML) content += node.outerHTML;
      else if ((node.textContent || "").trim()) content += node.textContent;
      node = node.nextSibling;
    }
    if (label && htmlText(content)) rows.push({ label: label, content: content });
  }
  if (!rows.length) {
    rows = collectFallbackRowsFromText(htmlText(sourceHtml));
  }

  var score = "";
  var scoreMatch = sourceHtml.match(/<strong>\s*(SSS|S|[A-D][+\-]?)\s*<\/strong>/i);
  if (scoreMatch) score = String(scoreMatch[1] || "").toUpperCase();
  if (!score) {
    var plainText = htmlText(sourceHtml);
    var scoreTextMatch = plainText.match(/(?:封面评分|评分|总评)\s*[：:]\s*(SSS|S|[A-D][+\-]?)/i);
    if (scoreTextMatch) score = String(scoreTextMatch[1] || "").toUpperCase();
  }

  var scoreRow = null;
  var heroRow = null;
  var grouped = {
    lifeline: null,
    redline: null,
    dopamine: null,
    supplement: null,
  };
  var extras = [];

  for (var j = 0; j < rows.length; j++) {
    var compactLabel = rows[j].label.replace(/\s+/g, "");
    if (!scoreRow && /(评分|总评|评级)/.test(compactLabel)) {
      scoreRow = rows[j];
      continue;
    }
    if (!heroRow && /(第一眼冲击力|冲击力|3秒法则|生死线扫描)/.test(compactLabel)) {
      heroRow = rows[j];
      continue;
    }
    if (!grouped.lifeline && /(构图类型|生死线$|生死线判断)/.test(compactLabel)) {
      grouped.lifeline = rows[j];
      continue;
    }
    if (!grouped.redline && /红线扫描/.test(compactLabel)) {
      grouped.redline = rows[j];
      continue;
    }
    if (!grouped.dopamine && /(多巴胺加分项|加分项)/.test(compactLabel)) {
      grouped.dopamine = rows[j];
      continue;
    }
    if (!grouped.supplement && /(补充判断|补充说明|补充结论)/.test(compactLabel)) {
      grouped.supplement = rows[j];
      continue;
    }
    extras.push(rows[j]);
  }

  if (!score && scoreRow) {
    var scoreInRow = htmlText(scoreRow.content).match(/\b(SSS|S|[A-D][+\-]?)\b/);
    if (scoreInRow) score = String(scoreInRow[1] || "").toUpperCase();
  }
  if (!heroRow && rows.length) {
    heroRow = rows.find(function (item) {
      return item !== scoreRow;
    }) || null;
  }
  if (!grouped.lifeline && extras.length) grouped.lifeline = extras.shift();
  if (!grouped.supplement && extras.length) grouped.supplement = extras.shift();

  var summaryText = scoreRow ? htmlText(scoreRow.content) : "";
  var scoreCls = score ? 'cover-score-chip ' + scoreClass(score) : 'cover-score-chip';
  var orderedCards = [
    { key: 'lifeline', title: '生死线', row: grouped.lifeline },
    { key: 'redline', title: '红线扫描', row: grouped.redline },
    { key: 'dopamine', title: '多巴胺加分项', row: grouped.dopamine },
    { key: 'supplement', title: '补充判断', row: grouped.supplement },
  ];

  var html = '<div class="cover-analysis-card">';
  html += '<div class="cover-analysis-summary">';
  html +=
    '<img class="cover-analysis-thumb" src="' +
    thumbUrl(vid) +
    '" alt="" loading="lazy">';
  html += '<div class="cover-analysis-main">';
  html += '<div class="cover-summary-top">';
  html +=
    '<span class="' + scoreCls + '">' +
    '<span class="grade">' + esc(score || "—") + '</span>' +
    '<span>评级</span>' +
    '</span>';
  if (summaryText) {
    html += '<div class="cover-summary-desc">' + esc(summaryText) + '</div>';
  }
  html += '</div>';
  html += '</div>';
  html += '</div>';

  if (heroRow) {
    html += '<div class="cover-scan-card">';
    html += '<div class="cover-scan-title">生死线扫描</div>';
    html += '<div class="cover-cell-content muted">' + normalizeCoverContent(heroRow.content) + '</div>';
    html += '</div>';
  }

  if (grouped.lifeline) {
    html +=
      '<div class="cover-analysis-block cover-analysis-block-full">' +
      '<div class="cover-cell-label-v2">生死线</div>' +
      '<div class="cover-cell-content">' + normalizeCoverContent(grouped.lifeline.content) + '</div>' +
      '</div>';
  }

  var redlineBlock = grouped.redline
    ? '<div class="cover-analysis-block cover-analysis-block-half">' +
      '<div class="cover-cell-label-v2">红线扫描</div>' +
      '<div class="cover-cell-content">' + normalizeCoverContent(grouped.redline.content) + '</div>' +
      '</div>'
    : '';
  var dopamineBlock = grouped.dopamine
    ? '<div class="cover-analysis-block cover-analysis-block-half">' +
      '<div class="cover-cell-label-v2">多巴胺加分项</div>' +
      '<div class="cover-cell-content">' + normalizeCoverContent(grouped.dopamine.content) + '</div>' +
      '</div>'
    : '';
  if (redlineBlock || dopamineBlock) {
    html += '<div class="cover-analysis-pair">' + redlineBlock + dopamineBlock + '</div>';
  }

  var lowerCards = [];
  if (grouped.supplement) {
    lowerCards.push(
      '<div class="cover-analysis-block">' +
        '<div class="cover-cell-label-v2">补充判断</div>' +
        '<div class="cover-cell-content">' + normalizeCoverContent(grouped.supplement.content) + '</div>' +
      '</div>'
    );
  }
  for (var k = 0; k < extras.length; k++) {
    lowerCards.push(
      '<div class="cover-analysis-block">' +
        '<div class="cover-cell-label-v2">' + esc(extras[k].label) + '</div>' +
        '<div class="cover-cell-content">' + normalizeCoverContent(extras[k].content) + '</div>' +
      '</div>'
    );
  }
  if (lowerCards.length) {
    html += '<div class="cover-analysis-grid">' + lowerCards.join('') + '</div>';
  }

  if (!rows.length) {
    html += '<div class="cover-analysis-fallback">' + (sourceHtml || '<p>封面分析暂无结构化内容。</p>') + '</div>';
  }

  html += '</div>';
  return html;
}

function renderComboAsTable(raw, tableType) {
  var text = String(raw || "").trim();
  if (!text) return "";

  function isPipeRow(line) {
    return /^\s*\|.+\|\s*$/.test(String(line || ""));
  }
  function parsePipeRow(line) {
    return String(line || "")
      .trim()
      .replace(/^\|/, "")
      .replace(/\|\s*$/, "")
      .split("|")
      .map(function (c) {
        return c.trim();
      });
  }
  function isSepCell(cell) {
    return /^:?-{3,}:?$/.test(String(cell || "").replace(/\s+/g, ""));
  }

  function normalizePipeTable(pipeRows) {
    if (!pipeRows || pipeRows.length < 2) return "";
    var matrix = pipeRows.map(parsePipeRow);
    var hasSep = matrix[1] && matrix[1].length && matrix[1].every(isSepCell);
    var dataRows = hasSep ? matrix.slice(2) : matrix.slice(1);

    var colCount = matrix[0].length;
    for (var i = 0; i < dataRows.length; i++)
      if (dataRows[i].length > colCount) colCount = dataRows[i].length;
    if (colCount < 2) return "";

    function rowToMd(cells) {
      var out = cells.slice(0, colCount);
      while (out.length < colCount) out.push("");
      return "| " + out.join(" | ") + " |";
    }

    var header = rowToMd(matrix[0]);
    var sep = "| " + new Array(colCount).fill("---").join(" | ") + " |";
    var rows = [header, sep];
    for (var j = 0; j < dataRows.length; j++) rows.push(rowToMd(dataRows[j]));
    return rows.join("\n");
  }

  if (/\|.+\|.+\|/.test(text)) {
    var lines = text.split("\n");
    var pipeRows = lines.filter(isPipeRow);
    var rest = lines
      .filter(function (l) {
        return !isPipeRow(l);
      })
      .join("\n")
      .trim();
    var tableMd = normalizePipeTable(pipeRows);
    if (tableMd) {
      var mergedMd = tableMd + (rest ? "\n\n" + rest : "");
      var tableHtml = renderTS(marked.parse(mergedMd));
      return tableHtml.replace(/<table>/g, '<table class="combo-table">');
    }
  }

  // fallback
  var fallbackHtml = renderTS(marked.parse(text));
  return fallbackHtml.replace(/<table>/g, '<table class="combo-table">');
}

function formatMetricSec(sec) {
  var n = Number(sec || 0);
  if (!Number.isFinite(n) || n < 0) n = 0;
  if (n >= 10) return n.toFixed(1) + "s";
  return n.toFixed(2) + "s";
}

function formatMetricTokens(tokens) {
  if (tokens == null || tokens === "") return "";
  var n = Number(tokens);
  if (Number.isFinite(n)) return fmtN(n);
  return String(tokens);
}

function stageResultFileName(stageKey) {
  return String(stageKey || "") + ".md";
}

function stageResultLabel(stageKey) {
  return pipelineStageLabel(stageKey).replace(/^Step\d+(?:\.\d+)?\s*/, "");
}

function stageResultStatusText(item) {
  return item && item.content ? "可查看" : "待补齐";
}

function stageResultModelText(item) {
  var metric = item && item.metric;
  if (!metric) return "";
  var model = metric.used_model || "";
  var endpoint = metric.used_endpoint || "";
  var runtime = "";
  if (model && endpoint) runtime = model + " @ " + endpoint;
  else runtime = model || endpoint || "";
  return runtime ? ("实际运行模型 · " + runtime) : "";
}

function stageResultPreferredOrder(metrics) {
  var preferred = [
    "step1_story",
    "step1_data",
    "step1_cover",
    "step1_ops",
    "step3",
    "step3_5",
      "step3_7",
    "step3_retry",
    "step3_5_retry",
  ];
  var out = [];
  var seen = {};
  for (var i = 0; i < preferred.length; i++) {
    var key = preferred[i];
    if (seen[key]) continue;
    seen[key] = true;
    out.push(key);
  }
  var stageMap = metrics && metrics.stages ? metrics.stages : {};
  for (var name in stageMap) {
    if (!Object.prototype.hasOwnProperty.call(stageMap, name)) continue;
    if (name.indexOf("step") !== 0) continue;
    if (name === "step1_total" || name === "step3_6" || name === "step0_translate" || name === "step0_5" || name === "step0_8" || name === "write_report") continue;
    if (seen[name]) continue;
    seen[name] = true;
    out.push(name);
  }
  return out;
}

function buildStageResultsItems(v) {
  var metrics = v && v.metrics ? v.metrics : null;
  var stageMap = metrics && metrics.stages ? metrics.stages : {};
  var orderedKeys = stageResultPreferredOrder(metrics);
  var items = [];
  for (var i = 0; i < orderedKeys.length; i++) {
    var stageKey = orderedKeys[i];
    items.push({
      key: stageKey,
      label: stageResultLabel(stageKey),
      fileName: stageResultFileName(stageKey),
      metric: stageMap[stageKey] || null,
      content: v && v.stageResults && v.stageResults[stageKey] ? String(v.stageResults[stageKey]) : "",
    });
  }
  return items;
}

function guessStageResultFormat(text) {
  var raw = String(text || "").trim();
  if (!raw) return "empty";
  if (/^\s*```/m.test(raw)) return "markdown";
  if (/^\s*(#{1,6}\s|[-*]\s|\d+\.\s|\|.+\|)/m.test(raw)) return "markdown";
  if (/<!--audit-verdict:/i.test(raw)) return "audit";
  if (/^\s*[\[{]/.test(raw)) {
    try {
      JSON.parse(raw);
      return "json";
    } catch (e) {}
  }
  return "markdown";
}

function parseAuditVerdictTagFromText(text) {
  var raw = String(text || "");
  var match = raw.match(/<!--audit-verdict:(.*?)-->/);
  var payload = {};
  if (match) {
    try {
      payload = JSON.parse(match[1]);
    } catch (e) {
      payload = {};
    }
  }
  return {
    verdict: payload && payload.verdict ? String(payload.verdict) : "",
    issues: payload && Array.isArray(payload.issues) ? payload.issues : [],
    cleanText: raw.replace(/<!--audit-verdict:(.*?)-->/g, "").trim(),
  };
}

function buildStageResultContentHtml(item) {
  if (!item || !item.content) {
    return '<div class="stage-results-empty-panel">这个阶段还没有单独落盘结果。老报告需要重跑一次，新的报告会自动支持查看。</div>';
  }
  var format = guessStageResultFormat(item.content);
  if (format === "json") {
    return '<div class="stage-results-markdown"><pre><code>' + esc(JSON.stringify(JSON.parse(item.content), null, 2)) + '</code></pre></div>';
  }
  if (format === "audit") {
    var audit = parseAuditVerdictTagFromText(item.content);
    var verdictLabel = getAuditVerdictLabel(audit, "");
    var summaryHtml =
      '<div class="stage-results-empty-panel">' +
      (verdictLabel === "程序修正"
        ? 'Step3.5：程序修正（当前主流程不调用 LLM 自审）'
        : ('审计结论：' + esc(verdictLabel || '待识别') + ' · 问题数 ' + esc(String((audit.issues || []).length)))) +
      '</div>';
    var auditHtml = renderTS(marked.parse(audit.cleanText || item.content));
    auditHtml = auditHtml.replace(/<table>/g, '<table class="combo-table">');
    return summaryHtml + '<div class="stage-results-markdown">' + auditHtml + '</div>';
  }
  var html = renderTS(marked.parse(item.content));
  html = html.replace(/<table>/g, '<table class="combo-table">');
  return '<div class="stage-results-markdown">' + html + '</div>';
}

function renderStageResultsModal() {
  var body = $("stageResultsBody");
  var sub = $("stageResultsSub");
  if (!body) return;
  var items = STAGE_RESULTS_UI.items || [];
  if (!items.length) {
    body.innerHTML = '<div class="stage-results-empty-panel">当前报告还没有可展示的阶段结果。</div>';
    if (sub) sub.textContent = "当前报告暂无阶段结果文件";
    return;
  }
  var activeKey = STAGE_RESULTS_UI.activeKey || items[0].key;
  var active = null;
  for (var i = 0; i < items.length; i++) {
    if (items[i].key === activeKey) {
      active = items[i];
      break;
    }
  }
  if (!active) active = items[0];
  STAGE_RESULTS_UI.activeKey = active.key;

  if (sub) {
    sub.textContent = CUR && CUR.titleZh
      ? "当前报告：" + (CUR.titleZh || CUR.titleEn || CUR.vid) + " · 可按阶段查看原始结果与实际运行模型"
      : "查看各阶段原始结果、实际运行模型与耗时";
  }

  var sidebarHtml = '<div class="stage-results-sidebar">';
  for (var j = 0; j < items.length; j++) {
    var item = items[j];
    var metric = item.metric || {};
    var modelText = stageResultModelText(item) || "模型待记录";
    var tokenText = formatMetricTokens(metric.tokens) || "—";
    sidebarHtml +=
      '<button class="stage-results-tab' +
      (item.key === active.key ? ' is-active' : '') +
      '" type="button" onclick="selectStageResult(\'' +
      esc(item.key) +
      '\')">' +
      '<div class="stage-results-tab-top">' +
      '<div class="stage-results-tab-title">' + esc(item.label) + '</div>' +
      '<span class="stage-results-tab-status ' + (item.content ? 'ok' : 'empty') + '">' + esc(stageResultStatusText(item)) + '</span>' +
      '</div>' +
      '<div class="stage-results-tab-meta">' +
      esc(modelText) + '<br>' +
      '耗时 ' + esc(formatMetricSec(metric.sec || 0)) + ' · tokens ' + esc(tokenText) +
      '</div>' +
      '</button>';
  }
  sidebarHtml += '</div>';

  var activeMetric = active.metric || {};
  var viewMeta = [
    iconWithLabel("file", active.fileName, "stats-item"),
    iconWithLabel("clock", formatMetricSec(activeMetric.sec || 0), "stats-item"),
    iconWithLabel("barChart", "tokens " + (formatMetricTokens(activeMetric.tokens) || "—"), "stats-item"),
  ];
  var activeModelText = stageResultModelText(active);
  if (activeModelText) viewMeta.push(iconWithLabel("target", activeModelText, "stats-item"));

  var viewHtml =
    '<div class="stage-results-view">' +
    '<div class="stage-results-view-head">' +
    '<div>' +
    '<div class="stage-results-view-title">' + esc(active.label) + '</div>' +
    '<div class="stage-results-view-sub">识别到这是 ' + esc(guessStageResultFormat(active.content || "") === "json" ? "JSON 结构结果" : "Markdown 分析结果") + '，已用更适合阅读的方式展示。</div>' +
    '</div>' +
    '<div class="stage-results-view-meta">' + viewMeta.join("") + '</div>' +
    '</div>' +
    '<div class="stage-results-view-content">' + buildStageResultContentHtml(active) + '</div>' +
    '</div>';

  body.innerHTML = sidebarHtml + viewHtml;
}

window.selectStageResult = function (stageKey) {
  STAGE_RESULTS_UI.activeKey = String(stageKey || "");
  renderStageResultsModal();
};

window.closeStageResultsModal = function (event) {
  if (event && event.target !== event.currentTarget) return;
  var modal = $("stageResultsModal");
  var mask = $("stageResultsMask");
  setHiddenState(modal, true);
  setHiddenState(mask, true);
};

window.openStageResultsModal = function (stageKey) {
  var modal = $("stageResultsModal");
  var mask = $("stageResultsMask");
  if (!modal || !mask) return;
  if (stageKey) STAGE_RESULTS_UI.activeKey = String(stageKey);
  renderStageResultsModal();
  setHiddenState(mask, false);
  setHiddenState(modal, false);
};

function renderStageResultsEntry(v) {
  var items = buildStageResultsItems(v);
  STAGE_RESULTS_UI.items = items;
  if (!items.length) return "";
  var availableCount = 0;
  for (var i = 0; i < items.length; i++) {
    if (items[i].content) availableCount += 1;
  }
  var preferred = null;
  for (var j = 0; j < items.length; j++) {
    if (items[j].content) {
      preferred = items[j];
      break;
    }
  }
  if (!STAGE_RESULTS_UI.activeKey) STAGE_RESULTS_UI.activeKey = preferred ? preferred.key : items[0].key;

  var html =
    '<div class="stage-results-entry">' +
    '<div class="stage-results-entry-head">' +
    '<div>' +
    '<div class="stage-results-entry-title">管线阶段结果</div>' +
    '<div class="stage-results-entry-sub">支持单独查看编剧、数据、封面、运营、蒸馏、评级格式修正、热点校准等阶段的原始输出，并自动识别为 Markdown / JSON 结果格式。</div>' +
    '<div class="stage-results-entry-meta">' +
    iconWithLabel("book", "共 " + items.length + " 个阶段", "stats-item") +
    iconWithLabel("file", "已落盘 " + availableCount + " 个", "stats-item") +
    '</div>' +
    '</div>' +
    '<button class="stage-results-open-btn" type="button" onclick="openStageResultsModal(' +
    (preferred ? '\'' + esc(preferred.key) + '\'' : "''") +
    ')">查看阶段结果</button>' +
    '</div>' +
    (availableCount
      ? ''
      : '<div class="stage-results-entry-empty">这份报告还没有阶段结果文件。老报告需要重跑一次，新跑出来的报告会自动支持浮窗查看。</div>') +
    '</div>';
  return html;
}

function pipelineStageLabel(stage) {
  var map = {
    step0_translate: "Step0 翻译",
    step0_5: "Step0.5 分镜",
    step0_8: "Step0.8 锚点",
    step1_story: "Step1 编剧",
    step1_data: "Step1 数据",
    step1_cover: "Step1 封面",
    step1_ops: "Step1 运营",
    step1_total: "Step1 总耗时",
    step3: "Step3 蒸馏",
    step3_5: "Step3.5 评级格式修正",
    step3_7: "Step3.7 重播热点校准",
    step3_retry: "Step3 返工",
    step3_5_retry: "Step3.5 返工复审",
    step3_6: "Step3.6 修正",
    write_report: "写入报告",
  };
  return map[stage] || stage;
}

function renderConclusionCard(v) {
  if (!v) return "";
  var oneliner = v.oneliner || "";
  var score = v.score || "—";
  var grade = scoreGrade(score);
  var semantic = scoreSemanticLabel(score);
  var improvementCount = toCount(v.reportImprovementCount);

  if (!oneliner && grade === "—") return "";

  var actionText = "";
  if (improvementCount >= 3) {
    actionText = "有 " + improvementCount + " 个改进点，建议重点关注并逐项优化。";
  } else if (improvementCount > 0) {
    actionText = "有 " + improvementCount + " 个改进点，整体质量不错，微调即可。";
  } else {
    actionText = "未发现明显改进点，内容质量较好。";
  }

  return '<div class="conclusion-card">' +
    '<div class="conclusion-verdict">' +
    '<span class="conclusion-grade ' + scoreClass(score) + '">' + esc(grade) + '</span>' +
    '<span class="conclusion-semantic">' + esc(semantic) + '</span>' +
    '</div>' +
    (oneliner ? '<div class="conclusion-oneliner">' + esc(oneliner) + '</div>' : '') +
    '<div class="conclusion-action">' + esc(actionText) + '</div>' +
    '</div>';
}

function renderPipelineMetricsPanel(v) {
  var metrics = v && v.metrics;
  if (!metrics || !metrics.stages) return "";

  var preferred = [
    "step1_story",
    "step1_data",
    "step1_cover",
    "step1_ops",
    "step3",
    "step3_5",
    "step3_7",
    "step3_retry",
    "step3_5_retry",
    "write_report",
  ];

  var stageKeys = [];
  var seen = {};
  for (var i = 0; i < preferred.length; i++) {
    if (
      Object.prototype.hasOwnProperty.call(metrics.stages, preferred[i]) &&
      !seen[preferred[i]]
    ) {
      stageKeys.push(preferred[i]);
      seen[preferred[i]] = true;
    }
  }
  for (var k in metrics.stages) {
    if (!Object.prototype.hasOwnProperty.call(metrics.stages, k) || seen[k]) continue;
    stageKeys.push(k);
    seen[k] = true;
  }

  if (!stageKeys.length) return "";

  var retryBadges = [];
  if (Object.prototype.hasOwnProperty.call(metrics.stages, "step3_retry")) {
    retryBadges.push('<span class="metric-pill">Step3 返工</span>');
  }
  if (Object.prototype.hasOwnProperty.call(metrics.stages, "step3_5_retry")) {
    retryBadges.push('<span class="metric-pill">Step3.5 返工复审</span>');
  }

  var rows = "";
  for (var j = 0; j < stageKeys.length; j++) {
    var key = stageKeys[j];
    var item = metrics.stages[key] || {};
    var tokenText = formatMetricTokens(item.tokens);
    rows +=
      '<div class="metrics-row' +
      (key.indexOf("retry") >= 0 ? " is-retry" : "") +
      '">' +
      '<div class="metrics-stage">' +
      esc(pipelineStageLabel(key)) +
      "</div>" +
      '<div class="metrics-sec">' +
      esc(formatMetricSec(item.sec)) +
      "</div>" +
      '<div class="metrics-tokens">' +
      (tokenText ? esc(tokenText) : "—") +
      "</div>" +
      "</div>";
  }

  return (
    '<div class="pipeline-metrics card-subsection">' +
    '<div class="metrics-head">' +
    '<div class="metrics-title">Pipeline 指标</div>' +
    '<div class="metrics-total">总耗时 ' +
    esc(formatMetricSec(metrics.total_sec)) +
    "</div>" +
    "</div>" +
    (retryBadges.length
      ? '<div class="metrics-retry-badges">' + retryBadges.join("") + "</div>"
      : "") +
    '<div class="metrics-table">' +
    '<div class="metrics-row metrics-header">' +
    '<div class="metrics-stage">阶段</div>' +
    '<div class="metrics-sec">耗时</div>' +
    '<div class="metrics-tokens">tokens</div>' +
    "</div>" +
    rows +
    "</div>" +
    "</div>"
  );
}

function renderReportPanel(v) {
  var el = $("reportPanel");
  if (!el) return;
  el.dataset.vid = v.vid;

  var pipelineModels = parsePipelineModels(v.md || "");
  var secs = parseSections(v.md || "");

  var railHtml =
    '<div class="sec-rail floating" id="secRail"><div class="rail-nodes" id="railNodes">';
  for (var ri = 0; ri < secs.length; ri++) {
    railHtml +=
      '<button class="rail-node' +
      (ri === 0 ? " is-active" : "") +
      '" data-sec="sec_' +
      ri +
      '" onclick="jumpToSec(\'sec_' +
      ri +
      '\')" type="button">' +
      '<span class="rail-dot"></span>' +
      '<span class="rail-tip">' +
      esc(secs[ri].title) +
      "</span>" +
      "</button>";
  }
  railHtml += "</div></div>";

  var metaInfo = getReportMeta(v.vid) || {};
  var submittedText = metaInfo && metaInfo.submitted_at ? fmtDt(metaInfo.submitted_at) : "";
  if (submittedText === "—") submittedText = "";
  var ownerText = metaInfo && metaInfo.created_by ? metaInfo.created_by : "";
  var headerHtml =
    '<div class="report-header">' +
    '<img class="report-thumb" src="' +
    thumbUrl(v.vid) +
    '" alt="" loading="lazy">' +
    '<div class="report-titles">' +
    '<div class="report-kicker">完整报告</div>' +
    '<div class="zh">' +
    esc(v.titleZh || v.titleEn || v.vid) +
    "</div>" +
    '<div class="en">' +
    esc(v.titleEn || v.vid) +
    "</div>" +
    '<div class="report-meta">' +
    iconWithLabel("tv", v.channel || (isTextVid(v.vid) ? "文本输入" : "—")) +
    iconWithLabel("clock", fmtDur(v.duration)) +
    iconWithLabel("play", fmtN(v.views)) +
    iconWithLabel(
      "thumbsUp",
      fmtN(v.likes) + " (" + likeRate(v.likes, v.views) + ")",
    ) +
    iconWithLabel("comment", fmtN(v.comments)) +
    iconWithLabel("trend", "日均 " + fmtN(v.dailyViews)) +
    iconWithLabel("target", scoreGrade(v.score || "—") + " · " + (scoreSemanticLabel(v.score) || "待判断")) +
    (metaInfo && metaInfo.text_length
      ? iconWithLabel("edit", "字数 " + String(metaInfo.text_length))
      : "") +
    (ownerText ? iconWithLabel("user", "提交人 " + ownerText) : "") +
    (submittedText ? iconWithLabel("calendar", submittedText) : "") +
    "</div>" +
    "</div>" +
    "</div>";

  var metricsPanelHtml = renderPipelineMetricsPanel(v);
  var hasSummaryOverview = secs.some(function (sec) {
    return classifySec(sec.title).type === "summary_overview";
  });
  var conclusionHtml = hasSummaryOverview ? "" : renderConclusionCard(v);
  var stageResultsEntryHtml = renderStageResultsEntry(v);
  var innerHtml =
    '<div class="report-inner" id="reportInner">' +
    headerHtml +
    conclusionHtml;

  for (var i = 0; i < secs.length; i++) {
    var sec = secs[i];
    var info = classifySec(sec.title);
    var raw = sec.lines.join("\n").trim();
    var bodyHtml;

    if (info.type === "route") {
      var routeParts = extractRouteParts(raw);
      if (routeParts.flowSteps.length > 1) {
        var arrow = '<img src="assets/icons/arrow-right.svg" alt="" class="route-arrow-icon">';
        bodyHtml = '<div class="route-flow-row">';
        for (var j = 0; j < routeParts.flowSteps.length; j++) {
          bodyHtml +=
            '<span class="pill">' + esc(routeParts.flowSteps[j]) + "</span>";
          if (j < routeParts.flowSteps.length - 1) bodyHtml += arrow;
        }
        bodyHtml += "</div>";
        if (routeParts.rest)
          bodyHtml +=
            '<div style="margin-top:10px">' +
            renderTS(marked.parse(routeParts.rest)) +
            "</div>";
      } else {
        bodyHtml = renderTS(marked.parse(raw));
      }
    } else if (info.type === "combo" || info.type === "fix") {
      bodyHtml = renderComboAsTable(raw, info.type);
    } else if (info.type === "highlights") {
      bodyHtml = renderHighlightSection(raw);
    } else {
      bodyHtml = renderTS(marked.parse(raw));
    }

    if (bodyHtml && bodyHtml.indexOf("<table") !== -1) {
      bodyHtml = bodyHtml.replace(/<table>/g, '<table class="combo-table">');
    }

    if (info.type === "cover") {
      bodyHtml = renderCoverCard(bodyHtml, v.vid);
    }

    var isLong = raw.length > 520;
    var defaultCollapsed =
      isLong &&
      (info.type === "story_overview" || info.type === "story_experience");
    var isOpen = isLong && !defaultCollapsed;
    var secId = "sec_" + i;
    var modelName = getModelForSection(info.type, pipelineModels, v.coverModel);
    var modelBadge = modelName
      ? '<span class="sec-model">' + esc(modelName) + "</span>"
      : "";

    innerHtml +=
      '<div class="section' +
      (isLong ? " long" + (isOpen ? " open" : "") : "") +
      '" id="' +
      secId +
      '">' +
      '<div class="sec-head" onclick="toggleSec(\'' +
      secId +
      "')\">" +
      '<span class="sec-icon">' +
      info.icon +
      "</span>" +
      '<span class="sec-title">' +
      esc(sec.title) +
      "</span>" +
      modelBadge +
      (isLong
        ? '<span class="sec-mini" data-state="' +
          (isOpen ? "open" : "closed") +
          '">' +
          (isOpen ? "收起" : "展开") +
          "</span>"
        : '<span class="sec-mini">—</span>') +
      "</div>" +
      '<div class="sec-body">' +
      bodyHtml +
      "</div>" +
      "</div>";
  }

  innerHtml += metricsPanelHtml;
  innerHtml += stageResultsEntryHtml;
  innerHtml += "</div>";

  el.innerHTML = innerHtml;

  var pageDetail = document.getElementById("pageDetail");
  if (pageDetail) {
    var oldRail = pageDetail.querySelector("#secRail");
    if (oldRail) oldRail.remove();
    pageDetail.insertAdjacentHTML("beforeend", railHtml);
  }

  bindReportNavSpy();
}

window.toggleSec = function (secId) {
  var box = document.getElementById(secId);
  if (!box) return;
  if (!box.classList.contains("long")) return;
  box.classList.toggle("open");
  var badge = box.querySelector(".sec-mini");
  if (badge)
    badge.textContent = box.classList.contains("open") ? "收起" : "展开";
};

function setActiveToc(secId) {
  var nodes = document.querySelectorAll(".rail-node[data-sec]");
  for (var i = 0; i < nodes.length; i++) {
    nodes[i].classList.toggle(
      "is-active",
      nodes[i].getAttribute("data-sec") === secId,
    );
  }

  // Persist read state
  var vid =
    document.querySelector("#reportPanel") &&
    document.querySelector("#reportPanel").dataset
      ? document.querySelector("#reportPanel").dataset.vid
      : "";
  if (vid) {
    var active = secId;
    if (active) {
      var readSections = JSON.parse(
        localStorage.getItem("readSections_" + vid) || "[]",
      );
      if (readSections.indexOf(active) < 0) {
        readSections.push(active);
        localStorage.setItem(
          "readSections_" + vid,
          JSON.stringify(readSections),
        );
      }

      var readSections2 = JSON.parse(
        localStorage.getItem("readSections_" + vid) || "[]",
      );
      for (var j = 0; j < nodes.length; j++) {
        nodes[j].classList.toggle(
          "is-read",
          readSections2.indexOf(nodes[j].getAttribute("data-sec")) >= 0,
        );
      }
    }
  }
}

function bindReportNavSpy() {
  var root = document.getElementById("reportInner");
  if (!root) return;
  var secs = root.querySelectorAll(".section[id]");
  if (!secs.length) return;

  function syncActive() {
    var offset = 92;
    var anchorTop = root.scrollTop + offset;
    var activeId = secs[0].id;
    for (var i = 0; i < secs.length; i++) {
      if (secs[i].offsetTop <= anchorTop) activeId = secs[i].id;
      else break;
    }
    setActiveToc(activeId);

    var rail = document.getElementById("secRail");
    if (rail) {
      var maxScroll = root.scrollHeight - root.clientHeight;
      var ratio = maxScroll > 0 ? root.scrollTop / maxScroll : 0;
      var railHeight = rail.clientHeight || 1;
      var shadowY = Math.round(ratio * (railHeight - 100));
      rail.style.setProperty("--rail-shadow-y", shadowY + "px");
      rail.classList.toggle("has-scroll-shadow", maxScroll > 0);
    }
  }

  var ticking = false;
  root.addEventListener("scroll", function () {
    if (ticking) return;
    ticking = true;
    requestAnimationFrame(function () {
      ticking = false;
      syncActive();
    });
  });

  syncActive();
}

window.jumpToSec = function (secId) {
  var root = document.getElementById("reportInner");
  var target = document.getElementById(secId);
  if (!root || !target) return;
  var top = Math.max(0, target.offsetTop - 10);
  root.scrollTo({ top: top, behavior: "smooth" });
  setActiveToc(secId);
};

window.scrollToTop = function () {
  var root = document.getElementById("reportInner");
  if (root) root.scrollTo({ top: 0, behavior: "smooth" });
};

// ── Player ──
function initPlayer(vid) {
  if (player) {
    player.destroy();
    player = null;
  }
  player = new YT.Player("ytPlayer", {
    videoId: vid,
    width: "100%",
    playerVars: {
      autoplay: 0,
      modestbranding: 1,
      rel: 0,
      enablejsapi: 1,
      origin: window.location.origin,
    },
    events: {
      onReady: function () {
        player._ready = true;
      },
      onStateChange: function (e) {
        if (e.data === YT.PlayerState.PLAYING) startSubSync();
        else stopSubSync();
      },
    },
  });
}

function safeSeek(sec) {
  if (!player) return;
  if (!player._ready || typeof player.seekTo !== "function") return;
  var state = player.getPlayerState();
  if (
    state === YT.PlayerState.PLAYING ||
    state === YT.PlayerState.PAUSED ||
    state === YT.PlayerState.BUFFERING
  ) {
    player.seekTo(sec, true);
    if (state === YT.PlayerState.PAUSED) player.playVideo();
    return;
  }
  player.playVideo();
  var retries = 0;
  var waitAndSeek = function () {
    retries++;
    if (!player) return;
    var s = player.getPlayerState();
    if (s === YT.PlayerState.PLAYING || s === YT.PlayerState.BUFFERING) {
      player.seekTo(sec, true);
    } else if (retries < 30) {
      setTimeout(waitAndSeek, 200);
    }
  };
  setTimeout(waitAndSeek, 400);
}

// ── Delete / trash UI ──
function confirmDeleteReport(v) {
  var name = (v && (v.titleZh || v.titleEn || v.vid)) || "该报告";
  return confirm("确认删除该报告并移入回收站？\n\n" + name);
}

function getVideoByVid(vid) {
  for (var i = 0; i < LIST.length; i++) if (LIST[i].vid === vid) return LIST[i];
  for (var j = 0; j < ALL.length; j++) if (ALL[j].vid === vid) return ALL[j];
  return null;
}

function deleteReportByVid(vid) {
  var v = getVideoByVid(vid);
  if (!v) return;
  if (!confirmDeleteReport(v)) return;

  markRemoved(v);
  if (CUR && CUR.vid === vid) showList();
  if ($("trashDrawer") && !$("trashDrawer").hidden) renderTrash();
  // UI.page stays, just re-render to reflect removal
  renderList();
  toast("已移入回收站");
}

window.deleteCurrentReport = function () {
  if (!CUR || !CUR.vid) return;
  deleteReportByVid(CUR.vid);
};

function openTrash() {
  var drawer = $("trashDrawer");
  if (!drawer) return;
  drawer.hidden = false;
  renderTrash();
}
function closeTrash() {
  var drawer = $("trashDrawer");
  if (!drawer) return;
  drawer.hidden = true;
}

function renderTrash() {
  var listEl = $("trashList");
  var subEl = $("trashSub");
  if (!listEl || !subEl) return;

  var items = Object.keys(TRASH)
    .map(function (k) {
      return TRASH[k];
    })
    .sort(function (a, b) {
      return String(b.deletedAt || "").localeCompare(String(a.deletedAt || ""));
    });

  var purgedCount = countObj(PURGED);
  subEl.textContent =
    "已删除：" + items.length + " 项；永久删除：" + purgedCount + " 项";

  if (!items.length) {
    listEl.innerHTML = '<div class="empty">回收站为空</div>';
    return;
  }

  var html = "";
  for (var i = 0; i < items.length; i++) {
    var it = items[i];
    html +=
      '<div class="trash-item">' +
      '<div class="trash-title">' +
      esc(it.titleZh || it.titleEn || it.vid) +
      "</div>" +
      '<div class="trash-meta">' +
      esc(it.channel || "—") +
      " · 删除于 " +
      esc(fmtDt(it.deletedAt)) +
      "</div>" +
      '<div class="trash-actions">' +
      '<button class="btn sm" type="button" data-restore="' +
      esc(it.vid) +
      '">恢复</button>' +
      '<button class="btn sm danger" type="button" data-purge="' +
      esc(it.vid) +
      '">永久删除</button>' +
      "</div>" +
      "</div>";
  }
  listEl.innerHTML = html;

  var rs = listEl.querySelectorAll("[data-restore]");
  for (var j = 0; j < rs.length; j++) {
    rs[j].addEventListener("click", function () {
      var vid = this.getAttribute("data-restore");
      restoreFromTrash(vid);
      renderTrash();
      renderList();
      toast("已恢复");
    });
  }

  var ps = listEl.querySelectorAll("[data-purge]");
  for (var k = 0; k < ps.length; k++) {
    ps[k].addEventListener("click", function () {
      var vid = this.getAttribute("data-purge");
      if (!confirm("确认永久删除？可在“恢复永久删除”中统一撤销。")) return;
      purgeFromTrash(vid);
      renderTrash();
      renderList();
      toast("已永久删除");
    });
  }
}

window.copyConclusion = function () {
  if (!CUR || !CUR.md) {
    toast("没有可复制内容");
    return;
  }
  var one = CUR.oneliner || parseOneliner(CUR.md) || "";
  var title = CUR.titleZh || CUR.titleEn || CUR.vid;
  var text = "【" + title + "】\n" + (one ? one : "（未找到一句话结论）");

  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard
      .writeText(text)
      .then(function () {
        toast("已复制结论");
      })
      .catch(function () {
        toast("复制失败", "error");
      });
  } else {
    var ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.left = "-9999px";
    document.body.appendChild(ta);
    ta.focus();
    ta.select();
    try {
      document.execCommand("copy");
      toast("已复制结论");
    } catch (_) {
      toast("复制失败", "error");
    }
    document.body.removeChild(ta);
  }
};

function pickCompareTarget(baseVid) {
  var reports = computeList();
  for (var i = 0; i < reports.length; i++) {
    if (reports[i] && reports[i].vid && reports[i].vid !== baseVid) return reports[i].vid;
  }
  for (var j = 0; j < LIST.length; j++) {
    if (LIST[j] && LIST[j].vid && LIST[j].vid !== baseVid && !isTrashed(LIST[j].vid) && !isPurged(LIST[j].vid)) {
      return LIST[j].vid;
    }
  }
  return "";
}

window.startCompareFromCurrent = function () {
  if (!CUR || !CUR.vid) {
    toast("当前没有可对比的报告", "error");
    return;
  }
  var otherVid = pickCompareTarget(CUR.vid);
  if (!otherVid) {
    toast("至少还需要另一份报告才能对比", "error");
    return;
  }
  location.href =
    "compare.html?a=" +
    encodeURIComponent(CUR.vid) +
    "&b=" +
    encodeURIComponent(otherVid);
};

// ── URL deep link ──
function checkUrl() {
  var qs = new URLSearchParams(location.search || "");
  var taskId = qs.get("taskId") || "";
  var vid = qs.get("vid") || "";

  TASKS.focusedTaskId = taskId || "";
  TASKS.detailTaskId = taskId || "";
  if (taskId) URL_STATE.initialTaskHandled = true;

  if (vid && !URL_STATE.initialVidHandled) {
    URL_STATE.initialVidHandled = true;
    openDetailByVid(vid, { skipHistory: true });
    if (taskId) openTaskDrawer(taskId, { keepVid: true, skipHistory: true });
    return;
  }

  if (taskId) {
    openTaskDrawer(taskId, { keepVid: false, skipHistory: true });
  }
}

// ── Controls bind ──
function bindControls() {
  // Search - reset to page 1
  var s = $("searchInput");
  if (s)
    s.addEventListener("input", function () {
      UI.query = this.value;
      UI.page = 1;
      renderList();
    });

  // Sort key - reset to page 1
  var sort = $("sortSelect");
  if (sort) {
    sort.value = UI.sortKey || "added";
    sort.addEventListener("change", function () {
      UI.sortKey = this.value;
      UI.page = 1;
      renderList();
    });
  }

  // Sort direction toggle
  var sortDirBtn = $("sortDirBtn");
  if (sortDirBtn) {
    sortDirBtn.textContent = UI.sortDir === "desc" ? "↓" : "↑";
    sortDirBtn.addEventListener("click", function () {
      UI.sortDir = UI.sortDir === "desc" ? "asc" : "desc";
      this.textContent = UI.sortDir === "desc" ? "↓" : "↑";
      UI.page = 1;
      renderList();
    });
  }

  // Audience select (legacy) - reset to page 1
  var aud = $("audienceSelect");
  if (aud)
    aud.addEventListener("change", function () {
      UI.audience = this.value;
      UI.page = 1;
      renderList();
    });

  var casePresetChips = $("casePresetChips");
  if (casePresetChips)
    casePresetChips.addEventListener("click", function (e) {
      var chip = e.target.closest(".chip[data-case-view]");
      if (!chip) return;
      UI.caseView = chip.getAttribute("data-case-view") || "all_cases";
      UI.page = 1;
      var allChips = casePresetChips.querySelectorAll(".chip[data-case-view]");
      for (var i = 0; i < allChips.length; i++) {
        var active = allChips[i] === chip;
        allChips[i].setAttribute("aria-pressed", active ? "true" : "false");
        allChips[i].classList.toggle("active", active);
      }
      renderList();
    });

  var caseCards = document.querySelectorAll("[data-caseview-card]");
  for (var c = 0; c < caseCards.length; c++) {
    caseCards[c].addEventListener("click", function () {
      UI.caseView = this.getAttribute("data-caseview-card") || "all_cases";
      UI.page = 1;
      var chips = casePresetChips ? casePresetChips.querySelectorAll(".chip[data-case-view]") : [];
      for (var i = 0; i < chips.length; i++) {
        var active = chips[i].getAttribute("data-case-view") === UI.caseView;
        chips[i].setAttribute("aria-pressed", active ? "true" : "false");
        chips[i].classList.toggle("active", active);
      }
      renderList();
    });
  }

  // Issue select - reset to page 1
  var iss = $("issueSelect");
  if (iss)
    iss.addEventListener("change", function () {
      UI.issueRange = this.value;
      UI.page = 1;
      renderList();
    });

  // Load more button - remove (replaced by pager)
  var more = $("loadMoreBtn");
  if (more) more.style.display = "none";

  var retry = $("retryBtn");
  if (retry)
    retry.addEventListener("click", function () {
      loadList();
    });

  var back = $("backBtn");
  if (back)
    back.addEventListener("click", function () {
      showList();
    });

  // Type chips (Minecraft / 沙盒游戏 / 游戏)
  var typeChips = document.getElementById("typeChips");
  if (typeChips) {
    typeChips.addEventListener("click", function (e) {
      var chip = e.target.closest(".chip");
      if (!chip) return;
      var type = chip.getAttribute("data-type");
      if (!type) return;
      if (!UI.typeTags) UI.typeTags = [];
      var idx = UI.typeTags.indexOf(type);
      if (idx >= 0) {
        UI.typeTags.splice(idx, 1);
        chip.setAttribute("aria-pressed", "false");
      } else {
        UI.typeTags.push(type);
        chip.setAttribute("aria-pressed", "true");
      }
      UI.page = 1;
      renderList();
    });
  }

  var trashBtn = $("trashBtn");
  if (trashBtn)
    trashBtn.addEventListener("click", function () {
      openTrash();
    });

  var taskCloseBtn = $("taskCloseBtn");
  if (taskCloseBtn)
    taskCloseBtn.addEventListener("click", function () {
      closeTaskDrawer();
    });

  var taskMask = $("taskMask");
  if (taskMask)
    taskMask.addEventListener("click", function () {
      closeTaskDrawer();
    });

  var taskRefreshBtn = $("taskRefreshBtn");
  if (taskRefreshBtn)
    taskRefreshBtn.addEventListener("click", function () {
      refreshTaskDrawer();
    });

  var taskRetrySyncBtn = $("taskRetrySyncBtn");
  if (taskRetrySyncBtn)
    taskRetrySyncBtn.addEventListener("click", function () {
      retryTaskSync();
    });

  var trashCloseBtn = $("trashCloseBtn");
  if (trashCloseBtn)
    trashCloseBtn.addEventListener("click", function () {
      closeTrash();
    });

  var trashMask = $("trashMask");
  if (trashMask)
    trashMask.addEventListener("click", function () {
      closeTrash();
    });

  var emptyTrash = $("emptyTrashBtn");
  if (emptyTrash)
    emptyTrash.addEventListener("click", function () {
      if (
        !confirm("确认清空回收站？（会标记为永久删除，可在“恢复永久删除”撤销）")
      )
        return;
      clearTrashToPurged();
      renderTrash();
      renderList();
      toast("已清空回收站");
    });

  var restorePurged = $("restorePurgedBtn");
  if (restorePurged)
    restorePurged.addEventListener("click", function () {
      if (!confirm("确认恢复永久删除？")) return;
      restoreAllPurged();
      renderTrash();
      renderList();
      toast("已恢复永久删除");
    });

  // Keyboard shortcuts
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") {
      var stageResultsModal = $("stageResultsModal");
      if (stageResultsModal && !isActuallyHidden(stageResultsModal)) {
        closeStageResultsModal();
        return;
      }
      var taskDrawer = $("taskDrawer");
      if (taskDrawer && !taskDrawer.hidden) {
        closeTaskDrawer();
        return;
      }
      var drawer = $("trashDrawer");
      if (drawer && !drawer.hidden) {
        closeTrash();
        return;
      }
      if ($("pageDetail") && !isActuallyHidden($("pageDetail"))) {
        showList();
        return;
      }
      return;
    }

    // global toggles
    if (e.key === "p" || e.key === "P") {
      window.togglePresent();
      return;
    }
    if (e.key === "t" || e.key === "T") {
      window.toggleTheme();
      return;
    }

    // section nav only when detail visible
    var detailVisible =
      $("pageDetail") && !isActuallyHidden($("pageDetail"));
    if (!detailVisible) return;

    if (
      e.key === "j" ||
      e.key === "J" ||
      e.key === "ArrowDown" ||
      e.key === "ArrowRight"
    ) {
      e.preventDefault();
      navSection(1);
    } else if (
      e.key === "k" ||
      e.key === "K" ||
      e.key === "ArrowUp" ||
      e.key === "ArrowLeft"
    ) {
      e.preventDefault();
      navSection(-1);
    }
  });
}

function navSection(delta) {
  var nodes = document.querySelectorAll(".rail-node[data-sec]");
  if (!nodes || !nodes.length) return;
  var current = document.querySelector(".rail-node.is-active");
  var idx = current ? Array.prototype.indexOf.call(nodes, current) : 0;
  var next = Math.max(0, Math.min(nodes.length - 1, idx + delta));
  var secId = nodes[next].getAttribute("data-sec");
  if (secId) window.jumpToSec(secId);
}

window.addEventListener("popstate", function () {
  var qs = new URLSearchParams(location.search || "");
  var vid = qs.get("vid") || "";
  var taskId = qs.get("taskId") || "";

  TASKS.focusedTaskId = taskId;
  TASKS.detailTaskId = taskId;

  if (vid) {
    openDetailByVid(vid, { skipHistory: true }).then(function () {
      if (taskId) openTaskDrawer(taskId, { keepVid: true, skipHistory: true });
      else closeTaskDrawer(true);
    });
    return;
  }

  showList(true);
  if (taskId) openTaskDrawer(taskId, { keepVid: false, skipHistory: true });
  else closeTaskDrawer(true);
});

// ── Boot ──
(function main() {
  if (SharedUI && SharedUI.initPage) SharedUI.initPage({ hotkeys: false });
  else {
    applyThemeFromStorage();
    applyPresentFromStorage();
  }

  loadAuth(); // 加载登录态
  loadTrashState();
  updateTrashBtnCount();
  bindControls();
  initTaskStream();
  ensureCoverageTooltipEl();
  window.addEventListener("scroll", function () {
    if (COVERAGE_TOOLTIP_UI.activeAnchor) positionCoverageTooltip(COVERAGE_TOOLTIP_UI.activeAnchor);
  }, true);
  window.addEventListener("resize", function () {
    if (COVERAGE_TOOLTIP_UI.activeAnchor) positionCoverageTooltip(COVERAGE_TOOLTIP_UI.activeAnchor);
  }, { passive: true });
  loadList();

  window.addEventListener("beforeunload", function () {
    stopTaskSse();
    stopTaskPolling();
    if (TASKS.listRefreshTimer) {
      clearTimeout(TASKS.listRefreshTimer);
      TASKS.listRefreshTimer = null;
    }
  });
})();
