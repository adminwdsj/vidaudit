/* ── report-list.js ── */
/* globals: marked */
'use strict';

var BASE = 'reports';

// Data
var ALL = [];          // full objects
var LIST = [];         // list summary
var CUR = null;

// UI State
var UI = {
  query: '',
  sort: 'added_desc',
  sortKey: 'added',
  sortDir: 'desc',
  audience: 'all',
  audienceTags: [],
  issueRange: 'all',
  typeTags: [],
  pageSize: 8,
  page: 1,
  totalPages: 1,
  listReady: false,
  loading: false,
  lastError: ''
};

// Auth (local demo)
var AUTH_KEY = 'audit_auth_v1';
var META_KEY = 'audit_report_meta_v1';
var CURRENT_USER = null; // { username, role }

function loadAuth() {
  try {
    var raw = localStorage.getItem(AUTH_KEY);
    if (raw) CURRENT_USER = JSON.parse(raw);
  } catch (e) { CURRENT_USER = null; }
  updateAuthUI();
}

function saveAuth(user) {
  CURRENT_USER = user;
  if (user) localStorage.setItem(AUTH_KEY, JSON.stringify(user));
  else localStorage.removeItem(AUTH_KEY);
  updateAuthUI();
  // refresh list after auth change
  if (typeof renderList === 'function') {
    UI.page = 1;
    renderList();
  }
}

function updateAuthUI() {
  var btn = $('userBtn');
  var nameEl = $('userName');
  var iconEl = $('userIcon');
  if (!btn || !nameEl || !iconEl) return;
  if (CURRENT_USER && CURRENT_USER.username) {
    nameEl.textContent = CURRENT_USER.username;
    iconEl.textContent = CURRENT_USER.role === 'admin' ? '&#128081;' : (CURRENT_USER.role === 'manager' ? '&#128188;' : '&#128100;');
  } else {
    nameEl.textContent = '未登录';
    iconEl.textContent = '&#128100;';
  }
}

function toggleAuthModal() {
  var modal = $('authModal');
  var mask = $('authMask');
  if (!modal || !mask) return;
  var isOpen = modal.style.display !== 'none';
  if (isOpen) {
    modal.style.display = 'none';
    mask.style.display = 'none';
  } else {
    if (CURRENT_USER) {
      $('authUsername').value = CURRENT_USER.username || '';
      $('authRole').value = CURRENT_USER.role || 'user';
    } else {
      $('authUsername').value = '';
      $('authRole').value = 'user';
    }
    modal.style.display = '';
    mask.style.display = '';
  }
}

function closeAuthModal(event) {
  if (event && event.target !== event.currentTarget) return;
  var modal = $('authModal');
  var mask = $('authMask');
  if (modal) modal.style.display = 'none';
  if (mask) mask.style.display = 'none';
}

function confirmAuth() {
  var username = $('authUsername').value.trim();
  var role = $('authRole').value;
  if (!username) { toast('请输入用户名', 'error'); return; }
  saveAuth({ username: username, role: role });
  closeAuthModal();
  toast('已切换为: ' + username + ' (' + role + ')', 'success');
}

function logoutAuth() {
  saveAuth(null);
  closeAuthModal();
  toast('已退出登录', 'success');
}

function isAdminOrManager() {
  return CURRENT_USER && (CURRENT_USER.role === 'admin' || CURRENT_USER.role === 'manager');
}

function canViewReport(vid) {
  if (isAdminOrManager()) return true;
  if (!CURRENT_USER || !CURRENT_USER.username) return false;
  var meta = getReportMeta(vid);
  return meta && meta.created_by === CURRENT_USER.username;
}

function getReportMeta(vid) {
  try {
    var raw = localStorage.getItem(META_KEY);
    var all = raw ? JSON.parse(raw) : {};
    return all[vid] || null;
  } catch (e) { return null; }
}

// Trash / Purge (local, user-scoped)
function getTrashKey() {
  return TRASH_KEY + (CURRENT_USER && CURRENT_USER.username ? '::' + CURRENT_USER.username : '');
}
function getPurgedKey() {
  return PURGED_KEY + (CURRENT_USER && CURRENT_USER.username ? '::' + CURRENT_USER.username : '');
}

// Trash / Purge (local)
var TRASH_KEY = 'audit_report_trash_v1';
var PURGED_KEY = 'audit_report_purged_v1';
var TRASH = {};   // { vid: {...} }
var PURGED = {};  // { vid: 1 }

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
  focusedTaskId: '',
  sse: null,
  sseConnected: false,
  sseRetryTimer: null,
  pollTimer: null,
  listRefreshTimer: null
};

// URL 状态，避免重复自动打开详情
var URL_STATE = {
  initialVidHandled: false,
  initialTaskHandled: false
};

// YouTube IFrame API
var ytReady = new Promise(function(resolve) {
  window.onYouTubeIframeAPIReady = resolve;
});
(function() {
  var s = document.createElement('script');
  s.src = 'https://www.youtube.com/iframe_api';
  document.head.appendChild(s);
})();

function $(id) { return document.getElementById(id); }

function toast(msg, type) {
  var el = $('toast');
  if (!el) return;
  el.textContent = msg;
  el.className = 'toast show' + (type ? (' ' + type) : '');
  clearTimeout(el._tid);
  el._tid = setTimeout(function() { el.className = 'toast'; }, 2200);
}

// ── Theme / Present mode ──
function applyThemeFromStorage() {
  var t = localStorage.getItem('theme');
  if (!t) {
    try {
      t = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
    } catch (_) {
      t = 'light';
    }
  }
  document.documentElement.setAttribute('data-theme', t);
}
function applyPresentFromStorage() {
  var p = localStorage.getItem('present');
  document.documentElement.setAttribute('data-mode', p === '1' ? 'present' : '');
  var btn = $('presentBtn');
  if (btn) btn.classList.toggle('active', p === '1');
}
window.toggleTheme = function() {
  var cur = document.documentElement.getAttribute('data-theme') || 'light';
  var next = cur === 'dark' ? 'light' : 'dark';
  document.documentElement.setAttribute('data-theme', next);
  localStorage.setItem('theme', next);
  toast(next === 'dark' ? '已切换到暗色主题' : '已切换到浅色主题');
};
window.togglePresent = function() {
  var cur = localStorage.getItem('present') === '1';
  var next = !cur;
  localStorage.setItem('present', next ? '1' : '0');
  document.documentElement.setAttribute('data-mode', next ? 'present' : '');
  var btn = $('presentBtn');
  if (btn) btn.classList.toggle('active', next);
  toast(next ? '已开启演示模式' : '已关闭演示模式');
};

// ── Utilities ──
function fmtN(n) {
  if (n == null || n === '' || n === 0) return '—';
  n = +n;
  if (!Number.isFinite(n)) return '—';
  if (n >= 1e9) return (n / 1e9).toFixed(1) + 'B';
  if (n >= 1e6) return (n / 1e6).toFixed(1) + 'M';
  if (n >= 1e3) return (n / 1e3).toFixed(1) + 'K';
  return n.toLocaleString();
}
function fmtDur(s) {
  if (!s) return '—';
  s = +s;
  var h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), ss = Math.floor(s % 60);
  if (h) return h + ':' + String(m).padStart(2, '0') + ':' + String(ss).padStart(2, '0');
  return m + ':' + String(ss).padStart(2, '0');
}
function fmtDate(d) {
  if (!d || String(d).length !== 8) return '—';
  d = String(d);
  return d.slice(0, 4) + '-' + d.slice(4, 6) + '-' + d.slice(6, 8);
}
function daysSince(d) {
  if (!d || String(d).length !== 8) return 0;
  d = String(d);
  var t = new Date(d.slice(0, 4) + '-' + d.slice(4, 6) + '-' + d.slice(6, 8));
  return Math.max(1, Math.floor((Date.now() - t) / 864e5));
}
function likeRate(l, v) { return (!v || !l) ? '—' : ((l / v) * 100).toFixed(2) + '%'; }
function normalizeScoreText(s) {
  var t = String(s == null ? '' : s).trim().toUpperCase();
  return t || '—';
}
function scoreGrade(s) {
  var m = normalizeScoreText(s).match(/SSS|S|[A-F][+-]?/);
  return m ? m[0] : '—';
}
function scoreLetter(s) {
  var grade = scoreGrade(s);
  return grade === '—' ? '—' : grade.charAt(0);
}
function scoreClass(s) {
  var letter = scoreLetter(s);
  return letter === '—' ? 'score-B' : ('score-' + letter);
}
function isTextVid(vid) {
  return String(vid || '').indexOf('txt_') === 0;
}
function thumbUrl(vid) {
  if (isTextVid(vid)) return 'assets/icons/icon-data.svg';
  return 'https://i.ytimg.com/vi/' + vid + '/hqdefault.jpg';
}
function esc(s) {
  return String(s == null ? '' : s)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}
function normalize(s) { return String(s || '').toLowerCase().trim(); }
function splitAudience(raw) {
  return String(raw || '')
    .split(/[\/,,，;；、\s]+/)
    .map(function(x) { return x.trim(); })
    .filter(Boolean);
}

function parseTaskTime(value) {
  if (!value) return 0;
  var t = Date.parse(value);
  return Number.isFinite(t) ? t : 0;
}

function parseTaskProgress(value) {
  var n = parseInt(value, 10);
  if (!Number.isFinite(n)) n = 0;
  return Math.max(0, Math.min(100, n));
}

function taskStatusText(status) {
  var s = String(status || '').toLowerCase();
  if (s === 'queued') return '排队中';
  if (s === 'running') return '进行中';
  if (s === 'completed') return '已完成';
  if (s === 'failed') return '失败';
  return '未知';
}

function taskStageText(stage) {
  var s = String(stage || '').toLowerCase();
  if (!s) return '准备中';
  if (s === 'queued') return '等待调度';
  if (s === 'starting') return '启动中';
  if (s === 'step0') return 'Step0 字幕';
  if (s === 'step1') return 'Step1 分析';
  if (s === 'step2') return 'Step2 决策';
  if (s === 'step3') return 'Step3 蒸馏';
  if (s === 'write_report') return '写入报告';
  if (s === 'sync_assets') return '同步前端';
  if (s === 'completed') return '任务完成';
  if (s === 'failed') return '执行失败';
  return stage;
}

