/* ── report-list.js (revamp) ── */
/* globals: marked */
'use strict';

var BASE = '../reports';

// 数据
var ALL = [];          // 完整数据（含详情）
var LIST = [];         // 列表用数据（仅摘要）
var CUR = null;        // 当前详情视频数据

// UI state
var UI = {
  query: '',
  sort: 'views_desc',
  audience: 'all',
  issueRange: 'all',
  pageSize: 8,
  visible: 8,
  listReady: false,
  loading: false,
  lastError: ''
};

// 删除 / 回收站（本地存储）
var TRASH_KEY = 'audit_report_trash_v1';
var PURGED_KEY = 'audit_report_purged_v1';
var TRASH = {};   // { vid: {vid,titleZh,titleEn,channel,deletedAt} }
var PURGED = {};  // { vid: 1 }

// 播放器
var player = null;    // YT.Player 实例
var subTimer = null;  // 字幕轮询 timer
var subAutoScroll = true; // 字幕自动滚动开关
var hmCanvas = null;  // 热力图 canvas
var hmCtx = null;
var calData = null;   // heatmap-calibration.json

// ── YouTube IFrame API ──
var ytReady = new Promise(function(resolve) {
  window.onYouTubeIframeAPIReady = resolve;
});
(function() {
  var s = document.createElement('script');
  s.src = 'https://www.youtube.com/iframe_api';
  document.head.appendChild(s);
})();

// ── DOM ──
function $(id) { return document.getElementById(id); }

function toast(msg, type) {
  var el = $('toast');
  if (!el) return;
  el.textContent = msg;
  el.className = 'toast show' + (type ? (' ' + type) : '');
  clearTimeout(el._tid);
  el._tid = setTimeout(function() { el.className = 'toast'; }, 2200);
}

// ── 工具函数 ──
function fmtN(n) {
  if (n == null || n === '' || n === 0) return '—';
  n = +n;
  if (!Number.isFinite(n)) return '—';
  if (n >= 1e9) return (n / 1e9).toFixed(1) + 'B';
  if (n >= 1e6) return (n / 1e6).toFixed(1) + 'M';
  if (n >= 1e3) return (n / 1e3).toFixed(1) + 'K';
  return n.toLocaleString();
}
// 播放量分档：总播放量 50万/200万/500万；日均 10万/50万/100万
function getTierLevel(n, t1, t2, t3) {
  if (!n || !Number.isFinite(+n)) return 0;
  if (n >= t3) return 3;
  if (n >= t2) return 2;
  if (n >= t1) return 1;
  return 0;
}
function getViewsTier(n) { return getTierLevel(n, 500000, 2000000, 5000000); }
function getDailyTier(n) { return getTierLevel(n, 100000, 500000, 1000000); }
function tierClass(prefix, level) { return level ? (prefix + '-' + level) : ''; }
function hotBadge(level) { return level >= 3 ? '<span class="hot-badge">爆款</span>' : ''; }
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
function scoreLetter(s) {
  var m = normalizeScoreText(s).match(/[A-F]/);
  return m ? m[0] : '—';
}
function scoreClass(s) {
  var letter = scoreLetter(s);
  return letter === '—' ? 'score-B' : ('score-' + letter);
}
function thumbUrl(vid) { return 'https://i.ytimg.com/vi/' + vid + '/hqdefault.jpg'; }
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
    .split(/[\/,，;；、\s]+/)
    .map(function(x) { return x.trim(); })
    .filter(Boolean);
}
// 任务流状态（提交即见 + 实时进度）
var TASKS = {
  items: [],
  map: {},
  limit: 12,
  focusedTaskId: '',
  detailTaskId: '',
  detailLogs: {},
  detailLoading: false,
  retryingTaskId: '',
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
  if (s === 'step0.5') return 'Step0.5 分镜';
  if (s === 'step0.8') return 'Step0.8 锚点';
  if (s === 'step1' || s === 'step1_story' || s === 'step1_data') return 'Step1 分析';
  if (s === 'step1_ops') return 'Step1 运营汇总';
  if (s === 'step1_cover') return '封面分析';
  if (s === 'step3') return 'Step3 蒸馏';
  if (s === 'step3.5') return 'Step3.5 自审';
  if (s === 'step3.6') return 'Step3.6 修正';
  if (s === 'write_report') return '写入报告';
  if (s === 'pipeline_done') return '主流程完成';
  if (s === 'sync_assets') return '同步前端';
  if (s === 'sync_assets_retrying') return '重试同步中';
  if (s === 'completed') return '任务完成';
  if (s === 'failed') return '执行失败';
  return stage;
}

function taskErrorCodeText(code) {
  var c = String(code || '').toLowerCase();
  if (c === 'sync_assets_failed') return '前端资源同步失败';
  return code || '—';
}

function taskFailureHint(task) {
  if (!task || task.status !== 'failed') return '';
  if (task.error_code === 'sync_assets_failed') {
    return '主流程通常已经完成，当前失败点在“同步前端资源”。可以先查看日志，再点“重试同步”，不用重跑整条 pipeline。';
  }
  return '这是任务执行失败。请先看失败原因和日志，确认是模型、网络还是输入数据问题。';
}

function buildTaskUrl(taskId, vid) {
  var q = 'report-list.html';
  var params = [];
  if (vid) params.push('vid=' + encodeURIComponent(vid));
  if (taskId) params.push('taskId=' + encodeURIComponent(taskId));
  if (params.length) q += '?' + params.join('&');
  return q;
}

function setTaskHistoryState(taskId, vid, replace) {
  var next = buildTaskUrl(taskId, vid);
  var state = { taskId: taskId || '', vid: vid || '' };
  if (replace) history.replaceState(state, '', next);
  else history.pushState(state, '', next);
}

