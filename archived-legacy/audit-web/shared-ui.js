(function (global) {
  'use strict';

  var hotkeysBound = false;
  var AUTH_KEY = 'audit_auth_v1';
  var META_KEY = 'audit_report_meta_v1';
  var API_TOKEN_KEY = 'audit_api_token_v1';

  function $(id) {
    return document.getElementById(id);
  }

  function escapeHtml(value) {
    return String(value == null ? '' : value)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function cloneJson(value) {
    return JSON.parse(JSON.stringify(value == null ? {} : value));
  }

  function readStoredJson(key, fallbackValue) {
    try {
      var raw = localStorage.getItem(key);
      if (!raw) return fallbackValue;
      return JSON.parse(raw);
    } catch (_) {
      return fallbackValue;
    }
  }

  function writeStoredJson(key, value) {
    if (value == null) {
      localStorage.removeItem(key);
      return;
    }
    localStorage.setItem(key, JSON.stringify(value));
  }

  function getCurrentUser() {
    return readStoredJson(AUTH_KEY, null);
  }

  function saveCurrentUser(user) {
    if (user && typeof user === 'object') {
      writeStoredJson(AUTH_KEY, user);
      return cloneJson(user);
    }
    writeStoredJson(AUTH_KEY, null);
    return null;
  }

  function getAllReportMeta() {
    return readStoredJson(META_KEY, {}) || {};
  }

  function getReportMeta(vid) {
    if (!vid) return null;
    var all = getAllReportMeta();
    return all[String(vid)] || null;
  }

  function saveReportMeta(vid, meta) {
    if (!vid || !meta || typeof meta !== 'object') return null;
    var all = getAllReportMeta();
    all[String(vid)] = cloneJson(meta);
    writeStoredJson(META_KEY, all);
    return all[String(vid)];
  }

  function mergeReportMeta(vid, patch) {
    if (!vid || !patch || typeof patch !== 'object') return null;
    var current = getReportMeta(vid) || {};
    var next = Object.assign({}, current, cloneJson(patch));
    return saveReportMeta(vid, next);
  }

  function getApiToken() {
    try {
      return String(localStorage.getItem(API_TOKEN_KEY) || '').trim();
    } catch (_) {
      return '';
    }
  }

  function setApiToken(token) {
    var next = String(token || '').trim();
    try {
      if (next) localStorage.setItem(API_TOKEN_KEY, next);
      else localStorage.removeItem(API_TOKEN_KEY);
    } catch (_) {
      return '';
    }
    return next;
  }

  function withApiAuth(init) {
    var next = Object.assign({}, init || {});
    var headers = Object.assign({}, next.headers || {});
    var token = getApiToken();
    if (token) headers.Authorization = 'Bearer ' + token;
    next.headers = headers;
    return next;
  }

  function appendTokenQuery(url) {
    var token = getApiToken();
    if (!token) return url;
    var text = String(url || '');
    var joiner = text.indexOf('?') >= 0 ? '&' : '?';
    return text + joiner + 'token=' + encodeURIComponent(token);
  }

  async function fetchJsonWithAuth(url, init) {
    var response = await fetch(url, withApiAuth(init));
    var text = await response.text();
    var data = {};
    try {
      data = text ? JSON.parse(text) : {};
    } catch (_) {
      data = {};
    }
    if (!response.ok) {
      throw new Error((data && data.error) || ('HTTP ' + response.status));
    }
    return data;
  }

  async function fetchTextWithAuth(url, init) {
    var response = await fetch(url, withApiAuth(init));
    var text = await response.text();
    if (!response.ok) {
      throw new Error(text || ('HTTP ' + response.status));
    }
    return text;
  }

  function normalizeScoreText(value) {
    return String(value == null ? '' : value).trim().toUpperCase() || '—';
  }

  function scoreGrade(value) {
    var match = normalizeScoreText(value).match(/SSS|S|[A-F][+-]?/);
    return match ? match[0] : '—';
  }

  function scoreLetter(value) {
    var grade = scoreGrade(value);
    return grade === '—' ? '—' : grade.charAt(0);
  }

  function scoreSemanticLabel(value) {
    var map = {
      S: '卓越',
      A: '优秀',
      B: '良好',
      C: '一般',
      D: '待改进',
      E: '较差',
      F: '较差',
    };
    return map[scoreLetter(value)] || '';
  }

  function scoreClass(value) {
    var letter = scoreLetter(value);
    if (letter === 'S') return 'score-S';
    return letter === '—' ? 'score-B' : 'score-' + letter;
  }

  function formatNumber(value) {
    if (value == null || value === '' || value === 0) return '—';
    var n = Number(value);
    if (!Number.isFinite(n)) return '—';
    if (n >= 1e9) return (n / 1e9).toFixed(1) + 'B';
    if (n >= 1e6) return (n / 1e6).toFixed(1) + 'M';
    if (n >= 1e3) return (n / 1e3).toFixed(1) + 'K';
    return n.toLocaleString();
  }

  function formatDuration(value) {
    if (!value) return '—';
    var s = Number(value);
    if (!Number.isFinite(s)) return '—';
    var h = Math.floor(s / 3600);
    var m = Math.floor((s % 3600) / 60);
    var ss = Math.floor(s % 60);
    if (h) return h + ':' + String(m).padStart(2, '0') + ':' + String(ss).padStart(2, '0');
    return m + ':' + String(ss).padStart(2, '0');
  }

  function isTextVid(vid) {
    return String(vid || '').indexOf('txt_') === 0;
  }

  function thumbUrl(vid) {
    if (isTextVid(vid)) return 'assets/icons/icon-data.svg';
    return 'https://i.ytimg.com/vi/' + String(vid || '') + '/hqdefault.jpg';
  }

  function splitAudience(raw) {
    return String(raw || '')
      .split(/[\/,,，;；、\s]+/)
      .map(function (item) {
        return item.trim();
      })
      .filter(Boolean);
  }

  function toast(message, type) {
    var el = $('toast');
    if (!el) return;
    el.textContent = message;
    el.className = 'toast show' + (type ? ' ' + type : '');
    clearTimeout(el._tid);
    el._tid = setTimeout(function () {
      el.className = 'toast';
    }, 2400);
  }

  function applyThemeFromStorage() {
    var theme = localStorage.getItem('theme');
    if (!theme) {
      try {
        theme = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
      } catch (_) {
        theme = 'light';
      }
    }
    document.documentElement.setAttribute('data-theme', theme);
    return theme;
  }

  function applyPresentFromStorage() {
    var present = localStorage.getItem('present') === '1';
    document.documentElement.setAttribute('data-mode', present ? 'present' : '');
    var btn = $('presentBtn');
    if (btn) btn.setAttribute('aria-pressed', present ? 'true' : 'false');
    return present;
  }

  function toggleTheme() {
    var current = document.documentElement.getAttribute('data-theme') || 'light';
    var next = current === 'dark' ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', next);
    localStorage.setItem('theme', next);
    toast(next === 'dark' ? '已切换到暗色主题' : '已切换到浅色主题');
    return next;
  }

  function togglePresent() {
    var current = localStorage.getItem('present') === '1';
    var next = !current;
    localStorage.setItem('present', next ? '1' : '0');
    document.documentElement.setAttribute('data-mode', next ? 'present' : '');
    var btn = $('presentBtn');
    if (btn) btn.setAttribute('aria-pressed', next ? 'true' : 'false');
    toast(next ? '已开启演示模式' : '已关闭演示模式');
    return next;
  }

  function setHidden(target, hidden) {
    var el = typeof target === 'string' ? $(target) : target;
    if (!el) return;
    el.hidden = !!hidden;
    el.classList.toggle('hidden', !!hidden);
    if (hidden) el.setAttribute('aria-hidden', 'true');
    else el.removeAttribute('aria-hidden');
  }

  function bindHotkeys(options) {
    if (hotkeysBound) return;
    hotkeysBound = true;
    var opts = options || {};
    window.addEventListener('keydown', function (event) {
      if (event.defaultPrevented) return;
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      var tag = event.target && event.target.tagName ? String(event.target.tagName).toLowerCase() : '';
      var editable = tag === 'input' || tag === 'textarea' || tag === 'select' || (event.target && event.target.isContentEditable);
      if (editable) return;
      if (opts.present !== false && (event.key === 'p' || event.key === 'P')) togglePresent();
      if (opts.theme !== false && (event.key === 't' || event.key === 'T')) toggleTheme();
    });
  }

  function initPage(options) {
    applyThemeFromStorage();
    applyPresentFromStorage();
    if (!options || options.hotkeys !== false) bindHotkeys(options || {});
  }

  global.AuditUI = {
    $: $,
    AUTH_KEY: AUTH_KEY,
    META_KEY: META_KEY,
    API_TOKEN_KEY: API_TOKEN_KEY,
    cloneJson: cloneJson,
    escapeHtml: escapeHtml,
    readStoredJson: readStoredJson,
    writeStoredJson: writeStoredJson,
    getCurrentUser: getCurrentUser,
    saveCurrentUser: saveCurrentUser,
    getAllReportMeta: getAllReportMeta,
    getReportMeta: getReportMeta,
    saveReportMeta: saveReportMeta,
    mergeReportMeta: mergeReportMeta,
    getApiToken: getApiToken,
    setApiToken: setApiToken,
    withApiAuth: withApiAuth,
    appendTokenQuery: appendTokenQuery,
    fetchJsonWithAuth: fetchJsonWithAuth,
    fetchTextWithAuth: fetchTextWithAuth,
    normalizeScoreText: normalizeScoreText,
    scoreGrade: scoreGrade,
    scoreLetter: scoreLetter,
    scoreSemanticLabel: scoreSemanticLabel,
    scoreClass: scoreClass,
    formatNumber: formatNumber,
    formatDuration: formatDuration,
    isTextVid: isTextVid,
    thumbUrl: thumbUrl,
    splitAudience: splitAudience,
    toast: toast,
    applyThemeFromStorage: applyThemeFromStorage,
    applyPresentFromStorage: applyPresentFromStorage,
    toggleTheme: toggleTheme,
    togglePresent: togglePresent,
    setHidden: setHidden,
    initPage: initPage,
    bindHotkeys: bindHotkeys,
  };

  global.toggleTheme = toggleTheme;
  global.togglePresent = togglePresent;
})(window);