function normalizeTask(raw) {
  if (!raw || !raw.task_id) return null;
  var status = String(raw.status || 'queued').toLowerCase();
  if (!/^(queued|running|completed|failed)$/.test(status)) status = 'queued';

  var task = {
    task_id: String(raw.task_id),
    vid: String(raw.vid || ''),
    type: String(raw.type || '').toLowerCase() === 'text' ? 'text' : 'video',
    title: String(raw.title || raw.vid || raw.task_id),
    status: status,
    progress: parseTaskProgress(raw.progress),
    stage: String(raw.stage || status),
    line: String(raw.line || raw.last_line || ''),
    error: String(raw.error || ''),
    created_at: raw.created_at || '',
    started_at: raw.started_at || '',
    finished_at: raw.finished_at || '',
    updated_at: raw.updated_at || raw.created_at || ''
  };

  if (task.status === 'completed') {
    task.progress = 100;
    task.stage = 'completed';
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
  TASKS.items.sort(function(a, b) { return taskSortValue(b) - taskSortValue(a); });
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

  TASKS.items.sort(function(a, b) { return taskSortValue(b) - taskSortValue(a); });
  if (TASKS.items.length > TASKS.limit) {
    TASKS.items = TASKS.items.slice(0, TASKS.limit);
    var nextMap = {};
    for (var i = 0; i < TASKS.items.length; i++) nextMap[TASKS.items[i].task_id] = TASKS.items[i];
    TASKS.map = nextMap;
  }
}

function isTaskReady(task) {
  if (!task || !task.vid) return false;
  return LIST.some(function(v) { return v.vid === task.vid; });
}

// 将进行中的任务直接混入列表顶部，避免额外面板
function buildInlineTaskItems() {
  var items = [];
  for (var i = 0; i < TASKS.items.length; i++) {
    var task = TASKS.items[i];
    if (!task || !task.task_id) continue;
    if (task.vid && (isTrashed(task.vid) || isPurged(task.vid))) continue;
    if (task.status === 'completed' && isTaskReady(task)) continue;
    items.push(task);
  }
  items.sort(function(a, b) { return taskSortValue(b) - taskSortValue(a); });
  return items;
}

function renderInlineTaskCard(task) {
  var pct = parseTaskProgress(task.progress);
  var statusText = taskStatusText(task.status);
  var stageText = (task.status === 'completed' && !isTaskReady(task)) ? '等待入列' : taskStageText(task.stage);
  var typeText = task.type === 'text' ? '文本任务' : '视频任务';
  var thumb = task.vid ? thumbUrl(task.vid) : 'assets/icons/icon-data.svg';
  var createdText = fmtDt(task.created_at);
  var dateText = createdText && createdText !== '—' ? ('提交 ' + createdText) : '刚刚提交';
  var lineText = task.line || (task.status === 'failed'
    ? (task.error || '任务执行失败，请稍后重试')
    : (task.status === 'completed' ? '报告已生成，正在同步到列表…' : '任务已提交，正在处理中…'));
  var taskStateClass = String(task.status || '').toLowerCase();
  var cls = 'vid-card vid-card-task task-' + esc(taskStateClass);
  if (TASKS.focusedTaskId && task.task_id === TASKS.focusedTaskId) cls += ' task-focused';

  return '<div class="' + cls + '" role="button" tabindex="0" data-task-id="' + esc(task.task_id) + '" aria-label="查看任务 ' + esc(task.title || task.vid || task.task_id) + '">'
    + '<div class="task-score-float">' + pct + '%</div>'
    + '<div class="thumb thumb-task">'
    +   '<img src="' + esc(thumb) + '" alt="" loading="lazy">'
    +   '<div class="thumb-overlay"></div>'
    +   '<div class="dur-badge">' + esc(typeText) + '</div>'
    +   '<div class="hitrate-badge none">' + esc(statusText) + '</div>'
    + '</div>'
    + '<div class="vid-info">'
    +   '<div class="card-headline">'
    +     '<div class="title-wrap">'
    +       '<div class="title-zh">' + esc(task.title || task.vid || task.task_id) + '</div>'
    +       '<div class="title-en">' + esc(task.vid || task.task_id) + '</div>'
    +     '</div>'
    +     '<span class="task-pill">' + esc(typeText) + '</span>'
    +   '</div>'
    +   '<div class="channel-row">'
    +     '<span>' + esc(stageText) + '</span><span class="dot">·</span><span>' + esc(dateText) + '</span>'
    +   '</div>'
    +   '<div class="task-inline-progress-row">'
    +     '<span class="task-status">' + esc(statusText) + '</span>'
    +     '<span class="task-progress">' + pct + '%</span>'
    +   '</div>'
    +   '<div class="task-progress-track"><div class="task-progress-bar" style="width:' + pct + '%"></div></div>'
    +   '<div class="oneliner oneliner-task">' + esc(lineText) + '</div>'
    +   (task.status === 'failed' && task.error ? ('<div class="task-error">' + esc(task.error) + '</div>') : '')
    +   '<div class="tags">'
    +     '<span class="tag task-tag">' + esc(statusText) + '</span>'
    +     '<span class="tag task-tag">' + esc(stageText) + '</span>'
    +   '</div>'
    + '</div>'
    + '</div>';
}

function focusTaskInList(taskId) {
  TASKS.focusedTaskId = taskId || '';
  var task = TASKS.map[TASKS.focusedTaskId || ''];
  if (task && task.vid && task.status === 'completed' && isTaskReady(task)) {
    openDetailByVid(task.vid);
    return;
  }
  renderList();
}

function scheduleListReload(delay) {
  if (TASKS.listRefreshTimer) clearTimeout(TASKS.listRefreshTimer);
  TASKS.listRefreshTimer = setTimeout(function() {
    loadList();
  }, Math.max(800, delay || 1200));
}

function maybeOpenTaskReport(task) {
  if (!task || !task.vid) return;
  if (task.status !== 'completed') return;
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
  TASKS.pollTimer = setInterval(function() {
    fetchTasks(false);
  }, 5000);
}

function stopTaskSse() {
  if (TASKS.sseRetryTimer) {
    clearTimeout(TASKS.sseRetryTimer);
    TASKS.sseRetryTimer = null;
  }
  if (TASKS.sse) {
    try { TASKS.sse.close(); } catch (_) {}
    TASKS.sse = null;
  }
  TASKS.sseConnected = false;
}

function connectTaskSse() {
  stopTaskSse();
  var es;
  try {
    es = new EventSource('/api/tasks/events');
  } catch (_) {
    startTaskPolling();
    return;
  }

  TASKS.sse = es;

  es.onopen = function() {
    TASKS.sseConnected = true;
    stopTaskPolling();
    renderList();
  };

  es.onmessage = function(ev) {
    if (!ev || !ev.data) return;
    try {
      var data = JSON.parse(ev.data);
      if (data && data.type === 'snapshot' && Array.isArray(data.tasks)) {
        updateTaskStore(data.tasks);
        renderList();
        return;
      }
      upsertTask(data);
      renderList();
      var task = TASKS.map[(data && data.task_id) || ''];
      if (task) {
        if (task.status === 'completed') scheduleListReload(1200);
        maybeOpenTaskReport(task);
      }
    } catch (_) {}
  };

  es.onerror = function() {
    TASKS.sseConnected = false;
    renderList();
    try { es.close(); } catch (_) {}
    TASKS.sse = null;
    startTaskPolling();
    if (!TASKS.sseRetryTimer) {
      TASKS.sseRetryTimer = setTimeout(function() {
        TASKS.sseRetryTimer = null;
        connectTaskSse();
      }, 3000);
    }
  };
}

async function fetchTasks(showErrorToast) {
  try {
    var data = await fetch('/api/tasks?limit=' + TASKS.limit + '&_=' + Date.now(), { cache: 'no-store' }).then(function(r) {
      if (!r.ok) throw new Error('HTTP ' + r.status);
      return r.json();
    });
    var items = (data && data.tasks) || [];
    updateTaskStore(items);
    renderList();

    for (var i = 0; i < TASKS.items.length; i++) {
      if (TASKS.items[i].status === 'completed') {
        scheduleListReload(1600);
        break;
      }
    }
  } catch (e) {
    if (showErrorToast) toast('任务加载失败：' + (e.message || e), 'error');
  }
}

function initTaskStream() {
  var qs = new URLSearchParams(location.search || '');
  TASKS.focusedTaskId = qs.get('taskId') || '';
  connectTaskSse();
  fetchTasks(false);
  startTaskPolling();
}

// Views tiers
function getTierLevel(n, t1, t2, t3) {
  if (!n || !Number.isFinite(+n)) return 0;
  if (n >= t3) return 3;
  if (n >= t2) return 2;
  if (n >= t1) return 1;
  return 0;
}
function getViewsTier(n) { return getTierLevel(n, 500000, 2000000, 5000000); }
function getDailyTier(n) { return getTierLevel(n, 100000, 500000, 1000000); }

function hotBadge(level) {
  return level >= 3 ? '<span class="pill mid">爆款</span>' : '';
}

function nowIso() { return new Date().toISOString(); }
function fmtDt(iso) {
  if (!iso) return '—';
  var d = new Date(iso);
  if (isNaN(d.getTime())) return '—';
  return d.toLocaleString();
}
function countObj(o) { return Object.keys(o || {}).length; }
function isTrashed(vid) { return !!TRASH[vid]; }
function isPurged(vid) { return !!PURGED[vid]; }

function loadTrashState() {
  var tk = getTrashKey();
  var pk = getPurgedKey();
  try { TRASH = JSON.parse(localStorage.getItem(tk) || '{}') || {}; } catch (_) { TRASH = {}; }
  try { PURGED = JSON.parse(localStorage.getItem(pk) || '{}') || {}; } catch (_) { PURGED = {}; }
}
function saveTrashState() {
  var tk = getTrashKey();
  var pk = getPurgedKey();
  localStorage.setItem(tk, JSON.stringify(TRASH));
  localStorage.setItem(pk, JSON.stringify(PURGED));
}
function updateTrashBtnCount() {
  var btn = $('trashBtn');
  if (!btn) return;
  btn.textContent = '回收站（' + countObj(TRASH) + '）';
}
function markRemoved(v) {
  if (!v || !v.vid) return;
  TRASH[v.vid] = {
    vid: v.vid,
    titleZh: v.titleZh || '',
    titleEn: v.titleEn || v.vid,
    channel: v.channel || '',
    deletedAt: nowIso()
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
  try { return JSON.parse(m[1]); } catch (e) { return {}; }
}
function parsePipelineModels(md) {
  var m = md.match(/<!--pipeline-models:(.*?)-->/);
  if (!m) return {};
  try { return JSON.parse(m[1]); } catch (e) { return {}; }
}

function getModelForSection(secType, pipelineModels, itemCoverModel) {
  if (secType === 'cover' && itemCoverModel) {
    return String(itemCoverModel).split('@')[0] || '';
  }
  if (!pipelineModels || !Object.keys(pipelineModels).length) return '';
  var map = {
    'conclusion': 'step3',
    'story_overview': 'step3',
    'story_experience': 'step3',
    'highlights': 'step1_a',
    'diagnosis': 'step1_a',
    'insights': 'step3',
    'reference': 'step3',
    'audience': 'step3',
    'data': 'step3',
    'route': 'step3',
    'fix': 'step1_a',
    'combo': 'step1_a',
    'bonus': 'step1_a',
    'title': 'step3',
    'tags': 'step3',
    'patterns': 'step1_a',
    'cover': 'cover',
    'default': 'step3'
  };
  var stageKey = map[secType] || 'step3';
  var val = pipelineModels[stageKey] || '';
  return val.split('@')[0] || '';
}

function parseOneliner(md) {
  var m = md.match(/## 快速定位\s*\n+(.+)/) || md.match(/## 一句话结论\s*\n+(.+)/);
  return m ? m[1].trim() : '';
}

function scoreRank(score) {
  if (!score || score === '—') return -9999;
  var s = String(score).trim().toUpperCase();
  var directMap = {
    SSS: 99,
    S: 90,
    A: 80,
    B: 70,
    C: 60,
    D: 50
  };
  if (Object.prototype.hasOwnProperty.call(directMap, s)) return directMap[s];
  var base = s.charCodeAt(0);
  if (base < 65 || base > 90) return -9999;
  var letter = 90 - base;
  var bonus = 0;
  if (s.indexOf('+') >= 0) bonus = 0.3;
  if (s.indexOf('-') >= 0) bonus = -0.3;
  return letter + bonus;
}

function issueOk(v) {
  if (UI.issueRange === 'all') return true;
  var n = v.issues || 0;
  if (UI.issueRange === '0') return n === 0;
  if (UI.issueRange === '1-2') return n >= 1 && n <= 2;
  if (UI.issueRange === '3+') return n >= 3;
  return true;
}
function audienceOk(v) {
  // 兼容旧的单选模式 + 新的多选标签
  if (UI.audienceTags && UI.audienceTags.length > 0) {
    var items = splitAudience(v.audience).map(normalize);
    return UI.audienceTags.some(function(t) { return items.indexOf(normalize(t)) >= 0; });
  }
  if (UI.audience === 'all') return true;
  var items = splitAudience(v.audience).map(normalize);
  return items.indexOf(normalize(UI.audience)) >= 0;
}
function typeOk(v) {
  if (!UI.typeTags || UI.typeTags.length === 0) return true;
  var aud = String(v.audience || '');
  return UI.typeTags.some(function(t) {
    return aud.indexOf(t) >= 0;
  });
}
function ownerOk(v) {
  if (isAdminOrManager()) return true;
  if (!CURRENT_USER || !CURRENT_USER.username) return true; // 未登录时显示全部（便于 Demo）
  return canViewReport(v.vid);
}
function queryOk(v) {
  var q = normalize(UI.query);
  if (!q) return true;
  var hay = [v.titleZh, v.titleEn, v.channel, v.oneliner, v.audience].map(normalize).join(' ');
  return hay.indexOf(q) >= 0;
}

function applySort(list) {
  var sortKey = UI.sortKey || 'added';
  var sortDir = UI.sortDir || 'desc';

  function toEpoch(v) {
    if (!v) return 0;
    var s = String(v);
    if (/^\d{8}$/.test(s)) {
      var d = new Date(s.slice(0, 4) + '-' + s.slice(4, 6) + '-' + s.slice(6, 8));
      return isNaN(d.getTime()) ? 0 : d.getTime();
    }
    var t = new Date(s).getTime();
    return isNaN(t) ? 0 : t;
  }

  var out = list.slice();
  out.sort(function(a, b) {
    var av, bv;
    if (sortKey === 'views') {
      av = a.views || 0; bv = b.views || 0;
    } else if (sortKey === 'score') {
      av = scoreRank(a.score); bv = scoreRank(b.score);
    } else if (sortKey === 'issues') {
      av = a.issues || 0; bv = b.issues || 0;
    } else if (sortKey === 'upload') {
      av = toEpoch(a.uploadDate || '');
      bv = toEpoch(b.uploadDate || '');
    } else if (sortKey === 'added') {
      var ma = getReportMeta(a.vid); var mb = getReportMeta(b.vid);
      av = toEpoch((ma && ma.submitted_at) ? ma.submitted_at : (a.uploadDate || ''));
      bv = toEpoch((mb && mb.submitted_at) ? mb.submitted_at : (b.uploadDate || ''));
    } else {
      av = 0; bv = 0;
    }
    var cmp = av - bv;
    return sortDir === 'desc' ? -cmp : cmp;
  });
  return out;
}

function computeList() {
  var filtered = LIST.filter(function(v) {
    if (isTrashed(v.vid) || isPurged(v.vid)) return false;
    return queryOk(v) && audienceOk(v) && typeOk(v) && issueOk(v) && ownerOk(v);
  });
  return applySort(filtered);
}

function updateCountLabel(reportTotal, taskCount, page, totalPages) {
  var label = $('countLabel');
  if (!label) return;
  if (!UI.listReady && taskCount <= 0) {
    label.textContent = '加载中…';
    return;
  }
  if (!UI.listReady && taskCount > 0) {
    label.textContent = '报告加载中，进行中任务 ' + taskCount + ' 个';
    return;
  }
  var extra = taskCount > 0 ? ('，进行中任务 ' + taskCount + ' 个') : '';
  label.textContent = '共 ' + reportTotal + ' 个报告，第 ' + page + '/' + totalPages + ' 页' + extra;
}

function setLoading(text) {
  var el = $('loadingLabel');
  if (!el) return;
  el.textContent = text || '';
}

function renderAudienceOptions(list) {
  var sel = $('audienceSelect');
  if (!sel) return;
  var set = {};
  list.forEach(function(v) {
    var items = splitAudience(v.audience);
    for (var i = 0; i < items.length; i++) set[items[i]] = true;
  });
  var opts = Object.keys(set).sort(function(a, b) { return a.localeCompare(b); });
  var cur = UI.audience;
  sel.innerHTML = ['<option value="all">全部</option>'].concat(opts.map(function(a) {
    return '<option value="' + esc(a) + '">' + esc(a) + '</option>';
  })).join('');
  if (opts.indexOf(cur) >= 0 || cur === 'all') sel.value = cur;
  else { sel.value = 'all'; UI.audience = 'all'; }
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
  return ranges.length ? (hitCount / ranges.length) : null;
}
function resolveHitRate(v) {
  if (v && Number.isFinite(v.hitRate)) return v.hitRate;
  if (v && v.cal && Number.isFinite(v.cal.hit_rate)) return v.cal.hit_rate;
  var estimated = estimateHitRate(v);
  return Number.isFinite(estimated) ? estimated : null;
}

function renderList() {
  var reports = computeList();
  var taskItems = buildInlineTaskItems().map(function(task) { return { __kind: 'task', data: task }; });
  var displayList = taskItems.concat(reports.map(function(v) { return { __kind: 'report', data: v }; }));
  var totalCards = displayList.length;
  UI.totalPages = Math.max(1, Math.ceil(totalCards / UI.pageSize));
  if (UI.page > UI.totalPages) UI.page = 1;
  var start = (UI.page - 1) * UI.pageSize;
  var end = start + UI.pageSize;
  var visible = displayList.slice(start, end);
  updateCountLabel(reports.length, taskItems.length, UI.page, UI.totalPages);

  var el = $('vidList');
  if (!el) return;

  if (!UI.listReady && !taskItems.length) {
    el.innerHTML = '<div class="empty">加载中…</div>';
    return;
  }
  if (UI.lastError && !totalCards) {
    el.innerHTML = '<div class="empty">加载失败：' + esc(UI.lastError) + '</div>';
    return;
  }
  if (!totalCards) {
    el.innerHTML = '<div class="empty">没有匹配的报告</div>';
    return;
  }

  var html = '';
  for (var i = 0; i < visible.length; i++) {
    var item = visible[i];
    if (item && item.__kind === 'task') {
      html += renderInlineTaskCard(item.data);
      continue;
    }

    var v = item && item.data ? item.data : item;
    var viewsTier = getViewsTier(v.views);
    var dailyTier = getDailyTier(v.dailyViews);

    var cardHitRate = resolveHitRate(v);
    var cardHitText = cardHitRate == null ? '命中率 —' : ('命中率 ' + Math.round(cardHitRate * 100) + '%');
    var cardHitClass = 'none';
    if (cardHitRate != null) {
      if (cardHitRate >= 0.5) cardHitClass = 'good';
      else if (cardHitRate >= 0.3) cardHitClass = 'mid';
      else cardHitClass = 'bad';
    }

    var isText = isTextVid(v.vid);
    var metaInfo = getReportMeta(v.vid) || {};
    var addedAt = metaInfo && metaInfo.submitted_at ? fmtDt(metaInfo.submitted_at) : '';
    if (addedAt === '—') addedAt = '';
    var dateLabel = addedAt ? ('添加 ' + addedAt) : ('发布 ' + fmtDate(v.uploadDate));
    html += '<div class="vid-card" role="button" tabindex="0" data-vid="' + esc(v.vid) + '" aria-label="打开报告 ' + esc(v.titleZh || v.titleEn || v.vid) + '">' +
      '<div class="score-float ' + scoreClass(v.score) + '">' + esc(scoreLetter(v.score)) + '</div>' +
      '<div class="thumb">' +
        '<img src="' + thumbUrl(v.vid) + '" alt="" loading="lazy">' +
        '<div class="thumb-overlay"></div>' +
        '<div class="dur-badge">' + fmtDur(v.duration) + '</div>' +
        '<div class="hitrate-badge ' + cardHitClass + '">' + esc(cardHitText) + '</div>' +
      '</div>' +
      '<div class="vid-info">' +
        '<div class="card-headline">' +
          '<div class="title-wrap">' +
            (v.titleZh ? '<div class="title-zh">' + esc(v.titleZh) + '</div>' : '<div class="title-zh">' + esc(v.titleEn || v.vid) + '</div>') +
            '<div class="title-en">' + esc(v.titleEn || v.vid) + '</div>' +
          '</div>' +
          '<button class="mini-del" type="button" data-del="' + esc(v.vid) + '" aria-label="删除报告"><img src="assets/icons/trash.svg" alt="" /></button>' +
        '</div>' +
        '<div class="channel-row">' +
          '<span>' + esc(v.channel || (isText ? '文本输入' : '—')) + '</span><span class="dot">·</span><span>' + esc(dateLabel) + '</span>' +
        '</div>' +
        '<div class="stats-row">' +
          '<span>▶ <span class="val">' + fmtN(v.views) + '</span></span>' + hotBadge(viewsTier) +
          '<span>👍 <span class="val">' + fmtN(v.likes) + '</span></span>' +
          '<span>💬 <span class="val">' + fmtN(v.comments) + '</span></span>' +
          '<span>📈 日均 <span class="daily">' + fmtN(v.dailyViews) + '</span></span>' + hotBadge(dailyTier) +
          '<span>❤️ <span class="like-rate">' + likeRate(v.likes, v.views) + '</span></span>' +
          (metaInfo && metaInfo.text_length ? '<span>📝 字数 <span class="val">' + esc(String(metaInfo.text_length)) + '</span></span>' : '') +
        '</div>' +
        '<div class="oneliner">' + esc(v.oneliner || '—') + '</div>' +
        '<div class="tags">' +
          splitAudience(v.audience).map(function(a) { return '<span class="tag aud">' + esc(a) + '</span>'; }).join('') +
          ('<span class="tag issues">' + (v.issues || 0) + ' 个改进点</span>') +
        '</div>' +
      '</div>' +
    '</div>';
  }

  el.innerHTML = html;

  var cards = el.querySelectorAll('.vid-card');
  for (var j = 0; j < cards.length; j++) {
    cards[j].addEventListener('click', function(e) {
      if (e.target && e.target.closest && e.target.closest('[data-del]')) return;
      var tid = this.getAttribute('data-task-id');
      if (tid) {
        focusTaskInList(tid);
        return;
      }
      openDetailByVid(this.getAttribute('data-vid'));
    });
    cards[j].addEventListener('keydown', function(e) {
      if (e.key !== 'Enter' && e.key !== ' ') return;
      if (e.target && e.target.closest && e.target.closest('[data-del]')) return;
      e.preventDefault();
      var tid = this.getAttribute('data-task-id');
      if (tid) {
        focusTaskInList(tid);
        return;
      }
      openDetailByVid(this.getAttribute('data-vid'));
    });
  }

  var delBtns = el.querySelectorAll('[data-del]');
  for (var k = 0; k < delBtns.length; k++) {
    delBtns[k].addEventListener('click', function(e) {
      e.stopPropagation();
      deleteReportByVid(this.getAttribute('data-del'));
    });
  }

  renderPager(totalCards);
}

function renderPager(total) {
  var container = $('listMetaRight');
  if (!container) return;
  if (total === 0) { container.innerHTML = ''; return; }
  var p = UI.page;
  var tp = UI.totalPages;
  var html = '';
  html += '<button class="btn sm" ' + (p <= 1 ? 'disabled' : 'onclick="goToPage(' + (p - 1) + ')"') + '>上一页</button>';
  html += '<span class="pager-info">' + p + ' / ' + tp + '</span>';
  html += '<button class="btn sm" ' + (p >= tp ? 'disabled' : 'onclick="goToPage(' + (p + 1) + ')"') + '>下一页</button>';
  html += '<select class="pager-size" onchange="changePageSize(this.value)">';
  [4, 8, 12, 20, 50].forEach(function(sz) {
    html += '<option value="' + sz + '"' + (UI.pageSize === sz ? ' selected' : '') + '>' + sz + '/页</option>';
  });
  html += '</select>';
  container.innerHTML = html;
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
  var lines = text.split('\n'), result = [];
  for (var i = 0; i < lines.length; i++) {
    var m = lines[i].match(/^\[(\d{1,3}):(\d{2})\]\s*(.+)/);
    if (m) result.push({ sec: parseInt(m[1]) * 60 + parseInt(m[2]), text: m[3].trim() });
  }
  return result;
}

// ── Sections ──
var SEC_MAP = [
  // 新版教育型报告结构（优先匹配）
  { re: /快速定位|一句话结论/, type: 'conclusion', icon: '<svg class="sec-icon-svg" viewBox="0 0 24 24" fill="none"><path d="M9 21h6M12 21v-4M12 3a7 7 0 0 1 7 7c0 2.38-1.19 4.47-3 5.74V17a1 1 0 0 1-1 1H9a1 1 0 0 1-1-1v-1.26C6.19 14.47 5 12.38 5 10a7 7 0 0 1 7-7z" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>' },
  { re: /故事速览/, type: 'story_overview', icon: '<svg class="sec-icon-svg" viewBox="0 0 24 24" fill="none"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/><path d="M6.5 2H20v18H6.5A2.5 2.5 0 0 1 4 17.5v-13A2.5 2.5 0 0 1 6.5 2z" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/></svg>' },
  { re: /故事线\s*[×xX]\s*观众体验|故事线.*观众体验/, type: 'story_experience', icon: '<svg class="sec-icon-svg" viewBox="0 0 24 24" fill="none"><path d="M3 12h4l3-8 4 16 3-8h4" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>' },
  { re: /亮点深拆|精彩段落/, type: 'highlights', icon: '<svg class="sec-icon-svg" viewBox="0 0 24 24" fill="none"><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2" stroke="#fbbf24" stroke-width="1.5" stroke-linejoin="round"/></svg>' },
  { re: /问题诊断|最佳改法/, type: 'diagnosis', icon: '<svg class="sec-icon-svg" viewBox="0 0 24 24" fill="none"><circle cx="12" cy="12" r="9" stroke="currentColor" stroke-width="1.5"/><path d="M12 8v5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/><circle cx="12" cy="16.5" r="1" fill="currentColor"/></svg>' },
  { re: /可复用的认知|锦上添花/, type: 'insights', icon: '<svg class="sec-icon-svg" viewBox="0 0 24 24" fill="none"><path d="M12 3l2.7 5.5L21 9.3l-4.5 4.3L17.6 21 12 18l-5.6 3 1.1-7.4L3 9.3l6.3-.8L12 3z" stroke="#a855f7" stroke-width="1.5" stroke-linejoin="round"/></svg>' },
  { re: /延伸参考/, type: 'reference', icon: '<svg class="sec-icon-svg" viewBox="0 0 24 24" fill="none"><path d="M10 13a5 5 0 0 0 7.07 0l2.83-2.83a5 5 0 1 0-7.07-7.07L11 5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/><path d="M14 11a5 5 0 0 0-7.07 0L4.1 13.83a5 5 0 0 0 7.07 7.07L13 19" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>' },

  // 旧版结构兼容
  { re: /目标观众/, type: 'audience', icon: '<svg class="sec-icon-svg" viewBox="0 0 24 24" fill="none"><circle cx="9" cy="7" r="4" stroke="currentColor" stroke-width="1.5"/><path d="M3 21v-2a4 4 0 0 1 4-4h4a4 4 0 0 1 4 4v2" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>' },
  { re: /数据解读/, type: 'data', icon: '<svg class="sec-icon-svg" viewBox="0 0 24 24" fill="none"><path d="M3 20h18M3 20l4-12h10l4 12M7 12l2 6 2-6 2 6 2-6" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>' },
  { re: /内核路线/, type: 'route', icon: '<svg class="sec-icon-svg" viewBox="0 0 24 24" fill="none"><path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z" stroke="currentColor" stroke-width="1.5"/><circle cx="12" cy="10" r="3" stroke="currentColor" stroke-width="1.5"/></svg>' },
  { re: /推荐组合/, type: 'combo', icon: '<svg class="sec-icon-svg" viewBox="0 0 24 24" fill="none"><rect x="3" y="3" width="18" height="18" rx="2" stroke="currentColor" stroke-width="1.5"/><path d="M8 12h8M12 8v8" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>' },
  { re: /标题备选/, type: 'title', icon: '<svg class="sec-icon-svg" viewBox="0 0 24 24" fill="none"><path d="M20.59 13.41l-7.17 7.17a2 2 0 0 1-2.83 0L2 12V2h10l8.59 8.59a2 2 0 0 1 0 2.82z" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/><path d="M7 7h.01" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>' },
  { re: /选题标签/, type: 'tags', icon: '<svg class="sec-icon-svg" viewBox="0 0 24 24" fill="none"><path d="M20.59 13.41l-7.17 7.17a2 2 0 0 1-2.83 0L2 12V2h10l8.59 8.59a2 2 0 0 1 0 2.82z" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/><path d="M7 7h.01" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>' },
  { re: /好桥段/, type: 'patterns', icon: '<svg class="sec-icon-svg" viewBox="0 0 24 24" fill="none"><rect x="2" y="4" width="20" height="16" rx="2" stroke="currentColor" stroke-width="1.5"/><path d="M2 8h20M8 4v16" stroke="currentColor" stroke-width="1.5"/><circle cx="5" cy="6" r="1" fill="currentColor"/><circle cx="5" cy="12" r="1" fill="currentColor"/><circle cx="5" cy="18" r="1" fill="currentColor"/></svg>' },
  { re: /封面分析|封面评分|第一眼冲击|情绪传达|信息层次|点击欲望|竞品对标|信息缺口|改进建议|情绪与受众|眯眼|UI.*避让|好奇心缺口|情绪.*对比/, type: 'cover', icon: '<svg class="sec-icon-svg" viewBox="0 0 24 24" fill="none"><rect x="3" y="3" width="18" height="18" rx="2" stroke="currentColor" stroke-width="1.5"/><circle cx="8.5" cy="8.5" r="1.5" fill="currentColor"/><path d="M21 15l-5-5L5 21" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>' }
];
function classifySec(t) {
  for (var i = 0; i < SEC_MAP.length; i++) {
    if (SEC_MAP[i].re.test(t)) return SEC_MAP[i];
  }
  return { type: 'default', icon: '📄' };
}

function parseSections(md) {
  var clean = String(md || '').replace(/<!--meta:.*?-->\s*\n?/, '');
  var lines = clean.split('\n'), secs = [], cur = null;
  for (var i = 0; i < lines.length; i++) {
    var hm = lines[i].match(/^## (.+)/);
    if (hm) {
      if (cur) secs.push(cur);
      cur = { title: hm[1].trim(), lines: [] };
    } else if (cur) {
      cur.lines.push(lines[i]);
    }
  }
  if (cur) secs.push(cur);
  return secs;
}

// ── Timestamp links ──
function renderTS(html) {
  html = html.replace(/\[(\d{1,3}:\d{2}(?::\d{2})?(?:\s*[-–]\s*\d{1,3}:\d{2}(?::\d{2})?)?)\]/g,
    '<span class="ts" onclick="seekTS(this)" data-ts="$1">[$1]</span>');
  html = html.replace(/【(\d{1,3}:\d{2}(?::\d{2})?(?:\s*[-–]\s*\d{1,3}:\d{2}(?::\d{2})?)?)】/g,
    '<span class="ts" onclick="seekTS(this)" data-ts="$1">[$1]</span>');
  html = html.replace(/(\d{1,3}:\d{2}(?::\d{2})?\s*[-–]\s*\d{1,3}:\d{2}(?::\d{2})?)/g, function(match, ts, offset, str) {
    var before = str.substring(Math.max(0, offset - 40), offset);
    if (before.indexOf('data-ts="') >= 0 || before.indexOf('seekTS') >= 0) return match;
    return '<span class="ts" onclick="seekTS(this)" data-ts="' + ts + '">[' + ts + ']</span>';
  });
  return html;
}
function tsToSec(ts) {
  var parts = ts.split(/[-–]/)[0].trim().split(':').map(Number);
  if (parts.length === 3) return parts[0] * 3600 + parts[1] * 60 + parts[2];
  return parts[0] * 60 + (parts[1] || 0);
}
window.seekTS = function(el) {
  var sec = tsToSec(el.getAttribute('data-ts'));
  if (CUR && isTextVid(CUR.vid)) {
    toast('文本报告无视频，无法跳转');
    return;
  }
  safeSeek(sec);
};

// ── Data loading ──
async function loadList() {
  UI.loading = true;
  UI.lastError = '';
  UI.listReady = false;
  setLoading('加载报告清单…');
  renderList();

  // optional calibration data
  try {
    calData = await fetch(BASE + '/heatmap-calibration.json?_=' + Date.now()).then(function(r) { return r.ok ? r.json() : null; });
  } catch (e) { calData = null; }

  var calMap = {};
  if (Array.isArray(calData)) {
    for (var ci = 0; ci < calData.length; ci++) {
      var item = calData[ci];
      if (!item || !item.vid) continue;
      calMap[item.vid] = item;
    }
  }

  try {
    var mf = await fetch(BASE + '/manifest.json', { cache: 'no-store' }).then(function(r) {
      if (!r.ok) throw new Error('HTTP ' + r.status);
      return r.json();
    });

    var vids = mf.videos || mf || [];

    LIST = vids.map(function(v) {
      return {
        vid: v.vid,
        titleEn: v.titleEn || v.title || v.vid,
        titleZh: v.titleZh || v.title_zh || '',
        channel: v.channel || '',
        duration: v.duration || 0,
        views: v.views || v.view_count || 0,
        likes: v.likes || v.like_count || 0,
        comments: v.comments || v.comment_count || 0,
        uploadDate: v.uploadDate || v.upload_date || '',
        dailyViews: v.dailyViews || v.daily_views || 0,
        score: v.score || (v.meta ? v.meta.score : '—') || '—',
        audience: v.audience || (v.meta ? v.meta.audience : '') || '',
        issues: v.issues == null ? (v.meta ? v.meta.issues : 0) : v.issues,
        oneliner: v.oneliner || '',
        coverModel: v.coverModel || v.cover_model || '',
        cal: calMap[v.vid] || null,
        hitRate: (calMap[v.vid] && Number.isFinite(calMap[v.vid].hit_rate)) ? calMap[v.vid].hit_rate : null
      };
    });

    var needBackfill = LIST.some(function(v) {
      return (!v.oneliner && !v.score) || (!v.titleZh && !v.channel);
    });

    if (needBackfill) {
      setLoading('清单缺少摘要字段，正在补齐（首次较慢）…');
      await backfillListSummaries(LIST);
    }

    renderAudienceOptions(LIST.filter(function(v) { return !isTrashed(v.vid) && !isPurged(v.vid); }));

    UI.listReady = true;
    UI.loading = false;
    UI.page = 1;
    UI.sortKey = UI.sortKey || 'added';
    UI.sortDir = UI.sortDir || 'desc';
    setLoading('已加载：' + LIST.length + ' 个视频');
    renderList();

    checkUrl();

  } catch (e) {
    UI.loading = false;
    UI.lastError = e.message || String(e);
    UI.listReady = true;
    setLoading('加载失败');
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
        var ts = '?_=' + Date.now();
        var md = await fetch(BASE + '/' + v.vid + '.report.md' + ts).then(function(r) { return r.ok ? r.text() : ''; });
        if (md) {
          var rm = parseMeta(md);
          v.score = v.score && v.score !== '—' ? v.score : (rm.score || v.score || '—');
          v.audience = v.audience || rm.audience || '';
          v.issues = v.issues == null ? (rm.issues || 0) : v.issues;
          v.titleZh = v.titleZh || rm.title_zh || '';
          v.oneliner = v.oneliner || parseOneliner(md);
        }
        var meta = await fetch(BASE + '/' + v.vid + '.meta.json' + ts).then(function(r) { return r.ok ? r.json() : {}; });
        v.titleEn = v.titleEn || meta.title || v.vid;
        v.titleZh = v.titleZh || meta.title_zh || '';
        v.channel = v.channel || meta.channel || '';
        v.duration = v.duration || meta.duration || 0;
        v.views = v.views || meta.view_count || 0;
        v.likes = v.likes || meta.like_count || 0;
        v.comments = v.comments || meta.comment_count || 0;
        v.uploadDate = v.uploadDate || meta.upload_date || '';
        var days = daysSince(v.uploadDate);
        v.dailyViews = v.views ? Math.round(v.views / days) : 0;
      } catch (_) {}

      done++;
      if (done % 3 === 0) {
        setLoading('补齐摘要：' + done + ' / ' + list.length);
        renderList();
      }
    }
  }

  var workers = [];
  for (var k = 0; k < concurrency; k++) workers.push(worker());
  await Promise.all(workers);
}

// ── Detail loading ──
async function openDetailByVid(vid) {
  if (isTrashed(vid) || isPurged(vid)) {
    toast('该报告已删除，可在回收站恢复');
    return;
  }
  var v = LIST.find(function(x) { return x.vid === vid; });
  if (!v) {
    setLoading('报告未就绪，正在刷新列表…');
    scheduleListReload(600);
    return;
  }

  var cached = ALL.find(function(x) { return x.vid === vid; });
  if (cached && cached.md) {
    await showDetailObject(cached);
    return;
  }

  try {
    var ts = '?_=' + Date.now();
    var md = await fetch(BASE + '/' + vid + '.report.md' + ts).then(function(r) { return r.ok ? r.text() : ''; });
    var meta = await fetch(BASE + '/' + vid + '.meta.json' + ts).then(function(r) { return r.ok ? r.json() : {}; });

    var subs = [];
    var subsEn = [];
    var subText = '';
    var subEnText = '';
    var sceneText = '';
    try {
      if (isTextVid(vid)) {
        sceneText = await fetch(BASE + '/' + vid + '.scene.txt' + ts).then(function(r) { return r.ok ? r.text() : ''; });
      }
    } catch (e) {}
    try {
      subText = await fetch(BASE + '/' + vid + '.zh.txt' + ts).then(function(r) { return r.ok ? r.text() : ''; });
      if (sceneText) subText = sceneText;
      subs = parseSubs(subText);
    } catch (e) {}
    try {
      subEnText = await fetch(BASE + '/' + vid + '.en.txt' + ts).then(function(r) { return r.ok ? r.text() : ''; });
      subsEn = parseSubs(subEnText);
    } catch (e) {}

    var rm = md ? parseMeta(md) : {};
    var days = daysSince(meta.upload_date);
    var dv = meta.view_count ? Math.round(meta.view_count / days) : 0;

    // calibration
    var cal = null;
    if (calData) {
      for (var i = 0; i < calData.length; i++) {
        if (calData[i].vid === vid) { cal = calData[i]; break; }
      }
    }

    var full = {
      vid: vid,
      md: md,
      meta: meta,
      rm: rm,
      subs: subs,
      subsEn: subsEn,
      subText: subText,
      subEnText: subEnText,
      sceneText: sceneText,
      subLang: 'zh',
      cal: cal,
      oneliner: parseOneliner(md || ''),
      titleEn: meta.title || vid,
      titleZh: meta.title_zh || rm.title_zh || '',
      channel: meta.channel || '',
      duration: meta.duration || 0,
      views: meta.view_count || 0,
      likes: meta.like_count || 0,
      comments: meta.comment_count || 0,
      uploadDate: meta.upload_date || '',
      dailyViews: dv,
      score: v.score || rm.score || '—',
      audience: rm.audience || '',
      issues: rm.issues || 0,
      heatmap: meta.heatmap || [],
      coverModel: v.coverModel || ''
    };

    ALL.push(full);
    await showDetailObject(full);
  } catch (e2) {
    toast('加载详情失败：' + (e2.message || e2), 'error');
  }
}

function stopDetailPlayback() {
  stopSubSync();
  if (!player) return;

  try {
    if (typeof player.pauseVideo === 'function') player.pauseVideo();
    if (typeof player.stopVideo === 'function') player.stopVideo();
  } catch (_) {}

  try {
    if (typeof player.destroy === 'function') player.destroy();
  } catch (_) {}

  player = null;
}

function showList() {
  stopDetailPlayback();
  CUR = null;
  $('pageDetail').style.display = 'none';
  $('pageList').style.display = 'block';
  var next = 'report-list.html';
  if (TASKS.focusedTaskId) next += '?taskId=' + encodeURIComponent(TASKS.focusedTaskId);
  history.pushState({}, '', next);
}
window.showList = showList;

async function showDetailObject(v) {
  CUR = v;
  $('pageList').style.display = 'none';
  $('pageDetail').style.display = 'block';
  window.scrollTo(0, 0);
  var q = 'report-list.html?vid=' + encodeURIComponent(v.vid);
  if (TASKS.focusedTaskId) q += '&taskId=' + encodeURIComponent(TASKS.focusedTaskId);
  history.pushState({ vid: v.vid }, '', q);

  renderKpis(v);
  renderVideoPanel(v);
  renderReportPanel(v);

  if (!isTextVid(v.vid)) {
    await ytReady;
    initPlayer(v.vid);
  }
}

function renderKpis(v) {
  var row = $('kpiRow');
  if (!row) return;
  var hitRate = resolveHitRate(v);
  var f1 = v && v.cal && Number.isFinite(v.cal.f1) ? v.cal.f1 : null;
  var cover = v && v.cal && Number.isFinite(v.cal.coverage) ? v.cal.coverage : null;

  function kpi(title, value, sub, cardCls, valueCls) {
    return '<div class="kpi ' + (cardCls || '') + '">'
      + '<div class="k">' + esc(title) + '</div>'
      + '<div class="v ' + (valueCls || '') + '">' + esc(value) + '</div>'
      + (sub ? '<div class="s">' + esc(sub) + '</div>' : '<div class="s"> </div>')
      + '</div>';
  }

  var score = v.score || '—';
  var views = v.views || 0;
  var daily = v.dailyViews || 0;
  var issues = v.issues || 0;
  var segCount = (v && v.cal && Array.isArray(v.cal.hits)) ? v.cal.hits.length : null;

  var coverageSub = [
    '命中率 ' + (hitRate == null ? '—' : (Math.round(hitRate * 100) + '%')),
    (f1 == null ? 'F1 —' : ('F1 ' + Math.round(f1 * 100) + '%')),
    (segCount == null ? '段数 —' : (segCount + ' 段'))
  ].join(' · ');

  row.innerHTML =
    kpi('评分', scoreGrade(score), '', '') +
    kpi('覆盖率', cover == null ? '—' : (Math.round(cover * 100) + '%'), coverageSub, 'kpi-span-2', '') +
    kpi('播放量', fmtN(views), '日均 ' + fmtN(daily), '') +
    kpi('受众', splitAudience(v.audience || '').slice(0, 1).join('') || '—', splitAudience(v.audience || '').slice(1).join(' / '), '') +
    kpi('改进点', String(issues), issues ? '需要处理' : '无需大改', '');
}

function renderVideoPanel(v) {
  var el = $('videoPanel');
  if (!el) return;
  subLastIdx = -1;
  var isText = isTextVid(v.vid);
  var hasHeatmap = !isText && !!(v.heatmap && v.heatmap.length);
  el.classList.toggle('has-heatmap', hasHeatmap);

  var html = '';
  if (isText) {
    var meta = getReportMeta(v.vid) || {};
    html += '<div class="vp-wrap vp-text">'
      + '<div class="text-card">'
      + '<div class="text-title">文本分析</div>'
      + '<div class="text-row"><span class="label">标题</span><span class="value">' + esc(v.titleZh || v.titleEn || v.vid) + '</span></div>'
      + '<div class="text-row"><span class="label">来源</span><span class="value">' + esc(v.channel || '文本输入') + '</span></div>'
      + '<div class="text-row"><span class="label">字数</span><span class="value">' + esc(String(meta.text_length || '—')) + '</span></div>'
      + '<div class="text-row"><span class="label">提交人</span><span class="value">' + esc(meta.created_by || '—') + '</span></div>'
      + '<div class="text-row"><span class="label">提交时间</span><span class="value">' + esc(fmtDt(meta.submitted_at || '')) + '</span></div>'
      + '<div class="text-row"><span class="label">模式</span><span class="value">纯文本分析（无视频播放）</span></div>'
      + '</div>'
      + '</div>';
  } else {
    html += '<div class="vp-wrap"><div id="ytPlayerWrap"><div id="ytPlayer"></div></div></div>';

    if (hasHeatmap) {
      html += '<div class="hm-bar">'
        + '<div class="hm-canvas-wrap">'
        + '<canvas id="hmCanvas" height="34"></canvas>'
        + '<div class="hm-playhead" id="hmPlayhead"></div>'
        + '<div class="hm-highlights" id="hmHighlights"></div>'
        + '<div class="hm-cross" id="hmCross"></div>'
        + '<div class="hm-cross-label" id="hmCrossLabel"></div>'
        + '</div>'
        + '<div class="hm-ticks" id="hmTicks"></div>'
        + '<div class="hm-legend">'
        + '<span class="hm-legend-item"><i class="hm-legend-swatch heat-low"></i>低热</span>'
        + '<span class="hm-legend-item"><i class="hm-legend-swatch heat-high"></i>高热</span>'
        + '<span class="hm-legend-item"><i class="hm-legend-swatch heat-highlight"></i>精彩段落</span>'
        + '</div>'
        + '</div>';
    }
  }

  var hasEn = v.subsEn && v.subsEn.length > 0;

  html += '<div class="sub-section">'
    + '<div class="sub-label">'
    + '<span class="sub-lang-tabs">'
    + '<button class="sub-lang-btn active" id="subLangZh" onclick="switchSubLang(\'zh\')" type="button">中文</button>'
    + (hasEn ? '<button class="sub-lang-btn" id="subLangEn" onclick="switchSubLang(\'en\')" type="button">原文</button>' : '')
    + '</span>'
    + '<span class="sub-count" id="subCountLabel">' + (v.subs ? v.subs.length : 0) + ' 行</span>'
    + '<div class="spacer"></div>'
    + '<button class="sub-copy-btn" id="copyZhBtn" onclick="copySubsByLang(\'zh\')" type="button">复制中文</button>'
    + (hasEn ? '<button class="sub-copy-btn" id="copyEnBtn" onclick="copySubsByLang(\'en\')" type="button">复制原文</button>' : '')
    + '<button class="sub-scroll-toggle" id="subScrollToggle" onclick="toggleSubScroll()" title="自动滚动" type="button">自动滚动</button>'
    + '</div>'
    + '<div class="sub-panel" id="subPanel">'
    + renderSubLines(v.subs, v)
    + '</div></div>';

  el.innerHTML = html;

  if (hasHeatmap) {
    setTimeout(function() {
      initHeatmap(v);
      drawHighlightsOnHeatmap(v);
    }, 50);
  }
}

function renderSubLines(subs, v) {
  if (v && isTextVid(v.vid)) {
    var raw = v.subLang === 'en' ? v.subEnText : v.subText;
    return renderRawText(raw || '', v);
  }
  if (!subs || !subs.length) return '<div class="empty">暂无字幕</div>';

  var ranges = [];
  if (v && v.md) {
    var hl = extractHighlightFromMd(v.md);
    ranges = hl.ranges || [];
  }

  var html = '';
  for (var i = 0; i < subs.length; i++) {
    var s = subs[i];
    var sec = Number(s.sec || 0);
    var mm = Math.floor(sec / 60), ss = Math.floor(sec % 60);

    var nextSec = (i + 1 < subs.length) ? Number(subs[i + 1].sec || 0) : sec + 5;
    var hit = false;
    for (var ri = 0; ri < ranges.length; ri++) {
      if (sec < ranges[ri].end && nextSec > ranges[ri].start) { hit = true; break; }
    }

    html += '<div class="sub-line' + (hit ? ' sub-highlight' : '') + '" data-sec="' + sec + '" onclick="seekSub(' + sec + ')">'
      + '<span class="sub-ts">[' + String(mm).padStart(2, '0') + ':' + String(ss).padStart(2, '0') + ']</span>'
      + '<span class="sub-text">' + esc(s.text || '') + '</span>'
      + '</div>';
  }
  return html;
}

function normalizeLineText(text) {
  return String(text || '')
    .replace(/\[[^\]]+\]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

function parseClockToSec(clock) {
  if (!clock) return null;
  var parts = String(clock).trim().split(':').map(function(p) { return Number(p); });
  if (parts.length === 2 && Number.isFinite(parts[0]) && Number.isFinite(parts[1])) {
    return parts[0] * 60 + parts[1];
  }
  if (parts.length === 3 && Number.isFinite(parts[0]) && Number.isFinite(parts[1]) && Number.isFinite(parts[2])) {
    return parts[0] * 3600 + parts[1] * 60 + parts[2];
  }
  return null;
}

function extractHighlightFromMd(md) {
  var key = String(md || '');
  if (!key) return { ranges: [], sceneRanges: [], keywords: [] };
  if (highlightCache[key]) return highlightCache[key];

  var secs = parseSections(key);
  var result = { ranges: [], sceneRanges: [], keywords: [] };
  var keywordSet = {};

  function addKeyword(token) {
    var k = String(token || '')
      .replace(/^[\s\-•*|]+|[\s\-•*|]+$/g, '')
      .replace(/[“”"'‘’`]/g, '')
      .replace(/[：:]/g, '')
      .trim();
    if (k.length < 2) return;
    if (/^\d+$/.test(k)) return;
    if (/^(时间|情绪|亮点评分|评分|观众反应原因|补充说明|其他信息|场景|模式|复用法)$/.test(k)) return;
    if (/^(紧张|惊讶|惊吓|爆笑|搞笑|感动|刺激|好奇|爽|震惊|反转|反杀)$/.test(k)) return;
    keywordSet[k] = 1;
  }

  function addSceneRange(start, end) {
    if (!Number.isFinite(start) || !Number.isFinite(end)) return;
    if (end < start) return;
    result.sceneRanges.push({ start: start, end: end });
  }

  for (var i = 0; i < secs.length; i++) {
    var info = classifySec(secs[i].title);
    if (info.type !== 'highlights') continue;

    for (var j = 0; j < secs[i].lines.length; j++) {
      var line = String(secs[i].lines[j] || '').trim();
      if (!line) continue;

      var rangeRe = /(\d{1,3}:\d{2}(?::\d{2})?)\s*[-–—~～]\s*(\d{1,3}:\d{2}(?::\d{2})?)/g;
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
        .replace(/\[[^\]]+\]/g, ' ')
        .replace(/\d{1,3}:\d{2}(?::\d{2})?\s*[-–—~～]\s*\d{1,3}:\d{2}(?::\d{2})?/g, ' ')
        .replace(/\d+\s*\/\s*100/g, ' ')
        .replace(/\b\d{2,3}\b/g, ' ')
        .replace(/[()（）]/g, ' ')
        .replace(/[，,。！？!?.、；;：:\/]/g, ' ')
        .replace(/\s+/g, ' ')
        .trim();
      if (!cleaned) continue;

      var words = cleaned.split(' ');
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

  result.keywords = Object.keys(keywordSet).sort(function(a, b) { return b.length - a.length; }).slice(0, 32);
  highlightCache[key] = result;
  return result;
}

function renderRawText(raw, v) {
  if (!raw) return '<div class="empty">暂无文本</div>';
  var highlight = extractHighlightFromMd(v && v.md ? v.md : '');
  var ranges = highlight.ranges || [];
  var sceneRanges = highlight.sceneRanges || [];
  var keywords = highlight.keywords || [];
  var parts = raw.replace(/\r\n/g, '\n').split(/\n/);
  var html = '<div class="sub-raw">';

  var paraTimeRangeRe = /(\d{1,3}:\d{2}(?::\d{2})?)\s*[-–—~～]\s*(\d{1,3}:\d{2}(?::\d{2})?)/;
  var paraTimePointRe = /(\d{1,3}:\d{2}(?::\d{2})?)/;
  var paraSceneRe = /^\[S(\d{2})\]/i;

  var currentSceneNo = -1;

  for (var i = 0; i < parts.length; i++) {
    var text = (parts[i] || '').trim();
    if (!text) {
      html += '<div class="sub-para sub-para-empty"></div>';
      continue;
    }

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
        if (currentSceneNo >= sceneRanges[si].start && currentSceneNo <= sceneRanges[si].end) {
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
            if (ps < ranges[ri].end && pe > ranges[ri].start) { hitByTime = true; break; }
          }
        }
      } else {
        var p = text.match(paraTimePointRe);
        if (p) {
          var sec = parseClockToSec(p[1]);
          if (sec != null) {
            for (var rj = 0; rj < ranges.length; rj++) {
              if (sec >= ranges[rj].start && sec <= ranges[rj].end) { hitByTime = true; break; }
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

    var cls = 'sub-para';
    if (hitByScene || hitByTime || hitByKeyword) cls += ' sub-para-highlight';
    if (hitByScene) cls += ' by-scene';
    else if (hitByTime) cls += ' by-time';
    else if (hitByKeyword) cls += ' by-keyword';

    html += '<p class="' + cls + '">' + esc(text) + '</p>';
  }
  html += '</div>';
  return html;
}

function formatSubTs(sec) {
  var total = Math.max(0, Number(sec) || 0);
  var mm = Math.floor(total / 60);
  var ss = Math.floor(total % 60);
  return String(mm).padStart(2, '0') + ':' + String(ss).padStart(2, '0');
}

function subsToPlainText(subs) {
  var lines = [];
  for (var i = 0; i < subs.length; i++) {
    var s = subs[i] || {};
    lines.push('[' + formatSubTs(s.sec) + '] ' + (s.text || ''));
  }
  return lines.join('\n').trim();
}

window.copySubsByLang = function(lang) {
  if (!CUR) { toast('暂无字幕可复制'); return; }
  var target = lang === 'en' ? 'en' : 'zh';
  var subs = target === 'en' ? (CUR.subsEn || []) : (CUR.subs || []);
  if (!subs.length) {
    if (isTextVid(CUR.vid)) {
      var raw = target === 'en' ? (CUR.subEnText || '') : (CUR.subText || '');
      if (!raw) {
        toast(target === 'en' ? '原文文本为空' : '中文文本为空');
        return;
      }
    } else {
      toast(target === 'en' ? '原文字幕为空' : '中文字幕为空');
      return;
    }
  }

  var title = CUR.titleZh || CUR.titleEn || CUR.vid || '';
  var label = target === 'en' ? '原文字幕' : '中文字幕';
  var body = '';
  if (isTextVid(CUR.vid)) {
    body = target === 'en' ? (CUR.subEnText || '') : (CUR.subText || '');
  } else {
    body = subsToPlainText(subs);
  }
  var text = (title ? ('【' + title + '】\n') : '') + label + '\n\n' + body;

  // 支持一键复制整段字幕（中文/原文分别复制）
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(text).then(function() {
      toast('已复制' + label);
    }).catch(function() {
      toast('复制失败', 'error');
    });
    return;
  }

  var ta = document.createElement('textarea');
  ta.value = text;
  ta.style.position = 'fixed';
  ta.style.left = '-9999px';
  document.body.appendChild(ta);
  ta.focus();
  ta.select();
  try {
    document.execCommand('copy');
    toast('已复制' + label);
  } catch (_) {
    toast('复制失败', 'error');
  }
  document.body.removeChild(ta);
};

window.seekSub = function(sec) {
  if (CUR && isTextVid(CUR.vid)) {
    toast('文本报告无视频，无法跳转');
    return;
  }
  safeSeek(sec);
};

window.switchSubLang = function(lang) {
  if (!CUR) return;
  CUR.subLang = (lang === 'en' ? 'en' : 'zh');
  var subs = CUR.subLang === 'en' ? (CUR.subsEn || []) : (CUR.subs || []);
  subLastIdx = -1;
  var panel = $('subPanel');
  if (panel) {
    panel.scrollTop = 0;
    panel.innerHTML = renderSubLines(subs, CUR);
  }
  var countLabel = $('subCountLabel');
  if (countLabel) {
    if (isTextVid(CUR.vid)) {
      var raw = CUR.subLang === 'en' ? CUR.subEnText : CUR.subText;
      var paraCount = raw ? raw.replace(/\r\n/g, '\n').split(/\n/).filter(function(p){ return p.trim(); }).length : 0;
      countLabel.textContent = paraCount + ' 行';
    } else {
      countLabel.textContent = subs.length + ' 行';
    }
  }

  var zhBtn = $('subLangZh');
  var enBtn = $('subLangEn');
  if (zhBtn) zhBtn.classList.toggle('active', CUR.subLang === 'zh');
  if (enBtn) enBtn.classList.toggle('active', CUR.subLang === 'en');

  if (player && player.getCurrentTime) updateSubHighlight(player.getCurrentTime());
};

window.toggleSubScroll = function() {
  subAutoScroll = !subAutoScroll;
  var btn = $('subScrollToggle');
  if (btn) {
    btn.textContent = subAutoScroll ? '自动滚动' : '手动滚动';
    btn.classList.toggle('off', !subAutoScroll);
  }
};

function updateSubHighlight(t) {
  var panel = $('subPanel');
  if (!panel || !CUR) return;

  var subs = CUR.subLang === 'en' ? (CUR.subsEn || []) : (CUR.subs || []);
  if (!subs.length) return;

  var lines = panel.querySelectorAll('.sub-line');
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
    if (subLastIdx >= 0 && lines[subLastIdx]) lines[subLastIdx].classList.remove('sub-active');
    if (activeIdx >= 0 && lines[activeIdx]) lines[activeIdx].classList.add('sub-active');
    subLastIdx = activeIdx;
  }

  // 精确滚动：基于面板与行的真实几何位置计算滚动偏移
  if (subAutoScroll && activeIdx >= 0 && lines[activeIdx]) {
    var activeLine = lines[activeIdx];
    var panelHeight = panel.clientHeight;
    var panelRect = panel.getBoundingClientRect();
    var lineRect = activeLine.getBoundingClientRect();

    var deltaTop = lineRect.top - panelRect.top;
    var lineCenter = deltaTop + (lineRect.height / 2);
    var targetScroll = panel.scrollTop + lineCenter - (panelHeight / 2);
    var maxScroll = Math.max(0, panel.scrollHeight - panelHeight);
    targetScroll = Math.max(0, Math.min(targetScroll, maxScroll));
    panel.scrollTop = targetScroll;
  }
}

function updatePlayhead(t) {
  var ph = $('hmPlayhead');
  if (!ph || !CUR || !CUR.duration) return;
  var pct = Math.min(100, (t / CUR.duration) * 100);
  ph.style.left = pct + '%';
  ph.style.display = 'block';
}

function startSubSync() {
  stopSubSync();
  subTimer = setInterval(function() {
    if (!player || !player.getCurrentTime || !CUR) return;
    var t = player.getCurrentTime();
    updateSubHighlight(t);
    updatePlayhead(t);
  }, 280);
}
function stopSubSync() {
  if (subTimer) { clearInterval(subTimer); subTimer = null; }
}

// ── Heatmap highlight parsing ──
function parseHighlightRanges(v) {
  if (!v.md || !v.duration) return [];
  var secs = parseSections(v.md);
  var ranges = [];
  for (var i = 0; i < secs.length; i++) {
    var info = classifySec(secs[i].title);
    if (info.type !== 'highlights') continue;
    var text = secs[i].lines.join('\n');
    var re = /(\d{1,3}):(\d{2})(?::(\d{2}))?[\s]*[-–—~～][\s]*(\d{1,3}):(\d{2})(?::(\d{2}))?/g;
    var m;
    while ((m = re.exec(text)) !== null) {
      var startSec = (m[3] ? parseInt(m[1]) * 3600 + parseInt(m[2]) * 60 + parseInt(m[3]) : parseInt(m[1]) * 60 + parseInt(m[2]));
      var endSec = (m[6] ? parseInt(m[4]) * 3600 + parseInt(m[5]) * 60 + parseInt(m[6]) : parseInt(m[4]) * 60 + parseInt(m[5]));
      if (endSec > startSec) ranges.push({ start: startSec, end: endSec });
    }
  }
  return ranges;
}

function drawHighlightsOnHeatmap(v) {
  var container = document.getElementById('hmHighlights');
  if (!container || !v.duration) return;
  container.innerHTML = '';
  var ranges = parseHighlightRanges(v);
  for (var i = 0; i < ranges.length; i++) {
    var r = ranges[i];
    var leftPct = (r.start / v.duration) * 100;
    var widthPct = ((r.end - r.start) / v.duration) * 100;
    var marker = document.createElement('div');

    // 用显著描边 + 轻底色表达“精彩段落区间”，与热度柱颜色解耦。
    marker.className = 'hm-highlight-mark';
    marker.style.left = leftPct + '%';
    marker.style.width = Math.max(widthPct, 0.5) + '%';
    marker.title = '精彩段落 ' + formatSubTs(r.start) + ' - ' + formatSubTs(r.end);
    marker.onclick = (function(sec) { return function() { safeSeek(sec); }; })(r.start);
    container.appendChild(marker);
  }
}

function renderTimeTicks(v) {
  var el = document.getElementById('hmTicks');
  if (!el || !v.duration) return;
  var dur = v.duration;
  var interval;
  if (dur <= 120) interval = 20;
  else if (dur <= 300) interval = 30;
  else if (dur <= 900) interval = 60;
  else if (dur <= 1800) interval = 120;
  else interval = 300;

  var html = '';
  for (var t = 0; t <= dur; t += interval) {
    var mm = Math.floor(t / 60), ss = t % 60;
    html += '<span>' + mm + ':' + String(ss).padStart(2, '0') + '</span>';
  }
  el.innerHTML = html;
}

function initHeatmap(v) {
  var canvas = document.getElementById('hmCanvas');
  if (!canvas) return;
  hmCanvas = canvas;
  hmCtx = canvas.getContext('2d');

  var dpr = window.devicePixelRatio || 1;
  var rect = canvas.parentElement.getBoundingClientRect();
  canvas.width = rect.width * dpr;
  canvas.height = 34 * dpr;
  hmCtx.setTransform(dpr, 0, 0, dpr, 0, 0);

  drawHeatmap(v);
  renderTimeTicks(v);

  var cross = document.getElementById('hmCross');
  var crossLabel = document.getElementById('hmCrossLabel');

  canvas.onclick = function(e) {
    var r = canvas.getBoundingClientRect();
    var pct = (e.clientX - r.left) / r.width;
    safeSeek(pct * (v.duration || 1));
  };

  canvas.onmousemove = function(e) {
    var r = canvas.getBoundingClientRect();
    var pct = (e.clientX - r.left) / r.width;
    var sec = Math.floor(pct * (v.duration || 1));
    var mm = Math.floor(sec / 60), ss = sec % 60;

    if (cross) {
      cross.style.left = Math.max(0, Math.min(pct * 100, 100)) + '%';
      cross.style.opacity = '1';
    }
    if (crossLabel) {
      crossLabel.textContent = String(mm).padStart(2, '0') + ':' + String(ss).padStart(2, '0');
      crossLabel.style.left = Math.max(0, Math.min(pct * 100, 100)) + '%';
      crossLabel.style.opacity = '1';
    }
  };

  canvas.onmouseleave = function() {
    var cross = document.getElementById('hmCross');
    var crossLabel = document.getElementById('hmCrossLabel');
    if (cross) cross.style.opacity = '0';
    if (crossLabel) crossLabel.style.opacity = '0';
  };

  window.addEventListener('resize', function() {
    if (!CUR || !CUR.heatmap) return;
    setTimeout(function() { initHeatmap(CUR); drawHighlightsOnHeatmap(CUR); }, 80);
  }, { passive: true });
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
    [0.0, [235, 245, 255]],   // 极淡蓝-接近白
    [0.35, [173, 216, 230]],  // 浅蓝
    [0.65, [255, 250, 205]],  // 浅黄
    [1.0, [30, 144, 255]]    // 蓝色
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
      return 'rgba(' + rr + ', ' + gg + ', ' + bb + ', 0.98)';
    }
  }

  return 'rgba(255, 245, 157, 0.98)';
}

function computeP95(values) {
  if (!values || !values.length) return 0;
  var sorted = values.slice().sort(function(a, b) { return a - b; });
  var idx = Math.max(0, Math.min(sorted.length - 1, Math.floor((sorted.length - 1) * 0.95)));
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
  hmCtx.fillStyle = 'rgba(100, 116, 139, 0.26)';
  hmCtx.fillRect(0, h - 1, w, 1);
}

// ── Report rendering ──
function extractRouteParts(raw) {
  var src = String(raw || '');
  var lines = src.split('\n');
  var hasAny = lines.some(function(l) { return l.trim(); });
  if (!hasAny) return { flowSteps: [], rest: '' };

  function stripMdPrefix(line) {
    return String(line || '')
      .replace(/^\s*[-*]\s+/, '')
      .replace(/^\s*>\s*/, '')
      .replace(/\*\*/g, '')
      .trim();
  }

  function trimBlankEdges(text) {
    return String(text || '')
      .replace(/^(?:\s*\n)+/, '')
      .replace(/(?:\n\s*)+$/, '')
      .trim();
  }

  function supportInlineToMarkdown(text) {
    var cleaned = String(text || '').replace(/^[：:\s]+/, '').trim();
    if (!cleaned) return [];

    var numbered = [];
    var re = /(?:^|\s)(\d+)[\.、)]\s*([\s\S]*?)(?=(?:\s\d+[\.、)]\s)|$)/g;
    var m;
    while ((m = re.exec(cleaned)) !== null) {
      var item = (m[2] || '').trim();
      if (item) numbered.push(m[1] + '. ' + item);
    }
    if (numbered.length) return numbered;

    var chunks = cleaned
      .split(/[；;]\s*/)
      .map(function(x) { return x.trim(); })
      .filter(Boolean);
    if (chunks.length >= 2) {
      return chunks.map(function(x, i) { return (i + 1) + '. ' + x; });
    }

    return ['1. ' + cleaned];
  }

  var chainIdx = -1;
  for (var i = 0; i < lines.length; i++) {
    var plain = stripMdPrefix(lines[i]);
    if (/(主因果链|因果链|主线|主剧情)\s*[：:]/.test(plain)) { chainIdx = i; break; }
  }
  if (chainIdx === -1) {
    for (var j = 0; j < lines.length; j++) {
      if (/(?:→|->|➜|—>)/.test(stripMdPrefix(lines[j]))) { chainIdx = j; break; }
    }
  }

  if (chainIdx === -1) return { flowSteps: [], rest: trimBlankEdges(src) };

  var chainLine = stripMdPrefix(lines[chainIdx]);
  var supportInlineMd = [];
  var supportInlineMatch = chainLine.match(/(支撑点|情绪支撑点|2-4条支撑点)\s*[：:](.*)$/);
  if (supportInlineMatch) {
    supportInlineMd = supportInlineToMarkdown(supportInlineMatch[2]);
    chainLine = chainLine.slice(0, supportInlineMatch.index).trim();
  }

  chainLine = chainLine
    .replace(/^(主因果链|因果链|主线|主剧情)\s*[：:]\s*/, '')
    .replace(/^[-–—>\s]+/, '')
    .trim();

  var flowSteps = chainLine
    ? chainLine.split(/\s*(?:→|->|➜|—>)\s*/).map(function(s) {
      return s.replace(/^[\s。，.]+|[\s。，.]+$/g, '').trim();
    }).filter(Boolean)
    : [];

  if (flowSteps.length < 2) return { flowSteps: [], rest: trimBlankEdges(src) };

  var restLines = [];
  for (var k = 0; k < lines.length; k++) if (k !== chainIdx) restLines.push(lines[k]);

  if (supportInlineMd.length) {
    var hasSupportHeading = restLines.some(function(l) {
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
            for (var x = 0; x < supportInlineMd.length; x++) merged.push(supportInlineMd[x]);
            inserted = true;
          }
        }
      }
      restLines = merged;
    } else {
      restLines = ['**支撑点**：'].concat(supportInlineMd).concat(['']).concat(restLines);
    }
  }

  return { flowSteps: flowSteps, rest: trimBlankEdges(restLines.join('\n')) };
}

