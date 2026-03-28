(function (global) {
  'use strict';

  var SharedUI = window.AuditUI || null;

  function cloneJson(value) {
    return JSON.parse(JSON.stringify(value || {}));
  }

  var BLOCKED_MODELS = {
  };

  function isBlockedModel(modelName) {
    return !!BLOCKED_MODELS[String(modelName || '').trim()];
  }

  function filterBlockedModels(models) {
    return (Array.isArray(models) ? models : []).map(function (item) {
      return String(item || '').trim();
    }).filter(function (model) {
      return model && !isBlockedModel(model);
    });
  }

  function normalizeStageConfig(raw) {
    var cfg = raw && typeof raw === 'object' ? cloneJson(raw) : {};
    if (!Array.isArray(cfg.fallbacks)) cfg.fallbacks = [];
    cfg.model = String(cfg.model || '').trim();
    cfg.endpoint = String(cfg.endpoint || '').trim();
    cfg.fallbacks = cfg.fallbacks.filter(function (item) {
      return item && typeof item === 'object';
    }).map(function (item) {
      return {
        model: String(item.model || '').trim(),
        endpoint: String(item.endpoint || '').trim(),
      };
    }).filter(function (item) {
      return item.model && item.endpoint;
    });
    return cfg;
  }

  function normalizeSettings(raw) {
    var settings = raw && typeof raw === 'object' ? cloneJson(raw) : {};
    if (!Array.isArray(settings.endpoints)) settings.endpoints = [];
    if (!settings.current || typeof settings.current !== 'object') settings.current = {};
    if (!Array.isArray(settings.presets)) settings.presets = [];

    Object.keys(settings.current).forEach(function (stageKey) {
      settings.current[stageKey] = normalizeStageConfig(settings.current[stageKey]);
    });

    settings.presets = settings.presets.map(function (preset) {
      var item = preset && typeof preset === 'object' ? cloneJson(preset) : {};
      if (!item.stages || typeof item.stages !== 'object') item.stages = {};
      Object.keys(item.stages).forEach(function (stageKey) {
        item.stages[stageKey] = normalizeStageConfig(item.stages[stageKey]);
      });
      return item;
    });
    return settings;
  }

  async function loadSettings(url) {
    var settings = {};
    var target = url || 'model-settings.json';
    try {
      var resp = await fetch(target + '?t=' + Date.now(), SharedUI && SharedUI.withApiAuth ? SharedUI.withApiAuth({ cache: 'no-store' }) : { cache: 'no-store' });
      if (resp.ok) settings = await resp.json();
    } catch (error) {
      console.warn('load settings failed', error);
    }
    return normalizeSettings(settings);
  }

  function compareNatural(a, b) {
    return String(a || '').localeCompare(String(b || ''), 'zh-CN', {
      numeric: true,
      sensitivity: 'base',
    });
  }

  function sortModels(models) {
    return filterBlockedModels(Array.isArray(models) ? models.slice() : []).sort(compareNatural);
  }

  function sortRegistry(registry) {
    var entries = Object.entries(registry || {}).sort(function (a, b) {
      return compareNatural(a[0], b[0]);
    });
    var sorted = {};
    for (var i = 0; i < entries.length; i++) {
      sorted[entries[i][0]] = sortModels(entries[i][1]);
    }
    return sorted;
  }

  function ensureModelOption(registry, endpointName, modelName) {
    var ep = String(endpointName || '').trim();
    var model = String(modelName || '').trim();
    if (!ep || !model || isBlockedModel(model)) return;
    if (!registry[ep]) registry[ep] = [];
    if (registry[ep].indexOf(model) === -1) registry[ep].push(model);
    registry[ep] = sortModels(registry[ep]);
  }

  function createRegistry(settings) {
    var registry = {};
    var data = normalizeSettings(settings);
    for (var i = 0; i < data.endpoints.length; i++) {
      var endpoint = data.endpoints[i] || {};
      var name = String(endpoint.name || '').trim();
      if (!name) continue;
      registry[name] = [];
    }

    function includeStageConfig(cfg) {
      var stageCfg = normalizeStageConfig(cfg);
      ensureModelOption(registry, stageCfg.endpoint, stageCfg.model);
      (stageCfg.fallbacks || []).forEach(function (item) {
        ensureModelOption(registry, item.endpoint, item.model);
      });
    }

    var current = data.current || {};
    Object.keys(current).forEach(function (stageKey) {
      includeStageConfig(current[stageKey]);
    });

    (data.presets || []).forEach(function (preset) {
      var stages = preset && preset.stages && typeof preset.stages === 'object' ? preset.stages : {};
      Object.keys(stages).forEach(function (stageKey) {
        includeStageConfig(stages[stageKey]);
      });
    });

    return sortRegistry(registry);
  }

  async function testEndpoint(endpoint) {
    var ep = endpoint || {};
    var baseUrl = String(ep.base_url || '').trim();
    var apiKey = String(ep.api_key || '');
    var resp = await fetch(
      '/api/test-endpoint?url=' + encodeURIComponent(baseUrl) + '&key=' + encodeURIComponent(apiKey),
      SharedUI && SharedUI.withApiAuth ? SharedUI.withApiAuth({ cache: 'no-store' }) : { cache: 'no-store' }
    );
    var text = await resp.text();
    var data = {};
    try {
      data = text ? JSON.parse(text) : {};
    } catch (_) {
      data = {};
    }
    if (!resp.ok) {
      throw new Error((data && data.error) || ('HTTP ' + resp.status));
    }
    return data;
  }

  async function refreshRegistry(settings, currentRegistry) {
    var nextRegistry = createRegistry(settings);
    var prevRegistry = currentRegistry && typeof currentRegistry === 'object' ? currentRegistry : {};
    var changed = false;
    var endpoints = normalizeSettings(settings).endpoints || [];

    for (var i = 0; i < endpoints.length; i++) {
      var endpoint = endpoints[i] || {};
      var name = String(endpoint.name || '').trim();
      if (!name) continue;
      try {
        var data = await testEndpoint(endpoint);
        var models = Array.isArray(data && data.data)
          ? data.data.map(function (item) {
              return String(item && item.id || '').trim();
            }).filter(Boolean)
          : [];
        var filteredModels = sortModels(models);
        var mergedModels = sortModels(filteredModels.concat(nextRegistry[name] || []));
        nextRegistry[name] = mergedModels;
        if (JSON.stringify(prevRegistry[name] || []) !== JSON.stringify(mergedModels)) {
          changed = true;
        }
      } catch (_) {
        if (!(name in prevRegistry)) changed = true;
      }
    }

    Object.keys(prevRegistry).forEach(function (name) {
      if (!(name in nextRegistry)) changed = true;
    });

    return { registry: sortRegistry(nextRegistry), changed: changed };
  }

  function buildStageOptions(registry, currentConfig) {
    var reg = registry && typeof registry === 'object' ? registry : {};
    var cur = currentConfig || {};
    var curEndpoint = String(cur.endpoint || '').trim();
    var curModel = String(cur.model || '').trim();
    var curVal = curEndpoint + '::' + curModel;
    var matched = false;
    var html = '';

    if (!curEndpoint || !curModel) {
      html += '<option value="" selected>请选择模型</option>';
    }

    Object.entries(reg).forEach(function (entry) {
      var endpointName = entry[0];
      var models = Array.isArray(entry[1]) ? entry[1] : [];
      html += '<optgroup label="' + escapeHtml(endpointName) + '">';
      for (var i = 0; i < models.length; i++) {
        var model = String(models[i] || '').trim();
        if (!model) continue;
        var value = endpointName + '::' + model;
        var selected = value === curVal;
        if (selected) matched = true;
        html += '<option value="' + escapeHtml(value) + '"' + (selected ? ' selected' : '') + '>' + escapeHtml(model) + '</option>';
      }
      html += '</optgroup>';
    });

    if (curEndpoint && curModel && !matched) {
      html += '<optgroup label="当前已保存">';
      html += '<option value="' + escapeHtml(curVal) + '" selected>' + escapeHtml(curModel + (isBlockedModel(curModel) ? '（已禁用，请重选）' : '（当前值，待校验）')) + '</option>';
      html += '</optgroup>';
    }

    return html;
  }

  function parseStageValue(value) {
    var raw = String(value || '');
    var sep = raw.indexOf('::');
    if (sep < 0) {
      return { endpoint: '', model: raw };
    }
    return {
      endpoint: raw.substring(0, sep),
      model: raw.substring(sep + 2),
    };
  }

  function formatInvalidRefs(refs) {
    if (!Array.isArray(refs) || !refs.length) return '';
    return refs.slice(0, 3).map(function (item) {
      return [item.path || 'unknown', item.model || '(空模型)', item.reason || 'invalid'].join(' · ');
    }).join('；');
  }

  async function validateSettingsPayload(payload) {
    var resp = await fetch('/api/validate-settings', SharedUI && SharedUI.withApiAuth ? SharedUI.withApiAuth({
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }) : {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    var text = await resp.text();
    var data = {};
    try {
      data = text ? JSON.parse(text) : {};
    } catch (_) {
      data = {};
    }
    if (!resp.ok) {
      var detail = formatInvalidRefs(data.invalid_refs);
      var message = data.error || ('HTTP ' + resp.status);
      throw new Error(detail ? (message + '：' + detail) : message);
    }
    return data;
  }

  async function saveSettingsPayload(payload, url) {
    var target = url || 'model-settings.json';
    var resp = await fetch(target, SharedUI && SharedUI.withApiAuth ? SharedUI.withApiAuth({
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }) : {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    var text = await resp.text();
    var data = {};
    try {
      data = text ? JSON.parse(text) : {};
    } catch (_) {
      data = {};
    }
    if (!resp.ok) {
      var detail = formatInvalidRefs(data.invalid_refs);
      var message = data.error || ('HTTP ' + resp.status);
      throw new Error(detail ? (message + '：' + detail) : message);
    }
    return data;
  }

  function escapeHtml(value) {
    return String(value || '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  global.AuditModelRegistry = {
    cloneJson: cloneJson,
    normalizeStageConfig: normalizeStageConfig,
    normalizeSettings: normalizeSettings,
    loadSettings: loadSettings,
    compareNatural: compareNatural,
    sortModels: sortModels,
    sortRegistry: sortRegistry,
    ensureModelOption: ensureModelOption,
    createRegistry: createRegistry,
    testEndpoint: testEndpoint,
    refreshRegistry: refreshRegistry,
    buildStageOptions: buildStageOptions,
    parseStageValue: parseStageValue,
    formatInvalidRefs: formatInvalidRefs,
    validateSettingsPayload: validateSettingsPayload,
    saveSettingsPayload: saveSettingsPayload,
  };
})(window);