function normalizeTask(raw) {
  if (!raw || !raw.task_id) return null;
  var status = String(raw.status || 'queued').toLowerCase();
  if (!/^(queued|running|completed|failed)$/.test(status)) status = 'queued';

  var prev = raw && raw.task_id ? TASKS.map[String(raw.task_id)] : null;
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
    error_code: String(raw.error_code || ''),
    can_retry_sync: !!raw.can_retry_sync,
    artifact_summary:
      raw && raw.artifact_summary && typeof raw.artifact_summary === 'object'
        ? raw.artifact_summary
        : prev && prev.artifact_summary
          ? prev.artifact_summary
          : null,
    logs: Array.isArray(raw.logs)
      ? raw.logs.map(function(line) { return String(line || ''); }).filter(Boolean)
      : [],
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
  TASKS.items.sort(function(a, b) {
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

  TASKS.items.sort(function(a, b) {
    return taskSortValue(b) - taskSortValue(a);
  });
  if (TASKS.items.length > TASKS.limit) {
    TASKS.items = TASKS.items.slice(0, TASKS.limit);
    var nextMap = {};
    for (var i = 0; i < TASKS.items.length; i++) nextMap[TASKS.items[i].task_id] = TASKS.items[i];
    TASKS.map = nextMap;
  }
}

function isTaskReady(task) {
  if (!task || !task.vid) return false;
  return LIST.some(function(v) {
    return v.vid === task.vid;
  });
}

function buildInlineTaskItems() {
  var items = [];
  for (var i = 0; i < TASKS.items.length; i++) {
    var task = TASKS.items[i];
    if (!task || !task.task_id) continue;
    if (task.vid && (isTrashed(task.vid) || isPurged(task.vid))) continue;
    if (task.status === 'completed' && isTaskReady(task)) continue;
    items.push(task);
  }
  items.sort(function(a, b) {
    return taskSortValue(b) - taskSortValue(a);
  });
  return items;
}

function renderInlineTaskCard(task) {
  var pct = parseTaskProgress(task.progress);
  var statusText = taskStatusText(task.status);
  var stageText = task.status === 'completed' && !isTaskReady(task)
    ? '等待入列'
    : taskStageText(task.stage);
  var typeText = task.type === 'text' ? '文本任务' : '视频任务';
  var thumb = task.type === 'text'
    ? '../assets/icons/icon-data.svg'
    : (task.vid ? thumbUrl(task.vid) : '../assets/icons/icon-data.svg');
  var createdText = fmtDt(task.created_at);
  var dateText = createdText && createdText !== '—' ? '提交 ' + createdText : '刚刚提交';
  var lineText = task.line ||
    (task.status === 'failed'
      ? task.error || '任务执行失败，请稍后重试'
      : task.status === 'completed'
        ? '报告已生成并同步，可在列表查看'
        : task.stage === 'sync_assets'
          ? '报告已生成，正在同步到前端…'
          : task.stage === 'pipeline_done'
            ? '主流程已完成，准备同步前端…'
            : '任务已提交，正在处理中…');
  var taskStateClass = String(task.status || '').toLowerCase();
  var cls = 'vid-card vid-card-task task-' + esc(taskStateClass);
  if (TASKS.focusedTaskId && task.task_id === TASKS.focusedTaskId) cls += ' task-focused';

  return '<div class="' +
    cls +
    '" role="button" tabindex="0" data-task-id="' +
    esc(task.task_id) +
    '" aria-label="查看任务 ' +
    esc(task.title || task.vid || task.task_id) +
    '">' +
    '<div class="task-score-float">' + pct + '%</div>' +
    '<div class="thumb thumb-task">' +
    '<img src="' + esc(thumb) + '" alt="" loading="lazy">' +
    '<div class="thumb-overlay"></div>' +
    '<span class="dur-badge">' + esc(typeText) + '</span>' +
    '<span class="hitrate-badge none">' + esc(statusText) + '</span>' +
    '</div>' +
    '<div class="vid-info">' +
    '<div class="card-headline">' +
    '<div class="title-wrap">' +
    '<div class="title-zh">' + esc(task.title || task.vid || task.task_id) + '</div>' +
    '<div class="title-en">' + esc(task.vid || task.task_id) + '</div>' +
    '</div>' +
    '<span class="task-pill">' + esc(typeText) + '</span>' +
    '</div>' +
    '<div class="channel-row"><span>' + esc(stageText) + '</span><span class="dot">·</span><span>' + esc(dateText) + '</span></div>' +
    '<div class="task-inline-progress-row"><span class="task-status">' + esc(statusText) + '</span><span class="task-progress">' + pct + '%</span></div>' +
    '<div class="task-progress-track"><div class="task-progress-bar" style="width:' + pct + '%"></div></div>' +
    '<div class="oneliner oneliner-task">' + esc(lineText) + '</div>' +
    (task.status === 'failed' && task.error ? '<div class="task-error">' + esc(task.error) + '</div>' : '') +
    '<div class="tags">' +
    '<span class="tag task-tag">' + esc(statusText) + '</span>' +
    '<span class="tag task-tag">' + esc(stageText) + '</span>' +
    '</div>' +
    '</div>' +
    '</div>';
}

function focusTaskInList(taskId) {
  TASKS.focusedTaskId = taskId || '';
  var task = TASKS.map[TASKS.focusedTaskId || ''];
  if (task && task.vid && task.status === 'completed' && isTaskReady(task)) {
    openDetailByVid(task.vid);
    return;
  }
  renderList();
  if (taskId) openTaskDrawer(taskId, { keepVid: !!(CUR && CUR.vid) });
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
    var data = await fetch('/api/tasks?limit=' + TASKS.limit + '&_=' + Date.now(), {
      cache: 'no-store'
    }).then(function(r) {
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
  TASKS.detailTaskId = TASKS.focusedTaskId || '';
  connectTaskSse();
  fetchTasks(false);
  startTaskPolling();
}

function getTaskLogsCache(taskId) {
  return TASKS.detailLogs[taskId] || [];
}

async function fetchTaskDetail(taskId) {
  if (!taskId) return null;
  var data = await fetch('/api/tasks/' + encodeURIComponent(taskId) + '?_=' + Date.now(), {
    cache: 'no-store'
  }).then(function(r) {
    if (!r.ok) throw new Error('HTTP ' + r.status);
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
    var data = await fetch('/api/tasks/' + encodeURIComponent(taskId) + '/logs?limit=200&_=' + Date.now(), {
      cache: 'no-store'
    }).then(function(r) {
      if (!r.ok) throw new Error('HTTP ' + r.status);
      return r.json();
    });
    var logs = Array.isArray(data && data.logs)
      ? data.logs.map(function(line) { return String(line || ''); }).filter(Boolean)
      : [];
    TASKS.detailLogs[taskId] = logs;
    return logs;
  } catch (e) {
    if (!silent) toast('任务日志加载失败：' + (e.message || e), 'error');
    return getTaskLogsCache(taskId);
  }
}

function closeTaskDrawer(skipHistory) {
  var drawer = $('taskDrawer');
  if (drawer) drawer.hidden = true;
  TASKS.detailTaskId = '';
  if (TASKS.focusedTaskId && TASKS.map[TASKS.focusedTaskId]) renderList();
  if (skipHistory) return;
  if (CUR && CUR.vid) {
    setTaskHistoryState('', CUR.vid, false);
    return;
  }
  setTaskHistoryState('', '', false);
}

function renderTaskDrawer() {
  var drawer = $('taskDrawer');
  var body = $('taskDrawerBody');
  var sub = $('taskDrawerSub');
  var retryBtn = $('taskRetrySyncBtn');
  var refreshBtn = $('taskRefreshBtn');
  if (!drawer || !body || !sub || !retryBtn || !refreshBtn) return;

  var taskId = TASKS.detailTaskId || TASKS.focusedTaskId;
  var task = taskId ? TASKS.map[taskId] : null;
  if (!taskId || !task) {
    drawer.hidden = true;
    return;
  }

  drawer.hidden = false;
  var logs = getTaskLogsCache(taskId);
  var statusText = taskStatusText(task.status);
  var stageText = task.status === 'completed' && !isTaskReady(task)
    ? '等待入列'
    : taskStageText(task.stage);
  var pct = parseTaskProgress(task.progress);
  var errorText = task.error || task.line || '—';
  var canRetry = !!task.can_retry_sync;
  var isRetrying = TASKS.retryingTaskId === taskId;

  sub.textContent = task.status === 'failed'
    ? '可查看失败原因、最近日志，并在支持时仅重试同步'
    : '可查看当前阶段、最近日志和同步状态';

  retryBtn.hidden = !canRetry;
  retryBtn.disabled = isRetrying;
  retryBtn.textContent = isRetrying ? '重试中...' : '重试同步';
  refreshBtn.disabled = TASKS.detailLoading;

  var artifactMetricsHtml = buildTaskArtifactMetricCards(task);

  body.innerHTML = '<div class="task-drawer-card">' +
    '<div class="task-drawer-title">' + esc(task.title || task.vid || task.task_id) + '</div>' +
    '<div class="task-drawer-meta">' +
    '<span class="tag task-tag">' + esc(statusText) + '</span>' +
    '<span class="tag task-tag">' + esc(stageText) + '</span>' +
    (task.error_code ? '<span class="tag task-tag">' + esc(taskErrorCodeText(task.error_code)) + '</span>' : '') +
    '</div>' +
    '</div>' +
    '<div class="task-drawer-card task-drawer-progress">' +
    '<div class="task-drawer-progress-head"><span>任务进度</span><span>' + pct + '%</span></div>' +
    '<div class="task-progress-track"><div class="task-progress-bar" style="width:' + pct + '%"></div></div>' +
    '<div class="task-drawer-hint">' + esc(task.line || (task.status === 'completed' ? '任务已完成' : '暂无最近进展')) + '</div>' +
    '</div>' +
    '<div class="task-drawer-grid">' +
    '<div class="task-drawer-kv"><div class="k">任务 ID</div><div class="v">' + esc(task.task_id) + '</div></div>' +
    '<div class="task-drawer-kv"><div class="k">视频 ID</div><div class="v">' + esc(task.vid || '—') + '</div></div>' +
    '<div class="task-drawer-kv"><div class="k">提交时间</div><div class="v">' + esc(fmtDt(task.created_at)) + '</div></div>' +
    '<div class="task-drawer-kv"><div class="k">最近更新</div><div class="v">' + esc(fmtDt(task.updated_at)) + '</div></div>' +
    '</div>' +
    artifactMetricsHtml +
    (task.status === 'failed'
      ? '<div class="task-drawer-card">' +
        '<div class="task-drawer-title">失败原因</div>' +
        '<div class="task-drawer-error">' + esc(errorText) + '</div>' +
        (taskFailureHint(task) ? '<div class="task-drawer-hint">' + esc(taskFailureHint(task)) + '</div>' : '') +
        '</div>'
      : '') +
    '<div class="task-log-box">' +
    '<div class="task-log-head"><span class="task-log-title">最近日志</span><span class="task-log-meta">' + esc(logs.length ? ('共 ' + logs.length + ' 行') : '暂无日志') + '</span></div>' +
    '<div class="task-log-body">' +
    (logs.length
      ? logs.map(function(line) { return '<div class="task-log-line">' + esc(line) + '</div>'; }).join('')
      : '<div class="task-log-empty">还没有可显示的任务日志。</div>') +
    '</div></div>';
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
    toast('任务详情加载失败：' + (e.message || e), 'error');
  } finally {
    TASKS.detailLoading = false;
    renderList();
    renderTaskDrawer();
  }

  if (!opts.skipHistory) {
    var task = TASKS.map[taskId];
    setTaskHistoryState(taskId, opts.keepVid ? (task && task.vid) || (CUR && CUR.vid) : '', false);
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
    if (!silent) toast('任务刷新失败：' + (e.message || e), 'error');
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
    var data = await fetch('/api/tasks/' + encodeURIComponent(id) + '/retry-sync', {
      method: 'POST'
    }).then(async function(r) {
      var text = await r.text();
      var body = {};
      try {
        body = text ? JSON.parse(text) : {};
      } catch (_) {
        body = {};
      }
      if (!r.ok) {
        var msg = (body && body.error) || ('HTTP ' + r.status);
        if (body && body.task) upsertTask(body.task);
        throw new Error(msg);
      }
      return body;
    });
    if (data && data.task) upsertTask(data.task);
    await refreshTaskDrawer(id, true);
    toast('已触发同步重试');
    scheduleListReload(1200);
  } catch (e) {
    await refreshTaskDrawer(id, true);
    toast('重试同步失败：' + (e.message || e), 'error');
  } finally {
    TASKS.retryingTaskId = '';
    renderList();
    renderTaskDrawer();
  }
}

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

  if (chainIdx === -1) {
    return { flowSteps: [], rest: trimBlankEdges(src) };
  }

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

  if (flowSteps.length < 2) {
    return { flowSteps: [], rest: trimBlankEdges(src) };
  }

  var restLines = [];
  for (var k = 0; k < lines.length; k++) {
    if (k !== chainIdx) restLines.push(lines[k]);
  }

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
          var plain = stripMdPrefix(line);
          if (/^(支撑点|情绪支撑点|2-4条支撑点)\s*[：:]?\s*$/.test(plain)) {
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

  return {
    flowSteps: flowSteps,
    rest: trimBlankEdges(restLines.join('\n'))
  };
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
function nowIso() { return new Date().toISOString(); }
function fmtDt(iso) {
  if (!iso) return '—';
  var d = new Date(iso);
  if (isNaN(d.getTime())) return '—';
  return d.toLocaleString();
}
function formatTaskMetricNumber(value, digits) {
  if (value == null || value === '') return '—';
  var n = Number(value);
  if (!Number.isFinite(n)) return '—';
  return n.toFixed(Math.max(0, digits == null ? 0 : digits));
}
function formatTaskMetricPercent(value) {
  if (value == null || value === '') return '—';
  var n = Number(value);
  if (!Number.isFinite(n)) return '—';
  return (n * 100).toFixed(1) + '%';
}
function buildTaskArtifactMetricCards(task) {
  var summary = task && task.artifact_summary;
  if (!summary || typeof summary !== 'object' || !summary.available) return '';

  var pipeline = summary.pipeline_metrics || null;
  var translation = summary.translation_metrics || null;
  var alert = summary.alert || null;
  var cards = [];
  var stageTableHtml = '';

  if (pipeline && pipeline.stages && typeof pipeline.stages === 'object') {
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

    cards.push('<div class="task-drawer-kv"><div class="k">Pipeline 总耗时</div><div class="v">' + esc(formatMetricSec(pipeline.total_sec || 0)) + '</div></div>');
    cards.push('<div class="task-drawer-kv"><div class="k">阶段数</div><div class="v">' + esc(String(Number(pipeline.stage_count || stageKeys.length || 0))) + '</div></div>');
    cards.push('<div class="task-drawer-kv"><div class="k">累计 tokens</div><div class="v">' + esc(hasTokens ? fmtN(tokens) : '—') + '</div></div>');
    cards.push('<div class="task-drawer-kv"><div class="k">返工阶段</div><div class="v">' + esc(retryStages.length ? retryStages.length + ' 个' : '无') + '</div></div>');

    var preferred = [
      'step1_story',
      'step1_data',
      'step1_cover',
      'step1_ops',
      'step3',
      'step3_5',
      'step3_retry',
      'step3_5_retry',
      'write_report'
    ];
    var stageOrder = [];
    var seen = {};
    for (var p = 0; p < preferred.length; p++) {
      if (Object.prototype.hasOwnProperty.call(pipeline.stages, preferred[p]) && !seen[preferred[p]]) {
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
      var stageRows = '';
      for (var s = 0; s < stageOrder.length; s++) {
        var stageName = stageOrder[s];
        var stageItem = pipeline.stages[stageName] || {};
        var stageTokenText = formatMetricTokens(stageItem.tokens);
        stageRows +=
          '<div class="metrics-row' +
          (stageName.indexOf('retry') >= 0 ? ' is-retry' : '') +
          '">' +
          '<div class="metrics-stage">' + esc(pipelineStageLabel(stageName)) + '</div>' +
          '<div class="metrics-sec">' + esc(formatMetricSec(stageItem.sec)) + '</div>' +
          '<div class="metrics-tokens">' + (stageTokenText ? esc(stageTokenText) : '—') + '</div>' +
          '</div>';
      }
      stageTableHtml = '<div class="task-drawer-card">' +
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
    cards.push('<div class="task-drawer-kv"><div class="k">术语一致率</div><div class="v">' + esc(formatTaskMetricPercent(translation.term_consistency)) + '</div></div>');
    cards.push('<div class="task-drawer-kv"><div class="k">时间戳有效率</div><div class="v">' + esc(formatTaskMetricPercent(translation.timestamp_validity)) + '</div></div>');
    cards.push('<div class="task-drawer-kv"><div class="k">碎片比例</div><div class="v">' + esc(formatTaskMetricPercent(translation.fragment_ratio)) + '</div></div>');
    cards.push('<div class="task-drawer-kv"><div class="k">翻译返工</div><div class="v">' + esc(translation.rework_triggered ? '已触发（' + String(Number(translation.rework_round_count || 0)) + ' 轮）' : '未触发') + '</div></div>');
  }

  if (alert) {
    cards.push('<div class="task-drawer-kv"><div class="k">告警状态</div><div class="v">' + esc(alert.has_alerts ? '有告警' : alert.exists ? '无告警' : '未生成') + '</div></div>');
    cards.push('<div class="task-drawer-kv"><div class="k">告警数量</div><div class="v">' + esc(String(Number(alert.count || 0))) + '</div></div>');
  }

  if (!cards.length && !stageTableHtml) return '';
  return '<div class="task-drawer-card">' +
    '<div class="task-drawer-title">产物指标摘要</div>' +
    '<div class="task-drawer-grid">' + cards.join('') + '</div></div>' +
    stageTableHtml;
}
function countObj(o) { return Object.keys(o || {}).length; }
function isTrashed(vid) { return !!TRASH[vid]; }
function isPurged(vid) { return !!PURGED[vid]; }

function loadTrashState() {
  try { TRASH = JSON.parse(localStorage.getItem(TRASH_KEY) || '{}') || {}; } catch (_) { TRASH = {}; }
  try { PURGED = JSON.parse(localStorage.getItem(PURGED_KEY) || '{}') || {}; } catch (_) { PURGED = {}; }
}
function saveTrashState() {
  localStorage.setItem(TRASH_KEY, JSON.stringify(TRASH));
  localStorage.setItem(PURGED_KEY, JSON.stringify(PURGED));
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

function parseAuditVerdict(md) {
  var m = md.match(/<!--audit-verdict:(.*?)-->/);
  if (!m) return {};
  try { return JSON.parse(m[1]); } catch (e) { return {}; }
}

function toCount(value) {
  if (value == null || value === '') return 0;
  var n = Number(value);
  return Number.isFinite(n) ? n : 0;
}

function getReportImprovementCount(metaObj, fallbackValue) {
  if (fallbackValue != null && fallbackValue !== '') return toCount(fallbackValue);
  if (!metaObj || typeof metaObj !== 'object') return 0;
  if (metaObj.improvement_count != null && metaObj.improvement_count !== '') {
    return toCount(metaObj.improvement_count);
  }
  return toCount(metaObj.issues);
}

function getAuditIssueCount(auditObj, fallbackValue) {
  if (fallbackValue != null && fallbackValue !== '') return toCount(fallbackValue);
  if (!auditObj || typeof auditObj !== 'object') return 0;
  return Array.isArray(auditObj.issues) ? auditObj.issues.length : 0;
}

function parsePipelineModels(md) {
  var m = md.match(/<!--pipeline-models:(.*?)-->/);
  if (!m) return {};
  try { return JSON.parse(m[1]); } catch (e) { return {}; }
}

function normalizePipelineMetrics(raw) {
  if (!raw || typeof raw !== 'object') return null;
  var stages = raw.stages;
  if (!stages || typeof stages !== 'object') return null;

  var outStages = {};
  for (var k in stages) {
    if (!Object.prototype.hasOwnProperty.call(stages, k)) continue;
    var item = stages[k] || {};
    var sec = Number(item.sec);
    var stageObj = {
      sec: Number.isFinite(sec) ? sec : 0
    };
    if (item.tokens != null && item.tokens !== '') {
      stageObj.tokens = item.tokens;
    }
    outStages[k] = stageObj;
  }

  var total = Number(raw.total_sec);
  return {
    vid: String(raw.vid || ''),
    generated_at: String(raw.generated_at || ''),
    total_sec: Number.isFinite(total) ? total : 0,
    stages: outStages
  };
}

function getModelForSection(secType, pipelineModels, itemCoverModel) {
  if (secType === 'cover' && itemCoverModel) {
    return String(itemCoverModel).split('@')[0] || '';
  }
  if (!pipelineModels || !Object.keys(pipelineModels).length) return '';
  var map = {
    'conclusion': 'step3',
    'audience': 'step3',
    'data': 'step3',
    'route': 'step3',
    'highlights': 'step1_a',
    'fix': 'step2_b',
    'combo': 'step2_b',
    'bonus': 'step2_b',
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
  var m = md.match(/## 一句话结论\s*\n+(.+)/);
  return m ? m[1].trim() : '';
}

// 评分排序：A+ > A > A- > B+ ... > —
function scoreRank(score) {
  if (!score || score === '—') return -9999;
  var s = String(score).trim().toUpperCase();
  var base = s.charCodeAt(0);
  if (base < 65 || base > 90) return -9999;
  var letter = 90 - base; // A 最大
  var bonus = 0;
  if (s.indexOf('+') >= 0) bonus = 0.3;
  if (s.indexOf('-') >= 0) bonus = -0.3;
  return letter + bonus;
}

function issueOk(v) {
  if (UI.issueRange === 'all') return true;
  var n = toCount(v.reportImprovementCount);
  if (UI.issueRange === '0') return n === 0;
  if (UI.issueRange === '1-2') return n >= 1 && n <= 2;
  if (UI.issueRange === '3+') return n >= 3;
  return true;
}

function audienceOk(v) {
  if (UI.audience === 'all') return true;
  var items = splitAudience(v.audience).map(normalize);
  return items.indexOf(normalize(UI.audience)) >= 0;
}

function queryOk(v) {
  var q = normalize(UI.query);
  if (!q) return true;
  var hay = [v.titleZh, v.titleEn, v.channel, v.oneliner, v.audience].map(normalize).join(' ');
  return hay.indexOf(q) >= 0;
}

function applySort(list) {
  var sort = UI.sort;
  var out = list.slice();
  out.sort(function(a, b) {
    if (sort === 'views_desc') return (b.views || 0) - (a.views || 0);
    if (sort === 'audit_issues_desc') return toCount(b.auditIssueCount) - toCount(a.auditIssueCount);
    if (sort === 'upload_desc') return String(b.uploadDate || '').localeCompare(String(a.uploadDate || ''));
    if (sort === 'score_desc') return scoreRank(b.score) - scoreRank(a.score);
    return 0;
  });
  return out;
}

function computeList() {
  var filtered = LIST.filter(function(v) {
    if (isTrashed(v.vid) || isPurged(v.vid)) return false;
    return queryOk(v) && audienceOk(v) && issueOk(v);
  });
  filtered = applySort(filtered);
  return filtered;
}

function updateCountLabel(reportTotal, taskCountOrVisible) {
  var label = $('countLabel');
  if (!label) return;
  var taskCount = Math.max(0, (taskCountOrVisible || 0) - (reportTotal || 0));
  if (!UI.listReady && taskCount <= 0) {
    label.textContent = '加载中…';
    return;
  }
  if (!UI.listReady && taskCount > 0) {
    label.textContent = '报告加载中，进行中任务 ' + taskCount + ' 个';
    return;
  }
  label.textContent = '共 ' + reportTotal + ' 个报告' + (taskCount > 0 ? '，进行中任务 ' + taskCount + ' 个' : '');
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

function renderList() {
  var reports = computeList();
  var taskItems = buildInlineTaskItems();
  var displayList = taskItems.concat(reports);
  var totalCards = displayList.length;
  var visible = Math.min(UI.visible, totalCards);

  updateCountLabel(reports.length, taskItems.length);

  var el = $('vidList');
  if (!el) return;

  if (!UI.listReady && !taskItems.length) {
    el.innerHTML = '<div class="loading">加载中…</div>';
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
  for (var i = 0; i < visible; i++) {
    var item = displayList[i];
    if (item && item.task_id) {
      html += renderInlineTaskCard(item);
      continue;
    }

    var v = item;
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
    html += '<div class="vid-card" role="button" tabindex="0" data-vid="' + esc(v.vid) + '" aria-label="打开报告 ' + esc(v.titleZh || v.titleEn || v.vid) + '">'
      + '<div class="score-float ' + scoreClass(v.score) + '">' + esc(scoreLetter(v.score)) + '</div>'
      + '<div class="thumb">'
      + '<img src="' + thumbUrl(v.vid) + '" alt="" loading="lazy">'
      + '<div class="thumb-overlay">'
      + '<span class="dur-badge">' + fmtDur(v.duration) + '</span>'
      + '<span class="hitrate-badge ' + cardHitClass + '">' + esc(cardHitText) + '</span>'
      + '</div></div>'
      + '<div class="vid-info">'
      + '<div class="card-headline">'
      + '<div class="title-wrap">'
      + (v.titleZh ? '<div class="title-zh">' + esc(v.titleZh) + '</div>' : '')
      + '<div class="title-en">' + esc(v.titleEn || v.vid) + '</div>'
      + '</div>'
      + '<button class="mini-del" type="button" data-del="' + esc(v.vid) + '" aria-label="删除报告">🗑</button>'
      + '</div>'
      + '<div class="channel-row">'
      + '<span class="channel-name">' + esc(v.channel || '—') + '</span>'
      + '<span class="dot">·</span>'
      + '<span>' + fmtDate(v.uploadDate) + '</span>'
      + '</div>'
      + '<div class="stats-row">'
      + '<span class="s meta-views ' + tierClass('views-tier', viewsTier) + '">▶ <span class="val">' + fmtN(v.views) + '</span>' + hotBadge(viewsTier) + '</span>'
      + '<span class="s">👍 <span class="val">' + fmtN(v.likes) + '</span></span>'
      + '<span class="s">💬 <span class="val">' + fmtN(v.comments) + '</span></span>'
      + '<span class="s meta-daily ' + tierClass('daily-tier', dailyTier) + '">📈 日均 <span class="daily">' + fmtN(v.dailyViews) + '</span>' + hotBadge(dailyTier) + '</span>'
      + '<span class="s">❤️ <span class="like-rate">' + likeRate(v.likes, v.views) + '</span></span>'
      + '</div>'
      + '<div class="oneliner">' + esc(v.oneliner || '—') + '</div>'
      + '<div class="tags">'
      + splitAudience(v.audience).map(function(a) { return '<span class="tag aud">👥 ' + esc(a) + '</span>'; }).join('')
      + ('<span class="tag issues">' + toCount(v.reportImprovementCount) + ' 个改进点</span>')
      + '</div>'
      + '</div>'
      + '</div>';
  }
  el.innerHTML = html;

  var btns = el.querySelectorAll('.vid-card');
  for (var j = 0; j < btns.length; j++) {
    btns[j].addEventListener('click', function(e) {
      if (e.target && e.target.closest && e.target.closest('[data-del]')) return;
      var taskId = this.getAttribute('data-task-id');
      if (taskId) {
        focusTaskInList(taskId);
        return;
      }
      var vid = this.getAttribute('data-vid');
      openDetailByVid(vid);
    });
    btns[j].addEventListener('keydown', function(e) {
      if (e.key !== 'Enter' && e.key !== ' ') return;
      if (e.target && e.target.closest && e.target.closest('[data-del]')) return;
      e.preventDefault();
      var taskId = this.getAttribute('data-task-id');
      if (taskId) {
        focusTaskInList(taskId);
        return;
      }
      var vid = this.getAttribute('data-vid');
      openDetailByVid(vid);
    });
  }

  var delBtns = el.querySelectorAll('[data-del]');
  for (var k = 0; k < delBtns.length; k++) {
    delBtns[k].addEventListener('click', function(e) {
      e.stopPropagation();
      var vid = this.getAttribute('data-del');
      deleteReportByVid(vid);
    });
  }

  var moreBtn = $('loadMoreBtn');
  if (moreBtn) {
    if (visible < totalCards) {
      moreBtn.style.display = 'inline-flex';
      moreBtn.textContent = '加载更多（' + (totalCards - visible) + '）';
    } else {
      moreBtn.style.display = 'none';
    }
  }
}

// ── 字幕解析 ──
function parseSubs(text) {
  if (!text) return [];
  var lines = text.split('\n'), result = [];
  for (var i = 0; i < lines.length; i++) {
    var m = lines[i].match(/^\[(\d{1,3}):(\d{2})\]\s*(.+)/);
    if (m) {
      result.push({ sec: parseInt(m[1]) * 60 + parseInt(m[2]), text: m[3].trim() });
    }
  }
  return result;
}

// ── 章节解析 ──
var SEC_MAP = [
  { re: /一句话结论/, type: 'conclusion', icon: '💡' },
  { re: /目标观众/, type: 'audience', icon: '👥' },
  { re: /数据解读/, type: 'data', icon: '📊' },
  { re: /内核路线/, type: 'route', icon: '🧭' },
  { re: /精彩段落/, type: 'highlights', icon: '⭐' },
  { re: /最佳改法/, type: 'fix', icon: '🔧' },
  { re: /推荐组合/, type: 'combo', icon: '📋' },
  { re: /锦上添花/, type: 'bonus', icon: '✨' },
  { re: /标题备选/, type: 'title', icon: '🏷️' },
  { re: /选题标签/, type: 'tags', icon: '🔖' },
  { re: /好桥段/, type: 'patterns', icon: '🎬' },
  { re: /封面分析|封面评分|第一眼冲击|情绪传达|信息层次|点击欲望|竞品对标|信息缺口|改进建议|情绪与受众/, type: 'cover', icon: '🖼️' }
];
function classifySec(t) {
  for (var i = 0; i < SEC_MAP.length; i++) {
    if (SEC_MAP[i].re.test(t)) return SEC_MAP[i];
  }
  return { type: 'default', icon: '📄' };
}
function parseSections(md) {
  var clean = md.replace(/<!--meta:.*?-->\s*\n?/, '');
  var lines = clean.split('\n'), secs = [], cur = null;
  for (var i = 0; i < lines.length; i++) {
    var hm = lines[i].match(/^## (.+)/);
    if (hm) { if (cur) secs.push(cur); cur = { title: hm[1].trim(), lines: [] }; }
    else if (cur) cur.lines.push(lines[i]);
  }
  if (cur) secs.push(cur);
  return secs;
}

// ── 时间戳渲染（可点击跳转播放） ──
function renderTS(html) {
  // Step 1: [MM:SS] or [MM:SS-MM:SS] 方括号包裹
  html = html.replace(/\[(\d{1,3}:\d{2}(?::\d{2})?(?:\s*[-–]\s*\d{1,3}:\d{2}(?::\d{2})?)?)\]/g,
    '<span class="ts" onclick="seekTS(this)" data-ts="$1">[$1]</span>');
  // Step 2: 【MM:SS】中文方括号
  html = html.replace(/【(\d{1,3}:\d{2}(?::\d{2})?(?:\s*[-–]\s*\d{1,3}:\d{2}(?::\d{2})?)?)】/g,
    '<span class="ts" onclick="seekTS(this)" data-ts="$1">[$1]</span>');
  // Step 3: 裸时间范围 MM:SS-MM:SS（跳过已在 span 内的）
  html = html.replace(/(\d{1,3}:\d{2}(?::\d{2})?\s*[-–]\s*\d{1,3}:\d{2}(?::\d{2})?)/g, function(match, ts, offset, str) {
    // 检查前面是否已经被包裹（在 data-ts=" 或 seekTS 之后）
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
  safeSeek(sec);
};

// ── 数据加载 ──
async function loadList() {
  UI.loading = true;
  UI.lastError = '';
  UI.listReady = false;
  setLoading('加载报告清单…');
  renderList();

  // 校准数据（可选）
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

    // 兼容：manifest 可能是 [{vid}] 或 {videos:[...]}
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
        reportImprovementCount: getReportImprovementCount(v.meta, v.report_improvement_count != null ? v.report_improvement_count : (v.issues != null ? v.issues : null)),
        auditIssueCount: v.audit_issue_count != null ? toCount(v.audit_issue_count) : null,
        oneliner: v.oneliner || '',
        coverModel: v.coverModel || v.cover_model || '',
        cal: calMap[v.vid] || null,
        hitRate: (calMap[v.vid] && Number.isFinite(calMap[v.vid].hit_rate)) ? calMap[v.vid].hit_rate : null
      };
    });

    // 若 manifest 不含摘要字段，则逐个轻量补齐（仅 md+meta，不拉字幕）
    var needBackfill = LIST.some(function(v) {
      return ((!v.oneliner && !v.score) || (!v.titleZh && !v.channel) || v.auditIssueCount == null);
    });

    if (needBackfill) {
      setLoading('清单缺少摘要字段，正在补齐（首次较慢）…');
      await backfillListSummaries(LIST);
    }

    renderAudienceOptions(LIST.filter(function(v) { return !isTrashed(v.vid) && !isPurged(v.vid); }));

    UI.listReady = true;
    UI.loading = false;
    UI.visible = UI.pageSize;
    setLoading('已加载：' + LIST.length + ' 个视频');
    renderList();

    // URL deep link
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
  // 并发限制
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
          var auditVerdict = parseAuditVerdict(md);
          v.score = v.score && v.score !== '—' ? v.score : (rm.score || v.score || '—');
          v.audience = v.audience || rm.audience || '';
          v.reportImprovementCount =
            v.reportImprovementCount == null
              ? getReportImprovementCount(rm, null)
              : v.reportImprovementCount;
          v.auditIssueCount =
            v.auditIssueCount == null
              ? getAuditIssueCount(auditVerdict, null)
              : v.auditIssueCount;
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

// ── 详情页 ──
async function openDetailByVid(vid, opts) {
  opts = opts || {};
  if (isTrashed(vid) || isPurged(vid)) {
    toast('该报告已删除，可在回收站恢复');
    return;
  }
  var v = LIST.find(function(x) { return x.vid === vid; });
  if (!v) return;

  var cached = ALL.find(function(x) { return x.vid === vid; });
  if (cached && cached.md) {
    await showDetailObject(cached, !!opts.skipHistory);
    return;
  }

  // 加载详情
  setLoading('');
  try {
    var ts = '?_=' + Date.now();
    var md = await fetch(BASE + '/' + vid + '.report.md' + ts).then(function(r) { return r.ok ? r.text() : ''; });
    var meta = await fetch(BASE + '/' + vid + '.meta.json' + ts).then(function(r) { return r.ok ? r.json() : {}; });
    var subs = [];
    var subsEn = [];
    try {
      var subText = await fetch(BASE + '/' + vid + '.zh.txt' + ts).then(function(r) { return r.ok ? r.text() : ''; });
      subs = parseSubs(subText);
    } catch (e) {}
    try {
      var subEnText = await fetch(BASE + '/' + vid + '.en.txt' + ts).then(function(r) { return r.ok ? r.text() : ''; });
      subsEn = parseSubs(subEnText);
    } catch (e) {}

    var rm = md ? parseMeta(md) : {};
    var auditVerdict = md ? parseAuditVerdict(md) : {};
    var metrics = null;
    try {
      var metricsRaw = await fetch(BASE + '/' + vid + '.pipeline_metrics.json' + ts).then(function(r) { return r.ok ? r.json() : null; });
      metrics = normalizePipelineMetrics(metricsRaw);
    } catch (e) {}
    var days = daysSince(meta.upload_date);
    var dv = meta.view_count ? Math.round(meta.view_count / days) : 0;

    // 校准数据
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
      metrics: metrics,
      subs: subs,
      subsEn: subsEn,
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
      reportImprovementCount: getReportImprovementCount(rm, v.reportImprovementCount),
      auditIssueCount: getAuditIssueCount(auditVerdict, v.auditIssueCount),
      auditVerdict: auditVerdict,
      heatmap: meta.heatmap || [],
      coverModel: v.coverModel || ''
    };

    // cache
    ALL.push(full);
    await showDetailObject(full, !!opts.skipHistory);

  } catch (e2) {
    toast('加载详情失败：' + (e2.message || e2), 'error');
  }
}

async function showDetailObject(v, skipHistory) {
  CUR = v;
  $('pageList').style.display = 'none';
  $('pageDetail').style.display = 'block';
  window.scrollTo(0, 0);
  if (!skipHistory) setTaskHistoryState(TASKS.detailTaskId || '', v.vid, false);

  renderVideoPanel(v);
  renderReportPanel(v);

  await ytReady;
  initPlayer(v.vid);
}

function renderVideoPanel(v) {
  var el = $('videoPanel');
  if (!el) return;
  var html = '<div id="ytPlayerWrap"><div id="ytPlayer"></div></div>';

  // 热力图紧贴视频下方
  if (v.heatmap && v.heatmap.length) {
    html += '<div class="hm-bar">'
      + '<div class="hm-canvas-wrap">'
      + '<canvas id="hmCanvas" height="32"></canvas>'
      + '<div class="hm-playhead" id="hmPlayhead"></div>'
      + '<div class="hm-highlights" id="hmHighlights"></div>'
      + '<div class="hm-cross" id="hmCross"></div>'
      + '<div class="hm-cross-label" id="hmCrossLabel"></div>'
      + '</div>'
      + '<div class="hm-ticks" id="hmTicks"></div>'
      + '</div>';
  }

  var hitRate = resolveHitRate(v);
  var hitRateText = hitRate == null ? '—' : (Math.round(hitRate * 100) + '%');
  var hitRateClass = 'mid';
  if (hitRate == null) hitRateClass = 'none';
  else if (hitRate >= 0.5) hitRateClass = 'good';
  else if (hitRate >= 0.3) hitRateClass = 'mid';
  else hitRateClass = 'bad';

  html += '<div class="vp-meta vp-meta-hit">'
    + '<span class="vp-hit-label">命中率</span>'
    + '<span class="vp-hit-value ' + hitRateClass + '">' + hitRateText + '</span>'
    + '</div>';

  if (v.heatmap && v.heatmap.length && v.cal) {
    var f1c = v.cal.f1 >= 0.5 ? 'good' : v.cal.f1 >= 0.3 ? 'mid' : 'bad';
    var hrc = v.cal.hit_rate >= 0.5 ? 'good' : v.cal.hit_rate >= 0.3 ? 'mid' : 'bad';
    html += '<div class="hm-extras">'
      + '<div class="hm-cal">'
      + '<span class="cal-badge">命中 <b class="' + hrc + '">' + Math.round(v.cal.hit_rate * 100) + '%</b></span>'
      + '<span class="cal-badge">覆盖 <b class="' + (v.cal.coverage >= 0.5 ? 'good' : v.cal.coverage >= 0.3 ? 'mid' : 'bad') + '">' + Math.round(v.cal.coverage * 100) + '%</b></span>'
      + '<span class="cal-badge">F1 <b class="' + f1c + '">' + Math.round(v.cal.f1 * 100) + '%</b></span>'
      + '</div>'
      + '<div class="hm-legend">'
      + '<span class="leg"><span class="swatch" style="background:#ffd36e"></span>高热</span>'
      + '<span class="leg"><span class="swatch" style="background:#a0bee6"></span>中热</span>'
      + '<span class="leg"><span class="swatch" style="background:#6e96d2"></span>低热</span>'
      + '<span class="leg"><span class="swatch" style="background:rgba(56,189,248,.7)"></span>精彩段落</span>'
      + '</div></div>';
  }

  var hasEn = v.subsEn && v.subsEn.length > 0;
  html += '<div class="sub-section">'
    + '<div class="sub-label">'
    + '<span class="sub-lang-tabs">'
    + '<button class="sub-lang-btn active" id="subLangZh" onclick="switchSubLang(\'zh\')" type="button">中文</button>'
    + (hasEn ? '<button class="sub-lang-btn" id="subLangEn" onclick="switchSubLang(\'en\')" type="button">原文</button>' : '')
    + '</span>'
    + '<span class="sub-count" id="subCountLabel">' + v.subs.length + ' 行</span>'
    + '<button class="sub-scroll-toggle" id="subScrollToggle" onclick="toggleSubScroll()" title="自动滚动" type="button">🔄 自动滚动</button>'
    + '</div>'
    + '<div class="sub-panel" id="subPanel">';

  html += renderSubLines(v.subs);

  html += '</div></div>';

  el.innerHTML = html;

  if (v.heatmap && v.heatmap.length) {
    setTimeout(function() { initHeatmap(v); drawHighlightsOnHeatmap(v); }, 50);
  }
}

window.seekSub = function(sec) {
  safeSeek(sec);
};

function renderSubLines(subs) {
  if (!subs || !subs.length) return '<div class="sub-empty">暂无字幕</div>';
  var html = '';
  for (var i = 0; i < subs.length; i++) {
    var s = subs[i];
    var sec = Number(s.sec || 0);
    var mm = Math.floor(sec / 60), ss = Math.floor(sec % 60);
    html += '<div class="sub-line" data-sec="' + sec + '" onclick="seekSub(' + sec + ')">'
      + '<span class="sub-ts">[' + String(mm).padStart(2, '0') + ':' + String(ss).padStart(2, '0') + ']</span>'
      + '<span class="sub-text">' + esc(s.text || '') + '</span>'
      + '</div>';
  }
  return html;
}

window.switchSubLang = function(lang) {
  if (!CUR) return;
  CUR.subLang = (lang === 'en' ? 'en' : 'zh');

  var subs = CUR.subLang === 'en' ? (CUR.subsEn || []) : (CUR.subs || []);
  var panel = $('subPanel');
  if (panel) {
    panel.scrollTop = 0;
    panel.innerHTML = renderSubLines(subs);
  }

  var countLabel = $('subCountLabel');
  if (countLabel) countLabel.textContent = subs.length + ' 行';

  // Toggle active button
  var zhBtn = $('subLangZh');
  var enBtn = $('subLangEn');
  if (zhBtn) zhBtn.classList.toggle('active', CUR.subLang === 'zh');
  if (enBtn) enBtn.classList.toggle('active', CUR.subLang === 'en');

  // 立即用当前播放时间刷新高亮/滚动
  if (player && player.getCurrentTime) {
    updateSubHighlight(player.getCurrentTime());
  }
};

window.toggleSubScroll = function() {
  subAutoScroll = !subAutoScroll;
  var btn = $('subScrollToggle');
  if (btn) {
    btn.textContent = subAutoScroll ? '🔄 自动滚动' : '⏸ 手动滚动';
    btn.classList.toggle('off', !subAutoScroll);
  }
};

function setActiveToc(secId) {
  var nodes = document.querySelectorAll('.rail-node[data-sec]');
  for (var i = 0; i < nodes.length; i++) {
    nodes[i].classList.toggle('is-active', nodes[i].getAttribute('data-sec') === secId);
  }
}

function bindReportNavSpy() {
  var root = document.querySelector('.report-panel-inner');
  if (!root) return;
  var secs = root.querySelectorAll('.sec[id]');
  if (!secs.length) return;

  function syncActive() {
    var offset = 96;
    var anchorTop = root.scrollTop + offset;
    var activeId = secs[0].id;
    for (var i = 0; i < secs.length; i++) {
      if (secs[i].offsetTop <= anchorTop) activeId = secs[i].id;
      else break;
    }
    setActiveToc(activeId);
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

  // 键盘导航：上下键切换章节
  document.addEventListener('keydown', function(e) {
    var panel = document.getElementById('reportPanel');
    if (!panel || panel.style.display === 'none') return;
    
    var nodes = document.querySelectorAll('.rail-node[data-sec]');
    if (!nodes.length) return;
    
    var current = document.querySelector('.rail-node.is-active');
    var currentIdx = current ? Array.from(nodes).indexOf(current) : 0;
    
    if (e.key === 'ArrowDown' || e.key === 'ArrowRight') {
      e.preventDefault();
      var nextIdx = Math.min(currentIdx + 1, nodes.length - 1);
      var nextNode = nodes[nextIdx];
      if (nextNode) {
        jumpToSec(nextNode.getAttribute('data-sec'));
      }
    } else if (e.key === 'ArrowUp' || e.key === 'ArrowLeft') {
      e.preventDefault();
      var prevIdx = Math.max(currentIdx - 1, 0);
      var prevNode = nodes[prevIdx];
      if (prevNode) {
        jumpToSec(prevNode.getAttribute('data-sec'));
      }
    }
  });

  syncActive();
}

function formatMetricSec(sec) {
  var n = Number(sec || 0);
  if (!Number.isFinite(n) || n < 0) n = 0;
  if (n >= 10) return n.toFixed(1) + 's';
  return n.toFixed(2) + 's';
}

function formatMetricTokens(tokens) {
  if (tokens == null || tokens === '') return '';
  var n = Number(tokens);
  if (Number.isFinite(n)) return fmtN(n);
  return String(tokens);
}

function pipelineStageLabel(stage) {
  var map = {
    step0_translate: 'Step0 翻译',
    step0_5: 'Step0.5 分镜',
    step0_8: 'Step0.8 锚点',
    step1_story: 'Step1 编剧',
    step1_data: 'Step1 数据',
    step1_cover: 'Step1 封面',
    step1_ops: 'Step1 运营',
    step1_total: 'Step1 总耗时',
    step3: 'Step3 蒸馏',
    step3_5: 'Step3.5 自审',
    step3_retry: 'Step3 返工',
    step3_5_retry: 'Step3.5 返工复审',
    step3_6: 'Step3.6 修正',
    write_report: '写入报告'
  };
  return map[stage] || stage;
}

function renderPipelineMetricsPanel(v) {
  var metrics = v && v.metrics;
  if (!metrics || !metrics.stages) return '';

  var preferred = [
    'step1_story',
    'step1_data',
    'step1_cover',
    'step1_ops',
    'step3',
    'step3_5',
    'step3_retry',
    'step3_5_retry',
    'write_report'
  ];

  var stageKeys = [];
  var seen = {};
  for (var i = 0; i < preferred.length; i++) {
    if (Object.prototype.hasOwnProperty.call(metrics.stages, preferred[i]) && !seen[preferred[i]]) {
      stageKeys.push(preferred[i]);
      seen[preferred[i]] = true;
    }
  }
  for (var k in metrics.stages) {
    if (!Object.prototype.hasOwnProperty.call(metrics.stages, k) || seen[k]) continue;
    stageKeys.push(k);
    seen[k] = true;
  }

  if (!stageKeys.length) return '';

  var retryBadges = [];
  if (Object.prototype.hasOwnProperty.call(metrics.stages, 'step3_retry')) {
    retryBadges.push('<span class="metric-pill">Step3 返工</span>');
  }
  if (Object.prototype.hasOwnProperty.call(metrics.stages, 'step3_5_retry')) {
    retryBadges.push('<span class="metric-pill">Step3.5 返工复审</span>');
  }

  var rows = '';
  for (var j = 0; j < stageKeys.length; j++) {
    var key = stageKeys[j];
    var item = metrics.stages[key] || {};
    var tokenText = formatMetricTokens(item.tokens);
    rows +=
      '<div class="metrics-row' +
      (key.indexOf('retry') >= 0 ? ' is-retry' : '') +
      '">' +
      '<div class="metrics-stage">' + esc(pipelineStageLabel(key)) + '</div>' +
      '<div class="metrics-sec">' + esc(formatMetricSec(item.sec)) + '</div>' +
      '<div class="metrics-tokens">' + (tokenText ? esc(tokenText) : '—') + '</div>' +
      '</div>';
  }

  return (
    '<div class="pipeline-metrics card-subsection">' +
    '<div class="metrics-head">' +
    '<div class="metrics-title">Pipeline 指标</div>' +
    '<div class="metrics-total">总耗时 ' + esc(formatMetricSec(metrics.total_sec)) + '</div>' +
    '</div>' +
    (retryBadges.length ? '<div class="metrics-retry-badges">' + retryBadges.join('') + '</div>' : '') +
    '<div class="metrics-table">' +
    '<div class="metrics-row metrics-header">' +
    '<div class="metrics-stage">阶段</div>' +
    '<div class="metrics-sec">耗时</div>' +
    '<div class="metrics-tokens">tokens</div>' +
    '</div>' +
    rows +
    '</div>' +
    '</div>'
  );
}

function renderReportPanel(v) {
  var el = $('reportPanel');
  if (!el) return;
  el.dataset.vid = v.vid;

  var secs = parseSections(v.md || '');
  var pipelineModels = parsePipelineModels(v.md || '');
  var arrow = '<div class="route-arrow"><svg viewBox="0 0 24 24"><path d="M5 12h14M13 6l6 6-6 6"/></svg></div>';

  // Build rail nav (anchor text style)
  var railHtml = '<div class="sec-rail" id="secRail"><div class="rail-nodes" id="railNodes">';
  for (var ri = 0; ri < secs.length; ri++) {
    if (ri > 0) railHtml += '<div class="rail-line"></div>';
    railHtml += '<button class="rail-node' + (ri === 0 ? ' is-active' : '') + '" data-sec="sec_' + ri + '" onclick="jumpToSec(\'sec_' + ri + '\')" type="button">'
      + '<span class="rail-dot"></span>'
      + '<span class="rail-tip">' + esc(secs[ri].title) + '</span>'
      + '</button>';
  }
  railHtml += '</div></div>';

  var html = railHtml + '<div class="report-panel-inner">';

  html += '<div class="rp-hero">'
    + '<div class="rp-score-float ' + scoreClass(v.score) + '">' + esc(scoreLetter(v.score)) + '</div>'
    + '<img src="' + thumbUrl(v.vid) + '" class="rp-thumb" alt="" loading="lazy">'
    + '<div class="rp-titles">'
    + '<div class="rp-en">' + esc(v.titleEn || v.vid) + '</div>'
    + (v.titleZh ? '<div class="rp-zh">' + esc(v.titleZh) + '</div>' : '')
    + '<div class="rp-meta">'
    + '<span>📺 ' + esc(v.channel || '') + '</span>'
    + '<span>⏱ ' + fmtDur(v.duration) + '</span>'
    + '<span class="meta-views ' + tierClass('views-tier', getViewsTier(v.views)) + '">▶ ' + fmtN(v.views) + hotBadge(getViewsTier(v.views)) + '</span>'
    + '<span>👍 ' + fmtN(v.likes) + ' (' + likeRate(v.likes, v.views) + ')</span>'
    + '<span>💬 ' + fmtN(v.comments) + '</span>'
    + '<span class="meta-daily ' + tierClass('daily-tier', getDailyTier(v.dailyViews)) + '">📈 日均 ' + fmtN(v.dailyViews) + hotBadge(getDailyTier(v.dailyViews)) + '</span>'
    + '<span>🎯 ' + esc(v.score) + '</span>'
    + splitAudience(v.audience).map(function(a) { return '<span class="meta-aud">👥 ' + esc(a) + '</span>'; }).join('')
    + '</div>'
    + '</div></div>';

  html += renderPipelineMetricsPanel(v);
  html += '<div class="sections" id="secWrap">';
  for (var i = 0; i < secs.length; i++) {
    var sec = secs[i];
    var info = classifySec(sec.title);
    var raw = sec.lines.join('\n').trim();
    var bodyHtml;

    if (info.type === 'route') {
      var routeParts = extractRouteParts(raw);
      var steps = routeParts.flowSteps;
      if (steps.length > 1) {
        bodyHtml = '<div class="route-flow">';
        for (var j = 0; j < steps.length; j++) {
          bodyHtml += '<div class="route-node">';
          if (j > 0) bodyHtml += arrow;
          bodyHtml += '<div class="route-step"><span class="route-num">' + (j + 1) + '</span>' + esc(steps[j]) + '</div></div>';
        }
        bodyHtml += '</div>';
        if (routeParts.rest) {
          bodyHtml += '<div class="route-support">' + renderTS(marked.parse(routeParts.rest)) + '</div>';
        }
      } else {
        bodyHtml = renderTS(marked.parse(raw));
      }
    } else if (info.type === 'combo' || info.type === 'fix') {
      bodyHtml = renderComboAsTable(raw, info.type);
    } else {
      bodyHtml = renderTS(marked.parse(raw));
    }

    if (info.type === 'title') {
      var circled = ['①','②','③','④','⑤','⑥','⑦','⑧','⑨','⑩'];
      bodyHtml = bodyHtml.replace(/(\d+)\.\s+/g, function(m, num) {
        var n = parseInt(num);
        if (n >= 1 && n <= 10) return '<span class="title-num">' + circled[n - 1] + '</span> ';
        return m;
      });
    }

    if (info.type === 'cover') {
      bodyHtml = renderCoverCard(bodyHtml, v.vid);
    }

    var secId = 'sec_' + i;
    var isLong = raw.length > 520;
    var collapsedClass = isLong ? ' is-collapsed' : '';

    var modelName = getModelForSection(info.type, pipelineModels, v.coverModel);
    var modelBadge = modelName ? '<span class="sec-model">' + esc(modelName) + '</span>' : '';

    html += '<div class="sec t-' + info.type + '" id="' + secId + '">'
      + '<div class="sec-head" onclick="toggleSec(\'' + secId + '\')">'
      + '<span class="sec-icon">' + info.icon + '</span>'
      + '<span class="sec-title">' + esc(sec.title) + '</span>'
      + modelBadge
      + (isLong ? '<span class="sec-mini" data-state="collapsed">展开</span>' : '<span class="sec-mini">—</span>')
      + '</div>'
      + '<div class="sec-body' + collapsedClass + '">' + bodyHtml + '</div>'
      + '</div>';
  }
  html += '</div></div>';
  el.innerHTML = html;
  bindReportNavSpy();
}

function getVideoByVid(vid) {
  for (var i = 0; i < LIST.length; i++) {
    if (LIST[i].vid === vid) return LIST[i];
  }
  for (var j = 0; j < ALL.length; j++) {
    if (ALL[j].vid === vid) return ALL[j];
  }
  return null;
}

function confirmDeleteReport(v) {
  var name = (v && (v.titleZh || v.titleEn || v.vid)) || '该报告';
  return confirm('确认删除该报告并移入回收站？\n\n' + name);
}

function deleteReportByVid(vid) {
  var v = getVideoByVid(vid);
  if (!v) return;
  if (!confirmDeleteReport(v)) return;

  markRemoved(v);
  if (CUR && CUR.vid === vid) window.showList();
  if ($('trashDrawer') && !$('trashDrawer').hidden) renderTrash();
  UI.visible = Math.max(UI.pageSize, UI.visible - 1);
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
    listEl.innerHTML = '<div class="trash-empty">回收站为空</div>';
    return;
  }

  var html = '';
  for (var i = 0; i < items.length; i++) {
    var it = items[i];
    html += '<div class="trash-item">'
      + '<div class="trash-title">' + esc(it.titleZh || it.titleEn || it.vid) + '</div>'
      + '<div class="trash-meta">' + esc(it.channel || '—') + ' · 删除于 ' + esc(fmtDt(it.deletedAt)) + '</div>'
      + '<div class="trash-actions">'
      + '<button class="action-btn sm" type="button" data-restore="' + esc(it.vid) + '">恢复</button>'
      + '<button class="action-btn sm danger" type="button" data-purge="' + esc(it.vid) + '">永久删除</button>'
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

window.toggleSec = function(secId) {
  var box = document.getElementById(secId);
  if (!box) return;
  var body = box.querySelector('.sec-body');
  var badge = box.querySelector('.sec-mini');
  if (!body || !badge) return;
  if (!body.classList.contains('is-collapsed')) return; // 不折叠的不处理
  body.classList.toggle('is-open');
  var open = body.classList.contains('is-open');
  badge.textContent = open ? '收起' : '展开';
};

window.expandAll = function() {
  var wrap = document.getElementById('secWrap');
  if (!wrap) return;
  var bodies = wrap.querySelectorAll('.sec-body.is-collapsed');
  for (var i = 0; i < bodies.length; i++) {
    bodies[i].classList.add('is-open');
  }
  var badges = wrap.querySelectorAll('.sec-mini');
  for (var j = 0; j < badges.length; j++) {
    if (badges[j].getAttribute('data-state') === 'collapsed') badges[j].textContent = '收起';
  }
  toast('已展开长段');
};

window.collapseAll = function() {
  var wrap = document.getElementById('secWrap');
  if (!wrap) return;
  var bodies = wrap.querySelectorAll('.sec-body.is-collapsed');
  for (var i = 0; i < bodies.length; i++) {
    bodies[i].classList.remove('is-open');
  }
  var badges = wrap.querySelectorAll('.sec-mini');
  for (var j = 0; j < badges.length; j++) {
    if (badges[j].getAttribute('data-state') === 'collapsed') badges[j].textContent = '展开';
  }
  toast('已折叠长段');
};

window.jumpToSec = function(secId) {
  var root = document.querySelector('.report-panel-inner');
  var target = document.getElementById(secId);
  if (!root || !target) return;
  var top = Math.max(0, target.offsetTop - 10);
  root.scrollTo({ top: top, behavior: 'smooth' });
  setActiveToc(secId);
};

window.scrollToTop = function() {
  var root = document.querySelector('.report-panel-inner');
  if (root) root.scrollTo({ top: 0, behavior: 'smooth' });
};

window.toggleTocGroup = function(el) {
  el.classList.toggle('is-collapsed');
};

window.toggleRailCollapse = function() {
  var nodes = document.getElementById('railNodes');
  if (!nodes) return;
  nodes.style.display = nodes.style.display === 'none' ? 'flex' : 'none';
};

function renderCoverCard(bodyHtml, vid) {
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
  var scoreMatch = sourceHtml.match(/<strong>\s*([SABCD][+\-]?)\s*<\/strong>/i);
  if (scoreMatch) score = String(scoreMatch[1] || '').toUpperCase();
  if (!score) {
    var plainText = htmlText(sourceHtml);
    var scoreTextMatch = plainText.match(/(?:封面评分|评分|总评)\s*[：:]\s*([SABCD][+\-]?)(?:级)?/i);
    if (scoreTextMatch) score = String(scoreTextMatch[1] || '').toUpperCase();
  }

  var scoreRow = null, firstEyeRow = null, otherRows = [];
  for (var j = 0; j < rows.length; j++) {
    var compactLabel = rows[j].label.replace(/\s+/g, '');
    if (!scoreRow && /评分/.test(compactLabel)) {
      scoreRow = rows[j];
      continue;
    }
    if (!firstEyeRow && /(第一眼冲击力|冲击力|3秒法则)/.test(compactLabel)) {
      firstEyeRow = rows[j];
      continue;
    }
    otherRows.push(rows[j]);
  }

  if (!score && scoreRow) {
    var scoreInRow = htmlText(scoreRow.content).match(/\b([SABCD][+\-]?)\b/);
    if (scoreInRow) score = String(scoreInRow[1] || '').toUpperCase();
  }

  if (!firstEyeRow && otherRows.length) {
    firstEyeRow = otherRows.shift();
  }

  var scoreClass = score ? 'cover-grade-' + score.charAt(0) : 'cover-grade-none';
  var html = '<div class="cover-card">';

  html += '<div class="cover-hero">';
  html += '<img src="' + thumbUrl(vid) + '" class="cover-thumb" alt="" loading="lazy">';
  html += '<div class="cover-hero-right">';

  html += '<div class="cover-grade ' + scoreClass + '">' + esc(score || '—') + '</div>';

  if (scoreRow) {
    html += '<div class="cover-score-summary">' + scoreRow.content + '</div>';
  } else if (score) {
    html += '<div class="cover-score-summary">封面评分：<strong>' + esc(score) + '</strong></div>';
  }

  if (firstEyeRow) {
    html += '<div class="cover-first-eye"><span class="cover-first-eye-label">' + esc(firstEyeRow.label) + '</span>' + firstEyeRow.content + '</div>';
  }

  html += '</div></div>';

  if (otherRows.length) {
    html += '<div class="cover-grid">';
    for (var k = 0; k < otherRows.length; k++) {
      html += '<div class="cover-cell">'
        + '<div class="cover-cell-label">' + esc(otherRows[k].label) + '</div>'
        + '<div class="cover-cell-value">' + otherRows[k].content + '</div>'
        + '</div>';
    }
    html += '</div>';
  }

  if (!rows.length) {
    html += '<div class="cover-fallback">' + (sourceHtml || '<p>封面分析暂无结构化内容。</p>') + '</div>';
  }

  html += '</div>';
  return html;
}

function renderComboAsTable(raw, tableType) {
  var text = String(raw || '').trim();
  var typeClass = tableType === 'fix' ? 'fix-table' : (tableType === 'combo' ? 'combo-plan-table' : '');
  if (!text) return '';

  function isPipeRow(line) {
    return /^\s*\|.+\|\s*$/.test(String(line || ''));
  }

  function parsePipeRow(line) {
    return String(line || '')
      .trim()
      .replace(/^\|/, '')
      .replace(/\|\s*$/, '')
      .split('|')
      .map(function(c) { return c.trim(); });
  }

  function isSepCell(cell) {
    return /^:?-{3,}:?$/.test(String(cell || '').replace(/\s+/g, ''));
  }

  function normalizePipeTable(pipeRows) {
    if (!pipeRows || pipeRows.length < 2) return '';
    var matrix = pipeRows.map(parsePipeRow);
    var hasSep = matrix[1] && matrix[1].length && matrix[1].every(isSepCell);
    var dataRows = hasSep ? matrix.slice(2) : matrix.slice(1);

    var colCount = matrix[0].length;
    for (var i = 0; i < dataRows.length; i++) {
      if (dataRows[i].length > colCount) colCount = dataRows[i].length;
    }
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
      var cls = typeClass ? ('combo-table ' + typeClass) : 'combo-table';
      return tableHtml.replace(/<table>/g, '<table class="' + cls + '">');
    }
  }

  // fallback：解析 list / key-value 格式
  var lines2 = text.split('\n').filter(function(l) { return l.trim(); });
  var kvRows = [];
  for (var k = 0; k < lines2.length; k++) {
    var line = lines2[k].trim();
    var m = line.match(/^[-*]\s*\*\*(.+?)\*\*[：:]\s*(.+)/);
    if (m) { kvRows.push({ label: m[1].trim(), value: m[2].trim() }); continue; }

    m = line.match(/^[-*]\s*(.+?)[：:]\s*(.+)/);
    if (m) { kvRows.push({ label: m[1].replace(/\*\*/g, '').trim(), value: m[2].trim() }); continue; }

    m = line.match(/^(\d+)[.、]\s*\*\*(.+?)\*\*[：:]\s*(.+)/);
    if (m) { kvRows.push({ label: m[2].trim(), value: m[3].trim() }); continue; }

    m = line.match(/^(\d+)[.、]\s*(.+?)[：:]\s*(.+)/);
    if (m) { kvRows.push({ label: m[2].replace(/\*\*/g, '').trim(), value: m[3].trim() }); continue; }
  }

  if (kvRows.length < 2) {
    var fallbackHtml = renderTS(marked.parse(text));
    var fallbackCls = typeClass ? ('combo-table ' + typeClass) : 'combo-table';
    return fallbackHtml.replace(/<table>/g, '<table class="' + fallbackCls + '">');
  }

  var tableCls = typeClass ? ('combo-table ' + typeClass) : 'combo-table';
  var html = '<table class="' + tableCls + '">';
  for (var x = 0; x < kvRows.length; x++) {
    html += '<tr><td class="combo-label">' + renderTS(marked.parseInline(kvRows[x].label)) + '</td>'
      + '<td class="combo-value">' + renderTS(marked.parseInline(kvRows[x].value)) + '</td></tr>';
  }
  html += '</table>';
  return html;
}

function setActiveToc(secId) {
  // Update rail nodes
  document.querySelectorAll('.rail-node[data-sec]').forEach(function(node) {
    var active = node.getAttribute('data-sec') === secId;
    node.classList.toggle('is-active', active);
    if (active) {
      node.classList.add('is-read');
      var vid = document.querySelector('.report-panel')?.dataset?.vid;
      if (vid) {
        var readSections = JSON.parse(localStorage.getItem('readSections_' + vid) || '[]');
        if (!readSections.includes(secId)) {
          readSections.push(secId);
          localStorage.setItem('readSections_' + vid, JSON.stringify(readSections));
        }
      }
    }
  });
  // Restore read state
  var vid = document.querySelector('.report-panel')?.dataset?.vid;
  if (vid) {
    var readSections = JSON.parse(localStorage.getItem('readSections_' + vid) || '[]');
    document.querySelectorAll('.rail-node[data-sec]').forEach(function(node) {
      node.classList.toggle('is-read', readSections.includes(node.getAttribute('data-sec')));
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
    // fallback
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

// ── YT 播放器 ──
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
  // Already playing or paused or buffering — just seek directly
  if (state === YT.PlayerState.PLAYING || state === YT.PlayerState.PAUSED || state === YT.PlayerState.BUFFERING) {
    player.seekTo(sec, true);
    if (state === YT.PlayerState.PAUSED) player.playVideo();
    return;
  }
  // UNSTARTED or CUED — need to start first, then seek after it begins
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

// ── 字幕实时同步 ──
function startSubSync() {
  stopSubSync();
  subTimer = setInterval(function() {
    if (!player || !player.getCurrentTime || !CUR) return;
    var t = player.getCurrentTime();
    updateSubHighlight(t);
    updatePlayhead(t);
  }, 300);
}
function stopSubSync() {
  if (subTimer) { clearInterval(subTimer); subTimer = null; }
}

function updateSubHighlight(t) {
  var panel = $('subPanel');
  if (!panel || !CUR) return;

  // 用“当前已渲染在面板里的字幕行”来同步，避免中/英行数不同导致索引错位
  var lines = panel.querySelectorAll('.sub-line');
  if (!lines || !lines.length) return;

  var activeIdx = -1;
  for (var i = lines.length - 1; i >= 0; i--) {
    var sec = parseFloat(lines[i].getAttribute('data-sec') || '0');
    if (sec <= t) { activeIdx = i; break; }
  }

  for (var j = 0; j < lines.length; j++) {
    lines[j].classList.toggle('sub-active', j === activeIdx);
  }

  if (subAutoScroll && activeIdx >= 0 && lines[activeIdx]) {
    var line = lines[activeIdx];
    var lineTop = line.offsetTop;
    var lineBottom = lineTop + line.offsetHeight;
    var viewTop = panel.scrollTop;
    var viewBottom = viewTop + panel.clientHeight;

  // 安全区：避免高亮行贴边被遮挡
  var safeTop = 36;
  var safeBottom = 36;
  var maxScroll = Math.max(0, panel.scrollHeight - panel.clientHeight);

  if (lineTop < viewTop + safeTop) {
    var targetTop = Math.max(0, lineTop - safeTop);
    panel.scrollTo({ top: Math.min(maxScroll, targetTop), behavior: 'smooth' });
  } else if (lineBottom > viewBottom - safeBottom) {
    var targetBottom = lineBottom - (panel.clientHeight - safeBottom);
    panel.scrollTo({ top: Math.min(maxScroll, Math.max(0, targetBottom)), behavior: 'smooth' });
  }
  }
}

function updatePlayhead(t) {
  var ph = $('hmPlayhead');
  if (!ph || !CUR || !CUR.duration) return;
  var pct = Math.min(100, (t / CUR.duration) * 100);
  ph.style.left = pct + '%';
  ph.style.display = 'block';
}

// ── 精彩段落标记到热力图 ──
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
      var startSec = (m[3] ? parseInt(m[1])*3600 + parseInt(m[2])*60 + parseInt(m[3]) : parseInt(m[1])*60 + parseInt(m[2]));
      var endSec = (m[6] ? parseInt(m[4])*3600 + parseInt(m[5])*60 + parseInt(m[6]) : parseInt(m[4])*60 + parseInt(m[5]));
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
    marker.className = 'hm-highlight-mark';
    marker.style.left = leftPct + '%';
    marker.style.width = Math.max(widthPct, 0.5) + '%';
    var startM = Math.floor(r.start / 60), startS = r.start % 60;
    var endM = Math.floor(r.end / 60), endS = r.end % 60;
    marker.title = String(startM).padStart(2,'0') + ':' + String(startS).padStart(2,'0') + ' - ' + String(endM).padStart(2,'0') + ':' + String(endS).padStart(2,'0');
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

// ── 热力图 Canvas ──
function initHeatmap(v) {
  var canvas = document.getElementById('hmCanvas');
  if (!canvas) return;
  hmCanvas = canvas;
  hmCtx = canvas.getContext('2d');

  var dpr = window.devicePixelRatio || 1;
  var rect = canvas.parentElement.getBoundingClientRect();
  canvas.width = rect.width * dpr;
  canvas.height = 32 * dpr;
  hmCtx.setTransform(dpr, 0, 0, dpr, 0, 0);

  drawHeatmap(v);
  renderTimeTicks(v);

  var cross = document.getElementById('hmCross');
  var crossLabel = document.getElementById('hmCrossLabel');

  canvas.onclick = function(e) {
    var r = canvas.getBoundingClientRect();
    var pct = (e.clientX - r.left) / r.width;
    var sec = pct * (v.duration || 1);
    safeSeek(sec);
  };

  canvas.onmousemove = function(e) {
    var r = canvas.getBoundingClientRect();
    var pct = (e.clientX - r.left) / r.width;
    var sec = Math.floor(pct * (v.duration || 1));
    var mm = Math.floor(sec / 60), ss = sec % 60;
    var idx = Math.floor(pct * v.heatmap.length);
    idx = Math.max(0, Math.min(idx, v.heatmap.length - 1));
    var val = v.heatmap[idx] ? v.heatmap[idx].value : 0;

    if (cross) {
      cross.style.left = Math.max(0, Math.min(pct * 100, 100)) + '%';
      cross.style.opacity = '1';
    }
    if (crossLabel) {
      crossLabel.textContent = String(mm).padStart(2, '0') + ':' + String(ss).padStart(2, '0');
      crossLabel.style.left = Math.max(0, Math.min(pct * 100, 100)) + '%';
      crossLabel.style.opacity = '1';
    }

    canvas.title = String(mm).padStart(2, '0') + ':' + String(ss).padStart(2, '0') + ' (' + (val * 100).toFixed(0) + '%)';
  };

  canvas.onmouseleave = function() {
    if (cross) cross.style.opacity = '0';
    if (crossLabel) crossLabel.style.opacity = '0';
  };
}

function drawHeatmap(v) {
  if (!hmCtx || !hmCanvas) return;
  var dpr = window.devicePixelRatio || 1;
  var w = hmCanvas.width / dpr;
  var h = 32;
  var hm = v.heatmap || [];
  if (!hm.length) return;
  var barW = w / hm.length;

  hmCtx.clearRect(0, 0, w, h);

  for (var i = 0; i < hm.length; i++) {
    var val = hm[i].value;
    var color;
    // 色盲友好：蓝 → 紫 → 黄（避开红/绿）
    if (val > 0.7) color = 'rgba(255,210,110,' + (0.55 + val * 0.35) + ')';
    else if (val > 0.4) color = 'rgba(160,190,230,' + (0.35 + val * 0.4) + ')';
    else if (val > 0.2) color = 'rgba(110,150,210,' + (0.28 + val * 0.35) + ')';
    else color = 'rgba(90,110,140,' + (0.18 + val * 0.2) + ')';
    hmCtx.fillStyle = color;
    hmCtx.fillRect(i * barW, h * (1 - val), Math.max(1, barW - 0.6), h * val);
  }

  if (v.cal && v.cal.hits) {
    var hitFill = 'rgba(56,189,248,0.22)';
    var hitTop = 'rgba(56,189,248,0.75)';
    var missFill = 'rgba(251,146,60,0.2)';
    var missTop = 'rgba(251,146,60,0.8)';
    for (var j = 0; j < v.cal.hits.length; j++) {
      var hit = v.cal.hits[j];
      var x1 = (hit.start / v.duration) * w;
      var x2 = (hit.end / v.duration) * w;
      if (hit.hit) {
        hmCtx.fillStyle = hitFill;
        hmCtx.fillRect(x1, 0, Math.max(x2 - x1, 3), h);
        hmCtx.fillStyle = hitTop;
        hmCtx.fillRect(x1, 0, Math.max(x2 - x1, 3), 4);
      } else {
        hmCtx.fillStyle = missFill;
        hmCtx.fillRect(x1, 0, Math.max(x2 - x1, 3), h);
        hmCtx.fillStyle = missTop;
        hmCtx.fillRect(x1, 0, Math.max(x2 - x1, 3), 4);
      }
    }
  }
}

// ── 导航 ──
window.showList = function(skipHistory) {
  if (player) { player.destroy(); player = null; }
  stopSubSync();
  CUR = null;
  $('pageList').style.display = 'block';
  $('pageDetail').style.display = 'none';
  window.scrollTo(0, 0);
  if (skipHistory) return;
  setTaskHistoryState(TASKS.detailTaskId || '', '', false);
};

function checkUrl() {
  var p = new URLSearchParams(location.search || '');
  var taskId = p.get('taskId') || '';
  var vid = p.get('vid') || '';

  TASKS.focusedTaskId = taskId || '';
  TASKS.detailTaskId = taskId || '';
  if (taskId) URL_STATE.initialTaskHandled = true;

  if (vid && !URL_STATE.initialVidHandled) {
    URL_STATE.initialVidHandled = true;
    openDetailByVid(vid, { skipHistory: true });
    if (taskId) openTaskDrawer(taskId, { keepVid: true, skipHistory: true });
    return;
  }

  if (taskId) openTaskDrawer(taskId, { keepVid: false, skipHistory: true });
}

window.addEventListener('popstate', function() {
  var p = new URLSearchParams(location.search || '');
  var vid = p.get('vid') || '';
  var taskId = p.get('taskId') || '';

  TASKS.focusedTaskId = taskId;
  TASKS.detailTaskId = taskId;

  if (vid) {
    openDetailByVid(vid, { skipHistory: true }).then(function() {
      if (taskId) openTaskDrawer(taskId, { keepVid: true, skipHistory: true });
      else closeTaskDrawer(true);
    });
    return;
  }

  window.showList(true);
  if (taskId) openTaskDrawer(taskId, { keepVid: false, skipHistory: true });
  else closeTaskDrawer(true);
});

// ── 事件绑定 ──
function bindControls() {
  var trashBtn = $('trashBtn');
  if (trashBtn) trashBtn.addEventListener('click', function(){ openTrash(); });

  var taskCloseBtn = $('taskCloseBtn');
  if (taskCloseBtn) taskCloseBtn.addEventListener('click', function(){ closeTaskDrawer(); });

  var taskMask = $('taskMask');
  if (taskMask) taskMask.addEventListener('click', function(){ closeTaskDrawer(); });

  var taskRefreshBtn = $('taskRefreshBtn');
  if (taskRefreshBtn) taskRefreshBtn.addEventListener('click', function(){ refreshTaskDrawer(); });

  var taskRetrySyncBtn = $('taskRetrySyncBtn');
  if (taskRetrySyncBtn) taskRetrySyncBtn.addEventListener('click', function(){ retryTaskSync(); });

  var trashMask = $('trashMask');
  if (trashMask) trashMask.addEventListener('click', function(){ closeTrash(); });

  var trashClose = $('trashCloseBtn');
  if (trashClose) trashClose.addEventListener('click', function(){ closeTrash(); });

  var emptyTrash = $('emptyTrashBtn');
  if (emptyTrash) emptyTrash.addEventListener('click', function(){
    if (!countObj(TRASH)) { toast('回收站已空'); return; }
    if (!confirm('确认清空回收站？')) return;
    clearTrashToPurged();
    renderTrash();
    renderList();
    toast('回收站已清空');
  });

  var restorePurged = $('restorePurgedBtn');
  if (restorePurged) restorePurged.addEventListener('click', function(){
    var n = countObj(PURGED);
    if (!n) { toast('没有可恢复项'); return; }
    restoreAllPurged();
    renderTrash();
    renderList();
    toast('已恢复永久删除项');
  });

  var retry = $('retryBtn');
  if (retry) retry.addEventListener('click', function(){ loadList(); });

  var more = $('loadMoreBtn');
  if (more) more.addEventListener('click', function(){ UI.visible += UI.pageSize; renderList(); });

  var back = $('backBtn');
  if (back) back.addEventListener('click', function(){ window.showList(); });

  var search = $('searchInput');
  if (search) {
    var t;
    search.addEventListener('input', function(){
      clearTimeout(t);
      t = setTimeout(function(){ UI.query = search.value || ''; UI.visible = UI.pageSize; renderList(); }, 120);
    });
  }

  var sort = $('sortSelect');
  if (sort) sort.addEventListener('change', function(){ UI.sort = sort.value; UI.visible = UI.pageSize; renderList(); });

  var aud = $('audienceSelect');
  if (aud) aud.addEventListener('change', function(){ UI.audience = aud.value; UI.visible = UI.pageSize; renderList(); });

  var iss = $('issueSelect');
  if (iss) iss.addEventListener('change', function(){ UI.issueRange = iss.value; UI.visible = UI.pageSize; renderList(); });

  document.addEventListener('keydown', function(e){
    if (e.key === 'Escape') {
      var taskDrawer = $('taskDrawer');
      if (taskDrawer && !taskDrawer.hidden) { closeTaskDrawer(); return; }
      if ($('trashDrawer') && !$('trashDrawer').hidden) { closeTrash(); return; }
      if ($('pageDetail').style.display === 'block') window.showList();
      return;
    }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
      var inp = $('searchInput');
      if (inp) { e.preventDefault(); inp.focus(); }
    }
  });
}

loadTrashState();
bindControls();
updateTrashBtnCount();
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