function renderCoverCard(bodyHtml, vid) {
  // keep original logic (DOM parsing)
  var sourceHtml = String(bodyHtml || '');

  function htmlText(html) {
    var d = document.createElement('div');
    d.innerHTML = String(html || '');
    return (d.textContent || '').replace(/\s+/g, ' ').trim();
  }

  var tempDiv = document.createElement('div');
  tempDiv.innerHTML = sourceHtml;
  var h3s = tempDiv.querySelectorAll('h3');
  var rows = [];
  for (var i = 0; i < h3s.length; i++) {
    var label = h3s[i].textContent.replace(/^#+\s*/, '').trim();
    var content = '';
    var node = h3s[i].nextSibling;
    while (node && !(node.nodeType === 1 && node.tagName === 'H3')) {
      if (node.nodeType === 1 && node.tagName === 'HR') { node = node.nextSibling; continue; }
      if (node.outerHTML) content += node.outerHTML;
      else if ((node.textContent || '').trim()) content += node.textContent;
      node = node.nextSibling;
    }
    if (label && htmlText(content)) rows.push({ label: label, content: content });
  }

  var score = '';
  var scoreMatch = sourceHtml.match(/<strong>\s*(SSS|S|[A-D][+\-]?)\s*<\/strong>/i);
  if (scoreMatch) score = String(scoreMatch[1] || '').toUpperCase();
  if (!score) {
    var plainText = htmlText(sourceHtml);
    var scoreTextMatch = plainText.match(/(?:封面评分|评分|总评)\s*[：:]\s*(SSS|S|[A-D][+\-]?)/i);
    if (scoreTextMatch) score = String(scoreTextMatch[1] || '').toUpperCase();
  }

  var scoreRow = null, firstEyeRow = null, otherRows = [];
  for (var j = 0; j < rows.length; j++) {
    var compactLabel = rows[j].label.replace(/\s+/g, '');
    if (!scoreRow && /评分/.test(compactLabel)) { scoreRow = rows[j]; continue; }
    if (!firstEyeRow && /(第一眼冲击力|冲击力|3秒法则)/.test(compactLabel)) { firstEyeRow = rows[j]; continue; }
    otherRows.push(rows[j]);
  }

  if (!score && scoreRow) {
    var scoreInRow = htmlText(scoreRow.content).match(/\b(SSS|S|[A-D][+\-]?)\b/);
    if (scoreInRow) score = String(scoreInRow[1] || '').toUpperCase();
  }

  if (!firstEyeRow && otherRows.length) firstEyeRow = otherRows.shift();

  var scoreCls = score ? ('pill ' + ((score === 'SSS' || score.charAt(0) === 'S' || score.charAt(0) === 'A') ? 'good' : score.charAt(0) === 'B' ? 'mid' : 'bad')) : 'pill';

  var html = '<div class="card pad" style="box-shadow:none">';
  html += '<div class="row wrap" style="align-items:flex-start; gap:12px">';
  html += '<img src="' + thumbUrl(vid) + '" style="width:220px;max-width:100%;aspect-ratio:16/9;border-radius:14px;border:1px solid var(--border);object-fit:cover;background:var(--bg-2)" alt="" loading="lazy">';
  html += '<div style="flex:1;min-width:0">';
  html += '<div class="row wrap" style="gap:8px;margin-bottom:10px">';
  html += '<span class="' + scoreCls + '">封面评分 ' + esc(score || '—') + '</span>';
  html += '</div>';
  if (firstEyeRow) {
    html += '<div style="font-weight:900;margin-bottom:6px">' + esc(firstEyeRow.label) + '</div>';
    html += '<div class="muted" style="font-weight:650">' + firstEyeRow.content + '</div>';
  }
  html += '</div></div>';

  if (otherRows.length) {
    html += '<div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin-top:12px">';
    for (var k = 0; k < otherRows.length; k++) {
      html += '<div class="card pad" style="box-shadow:none;background:var(--surface-2)">'
        + '<div style="font-size:12px;font-weight:950;color:var(--muted);margin-bottom:6px">' + esc(otherRows[k].label) + '</div>'
        + '<div style="font-size:13px;font-weight:650;line-height:1.65">' + otherRows[k].content + '</div>'
        + '</div>';
    }
    html += '</div>';
  }

  if (!rows.length) {
    html += '<div style="margin-top:12px">' + (sourceHtml || '<p>封面分析暂无结构化内容。</p>') + '</div>';
  }

  html += '</div>';
  return html;
}

function renderComboAsTable(raw, tableType) {
  var text = String(raw || '').trim();
  if (!text) return '';

  function isPipeRow(line) { return /^\s*\|.+\|\s*$/.test(String(line || '')); }
  function parsePipeRow(line) {
    return String(line || '').trim().replace(/^\|/, '').replace(/\|\s*$/, '').split('|').map(function(c) { return c.trim(); });
  }
  function isSepCell(cell) { return /^:?-{3,}:?$/.test(String(cell || '').replace(/\s+/g, '')); }

  function normalizePipeTable(pipeRows) {
    if (!pipeRows || pipeRows.length < 2) return '';
    var matrix = pipeRows.map(parsePipeRow);
    var hasSep = matrix[1] && matrix[1].length && matrix[1].every(isSepCell);
    var dataRows = hasSep ? matrix.slice(2) : matrix.slice(1);

    var colCount = matrix[0].length;
    for (var i = 0; i < dataRows.length; i++) if (dataRows[i].length > colCount) colCount = dataRows[i].length;
    if (colCount < 2) return '';

    function rowToMd(cells) {
      var out = cells.slice(0, colCount);
      while (out.length < colCount) out.push('');
      return '| ' + out.join(' | ') + ' |';
    }

    var header = rowToMd(matrix[0]);
    var sep = '| ' + new Array(colCount).fill('---').join(' | ') + ' |';
    var rows = [header, sep];
    for (var j = 0; j < dataRows.length; j++) rows.push(rowToMd(dataRows[j]));
    return rows.join('\n');
  }

  if (/\|.+\|.+\|/.test(text)) {
    var lines = text.split('\n');
    var pipeRows = lines.filter(isPipeRow);
    var rest = lines.filter(function(l) { return !isPipeRow(l); }).join('\n').trim();
    var tableMd = normalizePipeTable(pipeRows);
    if (tableMd) {
      var mergedMd = tableMd + (rest ? ('\n\n' + rest) : '');
      var tableHtml = renderTS(marked.parse(mergedMd));
      return tableHtml.replace(/<table>/g, '<table class="combo-table">');
    }
  }

  // fallback
  var fallbackHtml = renderTS(marked.parse(text));
  return fallbackHtml.replace(/<table>/g, '<table class="combo-table">');
}

function renderReportPanel(v) {
  var el = $('reportPanel');
  if (!el) return;
  el.dataset.vid = v.vid;

  var pipelineModels = parsePipelineModels(v.md || '');
  var secs = parseSections(v.md || '');

  var railHtml = '<div class="sec-rail floating" id="secRail"><div class="rail-nodes" id="railNodes">';
  for (var ri = 0; ri < secs.length; ri++) {
    railHtml += '<button class="rail-node' + (ri === 0 ? ' is-active' : '') + '" data-sec="sec_' + ri + '" onclick="jumpToSec(\'sec_' + ri + '\')" type="button">'
      + '<span class="rail-dot"></span>'
      + '<span class="rail-tip">' + esc(secs[ri].title) + '</span>'
      + '</button>';
  }
  railHtml += '</div></div>';

  var metaInfo = getReportMeta(v.vid) || {};
  var headerHtml = '<div class="report-header">'
    + '<img class="report-thumb" src="' + thumbUrl(v.vid) + '" alt="" loading="lazy">'
    + '<div class="report-titles">'
    + '<div class="en">' + esc(v.titleEn || v.vid) + '</div>'
    + (v.titleZh ? '<div class="zh">' + esc(v.titleZh) + '</div>' : '')
    + '<div class="report-meta">'
    + '<span>📺 ' + esc(v.channel || '') + '</span>'
    + '<span>⏱ ' + esc(fmtDur(v.duration)) + '</span>'
    + '<span>▶ ' + esc(fmtN(v.views)) + '</span>'
    + '<span>👍 ' + esc(fmtN(v.likes)) + ' (' + esc(likeRate(v.likes, v.views)) + ')</span>'
    + '<span>💬 ' + esc(fmtN(v.comments)) + '</span>'
    + '<span>📈 日均 ' + esc(fmtN(v.dailyViews)) + '</span>'
    + '<span>🎯 ' + esc(v.score || '—') + '</span>'
    + (metaInfo && metaInfo.text_length ? '<span>📝 字数 ' + esc(String(metaInfo.text_length)) + '</span>' : '')
    + '</div>'
    + '</div>'
    + '</div>';

  var innerHtml = '<div class="report-inner" id="reportInner">' + headerHtml;

  for (var i = 0; i < secs.length; i++) {
    var sec = secs[i];
    var info = classifySec(sec.title);
    var raw = sec.lines.join('\n').trim();
    var bodyHtml;

    if (info.type === 'route') {
      var routeParts = extractRouteParts(raw);
      if (routeParts.flowSteps.length > 1) {
        var arrow = '<span style="opacity:.55;padding:0 6px">→</span>';
        bodyHtml = '<div class="row wrap" style="gap:0">';
        for (var j = 0; j < routeParts.flowSteps.length; j++) {
          bodyHtml += '<span class="pill">' + esc(routeParts.flowSteps[j]) + '</span>';
          if (j < routeParts.flowSteps.length - 1) bodyHtml += arrow;
        }
        bodyHtml += '</div>';
        if (routeParts.rest) bodyHtml += '<div style="margin-top:10px">' + renderTS(marked.parse(routeParts.rest)) + '</div>';
      } else {
        bodyHtml = renderTS(marked.parse(raw));
      }
    } else if (info.type === 'combo' || info.type === 'fix') {
      bodyHtml = renderComboAsTable(raw, info.type);
    } else {
      bodyHtml = renderTS(marked.parse(raw));
    }

    if (info.type === 'cover') {
      bodyHtml = renderCoverCard(bodyHtml, v.vid);
    }

    var isLong = raw.length > 520;
    var secId = 'sec_' + i;
    var modelName = getModelForSection(info.type, pipelineModels, v.coverModel);
    var modelBadge = modelName ? '<span class="sec-model">' + esc(modelName) + '</span>' : '';

    innerHtml += '<div class="section' + (isLong ? ' long open' : '') + '" id="' + secId + '">' +
      '<div class="sec-head" onclick="toggleSec(\'' + secId + '\')">'
        + '<span class="sec-icon">' + info.icon + '</span>'
        + '<span class="sec-title">' + esc(sec.title) + '</span>'
        + modelBadge
        + (isLong ? '<span class="sec-mini" data-state="open">收起</span>' : '<span class="sec-mini">—</span>')
      + '</div>' +
      '<div class="sec-body">' + bodyHtml + '</div>' +
    '</div>';
  }

  innerHtml += '</div>';

  el.innerHTML = innerHtml;

  var pageDetail = document.getElementById('pageDetail');
  if (pageDetail) {
    var oldRail = pageDetail.querySelector('#secRail');
    if (oldRail) oldRail.remove();
    pageDetail.insertAdjacentHTML('beforeend', railHtml);
  }

  bindReportNavSpy();
}

window.toggleSec = function(secId) {
  var box = document.getElementById(secId);
  if (!box) return;
  if (!box.classList.contains('long')) return;
  box.classList.toggle('open');
  var badge = box.querySelector('.sec-mini');
  if (badge) badge.textContent = box.classList.contains('open') ? '收起' : '展开';
};

function setActiveToc(secId) {
  var nodes = document.querySelectorAll('.rail-node[data-sec]');
  for (var i = 0; i < nodes.length; i++) {
    nodes[i].classList.toggle('is-active', nodes[i].getAttribute('data-sec') === secId);
  }

  // Persist read state
  var vid = document.querySelector('#reportPanel') && document.querySelector('#reportPanel').dataset ? document.querySelector('#reportPanel').dataset.vid : '';
  if (vid) {
    var active = secId;
    if (active) {
      var readSections = JSON.parse(localStorage.getItem('readSections_' + vid) || '[]');
      if (readSections.indexOf(active) < 0) {
        readSections.push(active);
        localStorage.setItem('readSections_' + vid, JSON.stringify(readSections));
      }

      var readSections2 = JSON.parse(localStorage.getItem('readSections_' + vid) || '[]');
      for (var j = 0; j < nodes.length; j++) {
        nodes[j].classList.toggle('is-read', readSections2.indexOf(nodes[j].getAttribute('data-sec')) >= 0);
      }
    }
  }
}

function bindReportNavSpy() {
  var root = document.getElementById('reportInner');
  if (!root) return;
  var secs = root.querySelectorAll('.section[id]');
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

    var rail = document.getElementById('secRail');
    if (rail) {
      var maxScroll = root.scrollHeight - root.clientHeight;
      var ratio = maxScroll > 0 ? (root.scrollTop / maxScroll) : 0;
      var railHeight = rail.clientHeight || 1;
      var shadowY = Math.round(ratio * (railHeight - 100));
      rail.style.setProperty('--rail-shadow-y', shadowY + 'px');
      rail.classList.toggle('has-scroll-shadow', maxScroll > 0);
    }
  }

  var ticking = false;
  root.addEventListener('scroll', function() {
    if (ticking) return;
    ticking = true;
    requestAnimationFrame(function() {
      ticking = false;
      syncActive();
    });
  });

  syncActive();
}

window.jumpToSec = function(secId) {
  var root = document.getElementById('reportInner');
  var target = document.getElementById(secId);
  if (!root || !target) return;
  var top = Math.max(0, target.offsetTop - 10);
  root.scrollTo({ top: top, behavior: 'smooth' });
  setActiveToc(secId);
};

window.scrollToTop = function() {
  var root = document.getElementById('reportInner');
  if (root) root.scrollTo({ top: 0, behavior: 'smooth' });
};

// ── Player ──
function initPlayer(vid) {
  if (player) { player.destroy(); player = null; }
  player = new YT.Player('ytPlayer', {
    videoId: vid,
    width: '100%',
    playerVars: {
      autoplay: 0,
      modestbranding: 1,
      rel: 0,
      enablejsapi: 1,
      origin: window.location.origin
    },
    events: {
      onReady: function() { player._ready = true; },
      onStateChange: function(e) {
        if (e.data === YT.PlayerState.PLAYING) startSubSync();
        else stopSubSync();
      }
    }
  });
}

function safeSeek(sec) {
  if (!player) return;
  if (!player._ready || typeof player.seekTo !== 'function') return;
  var state = player.getPlayerState();
  if (state === YT.PlayerState.PLAYING || state === YT.PlayerState.PAUSED || state === YT.PlayerState.BUFFERING) {
    player.seekTo(sec, true);
    if (state === YT.PlayerState.PAUSED) player.playVideo();
    return;
  }
  player.playVideo();
  var retries = 0;
  var waitAndSeek = function() {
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
  var name = (v && (v.titleZh || v.titleEn || v.vid)) || '该报告';
  return confirm('确认删除该报告并移入回收站？\n\n' + name);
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
  if ($('trashDrawer') && !$('trashDrawer').hidden) renderTrash();
  // UI.page stays, just re-render to reflect removal
  renderList();
  toast('已移入回收站');
}

window.deleteCurrentReport = function() {
  if (!CUR || !CUR.vid) return;
  deleteReportByVid(CUR.vid);
};

function openTrash() {
  var drawer = $('trashDrawer');
  if (!drawer) return;
  drawer.hidden = false;
  renderTrash();
}
function closeTrash() {
  var drawer = $('trashDrawer');
  if (!drawer) return;
  drawer.hidden = true;
}

function renderTrash() {
  var listEl = $('trashList');
  var subEl = $('trashSub');
  if (!listEl || !subEl) return;

  var items = Object.keys(TRASH).map(function(k) { return TRASH[k]; })
    .sort(function(a, b) { return String(b.deletedAt || '').localeCompare(String(a.deletedAt || '')); });

  var purgedCount = countObj(PURGED);
  subEl.textContent = '已删除：' + items.length + ' 项；永久删除：' + purgedCount + ' 项';

  if (!items.length) {
    listEl.innerHTML = '<div class="empty">回收站为空</div>';
    return;
  }

  var html = '';
  for (var i = 0; i < items.length; i++) {
    var it = items[i];
    html += '<div class="trash-item">'
      + '<div class="trash-title">' + esc(it.titleZh || it.titleEn || it.vid) + '</div>'
      + '<div class="trash-meta">' + esc(it.channel || '—') + ' · 删除于 ' + esc(fmtDt(it.deletedAt)) + '</div>'
      + '<div class="trash-actions">'
      + '<button class="btn sm" type="button" data-restore="' + esc(it.vid) + '">恢复</button>'
      + '<button class="btn sm danger" type="button" data-purge="' + esc(it.vid) + '">永久删除</button>'
      + '</div>'
      + '</div>';
  }
  listEl.innerHTML = html;

  var rs = listEl.querySelectorAll('[data-restore]');
  for (var j = 0; j < rs.length; j++) {
    rs[j].addEventListener('click', function() {
      var vid = this.getAttribute('data-restore');
      restoreFromTrash(vid);
      renderTrash();
      renderList();
      toast('已恢复');
    });
  }

  var ps = listEl.querySelectorAll('[data-purge]');
  for (var k = 0; k < ps.length; k++) {
    ps[k].addEventListener('click', function() {
      var vid = this.getAttribute('data-purge');
      if (!confirm('确认永久删除？可在“恢复永久删除”中统一撤销。')) return;
      purgeFromTrash(vid);
      renderTrash();
      renderList();
      toast('已永久删除');
    });
  }
}

window.copyConclusion = function() {
  if (!CUR || !CUR.md) { toast('没有可复制内容'); return; }
  var one = CUR.oneliner || parseOneliner(CUR.md) || '';
  var title = CUR.titleZh || CUR.titleEn || CUR.vid;
  var text = '【' + title + '】\n' + (one ? one : '（未找到一句话结论）');

  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(text).then(function(){ toast('已复制结论'); }).catch(function(){ toast('复制失败', 'error'); });
  } else {
    var ta = document.createElement('textarea');
    ta.value = text;
    ta.style.position = 'fixed';
    ta.style.left = '-9999px';
    document.body.appendChild(ta);
    ta.focus();
    ta.select();
    try { document.execCommand('copy'); toast('已复制结论'); } catch (_) { toast('复制失败', 'error'); }
    document.body.removeChild(ta);
  }
};

// ── URL deep link ──
function checkUrl() {
  var qs = new URLSearchParams(location.search || '');
  var taskId = qs.get('taskId') || '';
  var vid = qs.get('vid') || '';

  if (taskId) {
    TASKS.focusedTaskId = taskId;
    URL_STATE.initialTaskHandled = true;
  }

  if (vid && !URL_STATE.initialVidHandled) {
    URL_STATE.initialVidHandled = true;
    openDetailByVid(vid);
    return;
  }

  if (taskId && !vid) {
    var task = TASKS.map[taskId];
    if (task && task.vid && isTaskReady(task)) {
      openDetailByVid(task.vid);
    }
  }
}

// ── Controls bind ──
function bindControls() {
  // Search - reset to page 1
  var s = $('searchInput');
  if (s) s.addEventListener('input', function() { UI.query = this.value; UI.page = 1; renderList(); });

  // Sort key - reset to page 1
  var sort = $('sortSelect');
  if (sort) {
    sort.value = UI.sortKey || 'added';
    sort.addEventListener('change', function() { UI.sortKey = this.value; UI.page = 1; renderList(); });
  }

  // Sort direction toggle
  var sortDirBtn = $('sortDirBtn');
  if (sortDirBtn) {
    sortDirBtn.textContent = UI.sortDir === 'desc' ? '↓' : '↑';
    sortDirBtn.addEventListener('click', function() {
      UI.sortDir = UI.sortDir === 'desc' ? 'asc' : 'desc';
      this.textContent = UI.sortDir === 'desc' ? '↓' : '↑';
      UI.page = 1;
      renderList();
    });
  }

  // Audience select (legacy) - reset to page 1
  var aud = $('audienceSelect');
  if (aud) aud.addEventListener('change', function() { UI.audience = this.value; UI.page = 1; renderList(); });

  // Issue select - reset to page 1
  var iss = $('issueSelect');
  if (iss) iss.addEventListener('change', function() { UI.issueRange = this.value; UI.page = 1; renderList(); });

  // Load more button - remove (replaced by pager)
  var more = $('loadMoreBtn');
  if (more) more.style.display = 'none';

  var retry = $('retryBtn');
  if (retry) retry.addEventListener('click', function() { loadList(); });

  var back = $('backBtn');
  if (back) back.addEventListener('click', function() { showList(); });

  // Type chips (Minecraft / 沙盒游戏 / 游戏)
  var typeChips = document.getElementById('typeChips');
  if (typeChips) {
    typeChips.addEventListener('click', function(e) {
      var chip = e.target.closest('.chip');
      if (!chip) return;
      var type = chip.getAttribute('data-type');
      if (!type) return;
      if (!UI.typeTags) UI.typeTags = [];
      var idx = UI.typeTags.indexOf(type);
      if (idx >= 0) {
        UI.typeTags.splice(idx, 1);
        chip.classList.remove('active');
      } else {
        UI.typeTags.push(type);
        chip.classList.add('active');
      }
      UI.page = 1;
      renderList();
    });
  }

  var trashBtn = $('trashBtn');
  if (trashBtn) trashBtn.addEventListener('click', function() { openTrash(); });

  var trashCloseBtn = $('trashCloseBtn');
  if (trashCloseBtn) trashCloseBtn.addEventListener('click', function() { closeTrash(); });

  var trashMask = $('trashMask');
  if (trashMask) trashMask.addEventListener('click', function() { closeTrash(); });

  var emptyTrash = $('emptyTrashBtn');
  if (emptyTrash) emptyTrash.addEventListener('click', function() {
    if (!confirm('确认清空回收站？（会标记为永久删除，可在“恢复永久删除”撤销）')) return;
    clearTrashToPurged();
    renderTrash();
    renderList();
    toast('已清空回收站');
  });

  var restorePurged = $('restorePurgedBtn');
  if (restorePurged) restorePurged.addEventListener('click', function() {
    if (!confirm('确认恢复永久删除？')) return;
    restoreAllPurged();
    renderTrash();
    renderList();
    toast('已恢复永久删除');
  });

  // Keyboard shortcuts
  document.addEventListener('keydown', function(e) {
    if (e.key === 'Escape') {
      var drawer = $('trashDrawer');
      if (drawer && !drawer.hidden) { closeTrash(); return; }
      if ($('pageDetail') && $('pageDetail').style.display !== 'none') { showList(); return; }
      return;
    }

    // global toggles
    if (e.key === 'p' || e.key === 'P') { window.togglePresent(); return; }
    if (e.key === 't' || e.key === 'T') { window.toggleTheme(); return; }

    // section nav only when detail visible
    var detailVisible = $('pageDetail') && $('pageDetail').style.display !== 'none';
    if (!detailVisible) return;

    if (e.key === 'j' || e.key === 'J' || e.key === 'ArrowDown' || e.key === 'ArrowRight') {
      e.preventDefault();
      navSection(1);
    } else if (e.key === 'k' || e.key === 'K' || e.key === 'ArrowUp' || e.key === 'ArrowLeft') {
      e.preventDefault();
      navSection(-1);
    }
  });
}

function navSection(delta) {
  var nodes = document.querySelectorAll('.rail-node[data-sec]');
  if (!nodes || !nodes.length) return;
  var current = document.querySelector('.rail-node.is-active');
  var idx = current ? Array.prototype.indexOf.call(nodes, current) : 0;
  var next = Math.max(0, Math.min(nodes.length - 1, idx + delta));
  var secId = nodes[next].getAttribute('data-sec');
  if (secId) window.jumpToSec(secId);
}

// ── Boot ──
(function main() {
  applyThemeFromStorage();
  applyPresentFromStorage();

  loadAuth(); // 加载登录态
  loadTrashState();
  updateTrashBtnCount();
  bindControls();
  initTaskStream();
  loadList();

  window.addEventListener('beforeunload', function() {
    stopTaskSse();
    stopTaskPolling();
    if (TASKS.listRefreshTimer) {
      clearTimeout(TASKS.listRefreshTimer);
      TASKS.listRefreshTimer = null;
    }
  });
})();
