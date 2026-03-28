const CONFIG = {
  SHEET_NAME: 'Videos',
  REGION_CODE: 'US',
  VIDEO_BATCH_SIZE: 50,
  DESCRIPTION_MAX_LENGTH: 500,
  WRITE_MODE: 'snapshot_overwrite',
  DEFAULT_SORT: 'viewCountDesc',
  SHORTS_MAX_SECONDS: 180,
  SOURCES: [
    {
      sourceTag: 'minecraft',
      mode: 'search',
      query: 'Minecraft',
      maxResults: 50,
    },
    {
      sourceTag: 'roblox',
      mode: 'search',
      query: 'Roblox',
      maxResults: 50,
    },
    {
      sourceTag: 'miniworld',
      mode: 'search',
      query: 'Mini World',
      maxResults: 50,
    },
    {
      sourceTag: 'trending',
      mode: 'trending',
      maxResults: 50,
    },
  ],
};

const HEADERS = [
  'videoId',
  'title',
  'channelTitle',
  'publishedAt',
  'description',
  'thumbnailUrl',
  'duration',
  'viewCount',
  'dailyViewIncrease',
  'likeCount',
  'commentCount',
  'url',
  'sources',
  'category',
  'regionRestricted',
  'membershipOnly',
  'restrictionNote',
  'fetchedAt',
];

/**
 * Web App 入口：返回单页。
 */
function doGet() {
  return HtmlService.createHtmlOutputFromFile('index').setTitle(
    'YouTube Hourly Videos'
  );
}

/**
 * 页面调用接口：读取 Sheets 并返回视频列表。
 */
function getVideos() {
  const sheet = getOrCreateVideosSheet_();
  const lastRow = sheet.getLastRow();
  if (lastRow < 2) {
    return {
      fetchedAt: null,
      count: 0,
      videos: [],
    };
  }

  const values = sheet.getRange(2, 1, lastRow - 1, HEADERS.length).getValues();

  const videos = values
    .map((row) => ({
      videoId: String(row[0] || ''),
      title: String(row[1] || ''),
      channelTitle: String(row[2] || ''),
      publishedAt: normalizeToIsoString_(row[3]),
      description: String(row[4] || ''),
      thumbnailUrl: String(row[5] || ''),
      duration: String(row[6] || ''),
      viewCount: toSafeNumber_(row[7]),
      dailyViewIncrease:
        row[8] === '' || row[8] === null ? null : toSafeNumber_(row[8]),
      likeCount: toSafeNumber_(row[9]),
      commentCount: toSafeNumber_(row[10]),
      url: String(row[11] || ''),
      sources: String(row[12] || '')
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean),
      category: String(row[13] || ''),
      regionRestricted: String(row[14] || ''),
      membershipOnly: String(row[15] || ''),
      restrictionNote: String(row[16] || ''),
      fetchedAt: normalizeToIsoString_(row[17]),
    }))
    .filter((item) => item.videoId);

  return {
    fetchedAt: videos.length ? videos[0].fetchedAt : null,
    count: videos.length,
    videos,
  };
}

/**
 * 手动执行入口：抓取并覆盖写入 Videos 表。
 */
function runHourlySync() {
  const startedAt = new Date();
  const startedAtMs = startedAt.getTime();

  validateConfig_();

  const apiKey = getYoutubeApiKey_();
  const fetchedAt = startedAt.toISOString();

  logInfo_('runHourlySync.started', {
    regionCode: CONFIG.REGION_CODE,
    sourceCount: CONFIG.SOURCES.length,
    writeMode: CONFIG.WRITE_MODE,
  });

  try {
    // 记录来源映射：一个视频可同时来自多个来源。
    const sourceMap = new Map();

    CONFIG.SOURCES.forEach((sourceConfig) => {
      const ids = fetchIdsBySource_(apiKey, sourceConfig);
      markSources_(sourceMap, ids, sourceConfig.sourceTag);
      logInfo_('source.fetched', {
        source: sourceConfig.sourceTag,
        mode: sourceConfig.mode,
        count: ids.length,
      });
    });

    const allVideoIds = Array.from(sourceMap.keys());
    const previousMetricsMap = buildPreviousMetricsMap_();

    if (!allVideoIds.length) {
      writeSnapshotToSheet_([], fetchedAt);
      const durationMs = Date.now() - startedAtMs;
      logInfo_('runHourlySync.completed', {
        count: 0,
        durationMs,
      });

      return {
        fetchedAt,
        count: 0,
        durationMs,
        message: 'No videos fetched.',
      };
    }

    const videos = fetchVideosByIds_(apiKey, allVideoIds);
    const filteredVideos = videos.filter((video) => !isShortVideo_(video));
    const removedShorts = videos.length - filteredVideos.length;

    const rows = filteredVideos
      .map((video) =>
        mapVideoToRow_(video, sourceMap, fetchedAt, previousMetricsMap)
      )
      .filter((row) => row[0]);

    sortRows_(rows);
    writeSnapshotToSheet_(rows, fetchedAt);

    // 追加播放量历史
    const videosForHistory = filteredVideos.map((video) => {
      const snippet = video.snippet || {};
      const statistics = video.statistics || {};
      return {
        videoId: video.id,
        publishedAt: snippet.publishedAt || '',
        viewCount: toSafeNumber_(statistics.viewCount),
        likeCount: toSafeNumber_(statistics.likeCount),
        commentCount: toSafeNumber_(statistics.commentCount),
      };
    });
    appendMetricsHistory_(videosForHistory, fetchedAt);

    const durationMs = Date.now() - startedAtMs;
    logInfo_('runHourlySync.completed', {
      count: rows.length,
      removedShorts,
      durationMs,
    });

    return {
      fetchedAt,
      count: rows.length,
      removedShorts,
      durationMs,
      message: 'Hourly sync finished.',
    };
  } catch (error) {
    const durationMs = Date.now() - startedAtMs;
    logError_('runHourlySync.failed', error, {
      durationMs,
    });
    throw error;
  }
}

/**
 * 一键初始化：创建每小时触发器 + 首次执行。
 */
function setupHourlyTriggerAndRunNow() {
  const removed = deleteTriggerByFunctionName_('runHourlySync');

  ScriptApp.newTrigger('runHourlySync').timeBased().everyHours(1).create();

  logInfo_('trigger.setup', {
    handler: 'runHourlySync',
    removed,
    intervalHours: 1,
  });

  return runHourlySync();
}

/**
 * 仅创建/重建每小时触发器（不立即执行）。
 */
function setupHourlyTriggerOnly() {
  const removed = deleteTriggerByFunctionName_('runHourlySync');

  ScriptApp.newTrigger('runHourlySync').timeBased().everyHours(1).create();

  logInfo_('trigger.setupOnly', {
    handler: 'runHourlySync',
    removed,
    intervalHours: 1,
  });

  return {
    message: 'Hourly trigger created.',
    removed,
  };
}

/**
 * 删除已有同名触发器，避免重复执行。
 */
function deleteTriggerByFunctionName_(handlerFunction) {
  let removed = 0;
  const triggers = ScriptApp.getProjectTriggers();
  triggers.forEach((trigger) => {
    if (trigger.getHandlerFunction() === handlerFunction) {
      ScriptApp.deleteTrigger(trigger);
      removed += 1;
    }
  });
  return removed;
}

/**
 * 根据来源配置抓取候选 videoId。
 */
function fetchIdsBySource_(apiKey, sourceConfig) {
  if (!sourceConfig || !sourceConfig.mode) {
    throw new Error('Invalid source config.');
  }

  if (sourceConfig.mode === 'search') {
    return searchVideoIdsByKeyword_(
      apiKey,
      sourceConfig.query,
      sourceConfig.maxResults
    );
  }

  if (sourceConfig.mode === 'trending') {
    return fetchTrendingVideoIds_(
      apiKey,
      CONFIG.REGION_CODE,
      sourceConfig.maxResults
    );
  }

  throw new Error('Unsupported source mode: ' + sourceConfig.mode);
}

/**
 * YouTube 搜索：按关键词取 videoId 列表。
 */
function searchVideoIdsByKeyword_(apiKey, keyword, maxResults) {
  const params = {
    part: 'snippet',
    q: keyword,
    type: 'video',
    maxResults,
    key: apiKey,
  };

  const data = youtubeGet_('search', params);
  const items = data.items || [];

  return items.map((item) => item.id && item.id.videoId).filter(Boolean);
}

/**
 * YouTube 热门：按地区取 mostPopular 的 videoId 列表。
 */
function fetchTrendingVideoIds_(apiKey, regionCode, maxResults) {
  const params = {
    part: 'snippet',
    chart: 'mostPopular',
    regionCode,
    maxResults,
    key: apiKey,
  };

  const data = youtubeGet_('videos', params);
  const items = data.items || [];

  return items.map((item) => item.id).filter(Boolean);
}

/**
 * 批量按 ID 拉取完整元信息（每批最多 50）。
 * 获取 snippet, contentDetails, statistics, contentRating 以支持地区限制和版权标记。
 */
function fetchVideosByIds_(apiKey, ids) {
  const chunks = chunkArray_(ids, CONFIG.VIDEO_BATCH_SIZE);
  const allItems = [];

  chunks.forEach((chunk) => {
    const params = {
      part: 'snippet,contentDetails,statistics,contentRating',
      id: chunk.join(','),
      maxResults: CONFIG.VIDEO_BATCH_SIZE,
      key: apiKey,
    };

    const data = youtubeGet_('videos', params);
    const items = data.items || [];
    allItems.push.apply(allItems, items);
  });

  return allItems;
}

/**
 * 通用 YouTube GET（含轻量重试）。
 */
function youtubeGet_(resource, params) {
  const baseUrl = 'https://www.googleapis.com/youtube/v3/' + resource;
  const query = toQueryString_(params);
  const url = baseUrl + '?' + query;

  const maxAttempts = 3;
  let lastError = null;

  for (let attempt = 1; attempt <= maxAttempts; attempt += 1) {
    try {
      const response = UrlFetchApp.fetch(url, {
        method: 'get',
        muteHttpExceptions: true,
      });

      const status = response.getResponseCode();
      const text = response.getContentText();

      if (status >= 200 && status < 300) {
        return JSON.parse(text);
      }

      if (status >= 500 && attempt < maxAttempts) {
        Utilities.sleep(500 * attempt);
        continue;
      }

      throw new Error(
        'YouTube API error: ' + status + ' ' + text + ' endpoint=' + resource
      );
    } catch (error) {
      lastError = error;
      if (attempt < maxAttempts) {
        Utilities.sleep(500 * attempt);
      }
    }
  }

  throw lastError || new Error('YouTube API request failed');
}

/**
 * 读取旧快照指标，用于估算日增播放量。
 */
function buildPreviousMetricsMap_() {
  const sheet = getOrCreateVideosSheet_();
  const lastRow = sheet.getLastRow();
  if (lastRow < 2) {
    return new Map();
  }

  const colCount = Math.max(sheet.getLastColumn(), 13);
  const values = sheet.getRange(2, 1, lastRow - 1, colCount).getValues();
  const metricsMap = new Map();

  values.forEach((row) => {
    const videoId = String(row[0] || '').trim();
    if (!videoId) {
      return;
    }

    const viewCount = toSafeNumber_(row[7]);
    // 新结构 fetchedAt 在第14列(索引13)，旧结构在第13列(索引12)。
    const fetchedAt = normalizeToIsoString_(row[13] || row[12]);

    metricsMap.set(videoId, {
      viewCount,
      fetchedAt,
    });
  });

  return metricsMap;
}

/**
 * 写入快照到 Videos 表：保留表头，覆盖历史数据行。
 */
function writeSnapshotToSheet_(rows, fetchedAt) {
  const sheet = getOrCreateVideosSheet_();

  ensureHeader_(sheet);

  const lastRow = sheet.getLastRow();
  if (lastRow > 1) {
    sheet.getRange(2, 1, lastRow - 1, HEADERS.length).clearContent();
  }

  if (rows.length) {
    sheet.getRange(2, 1, rows.length, HEADERS.length).setValues(rows);
  }

  // 便于人工查看：更新时间写到表头右侧备注单元格。
  sheet.getRange(1, HEADERS.length + 2).setValue('lastSync=' + fetchedAt);
}

// ============================================================
// MetricsHistory 相关函数
// ============================================================

const METRICS_HISTORY_HEADERS = [
  'videoId',
  'publishedAt',
  'viewCount',
  'likeCount',
  'commentCount',
  'fetchedAt',
];

const METRICS_HISTORY_SHEET_NAME = 'MetricsHistory';

/**
 * 获取或创建 MetricsHistory 工作表。
 */
function getOrCreateMetricsHistorySheet_() {
  const spreadsheet = SpreadsheetApp.getActiveSpreadsheet();
  if (!spreadsheet) {
    throw new Error('No active spreadsheet. Bind this script to a Google Sheet.');
  }

  let sheet = spreadsheet.getSheetByName(METRICS_HISTORY_SHEET_NAME);
  if (!sheet) {
    sheet = spreadsheet.insertSheet(METRICS_HISTORY_SHEET_NAME);
  }
  return sheet;
}

/**
 * 确保 MetricsHistory 表头存在。
 */
function ensureMetricsHistoryHeader_(sheet) {
  const headerRange = sheet.getRange(1, 1, 1, METRICS_HISTORY_HEADERS.length);
  const currentHeaders = headerRange.getValues()[0];

  const hasHeader = currentHeaders.some((cell) => String(cell || '').trim() !== '');
  if (!hasHeader) {
    headerRange.setValues([METRICS_HISTORY_HEADERS]);
    sheet.setFrozenRows(1);
  }
}

/**
 * 追加当前轮次的播放量数据到 MetricsHistory。
 * @param {Array} videos - 包含 videoId, publishedAt, viewCount, likeCount, commentCount 的视频对象数组
 * @param {string} fetchedAt - 本轮抓取时间
 */
function appendMetricsHistory_(videos, fetchedAt) {
  const sheet = getOrCreateMetricsHistorySheet_();
  ensureMetricsHistoryHeader_(sheet);

  // 构建行数据
  const rows = videos.map((video) => [
    video.videoId,
    video.publishedAt,
    video.viewCount,
    video.likeCount,
    video.commentCount,
    fetchedAt,
  ]);

  if (rows.length === 0) {
    return;
  }

  // 追加到表尾
  const lastRow = sheet.getLastRow();
  const startRow = lastRow < 1 ? 2 : lastRow + 1;
  sheet.getRange(startRow, 1, rows.length, METRICS_HISTORY_HEADERS.length).setValues(rows);

  logInfo_('metricsHistory.appended', {
    count: rows.length,
    fetchedAt,
  });
}

/**
 * 读取 MetricsHistory 中所有历史数据。
 * @returns {Array} 历史记录数组
 */
function readMetricsHistory_() {
  const sheet = getOrCreateMetricsHistorySheet_();
  const lastRow = sheet.getLastRow();
  if (lastRow < 2) {
    return [];
  }

  const values = sheet.getRange(2, 1, lastRow - 1, METRICS_HISTORY_HEADERS.length).getValues();

  return values.map((row) => ({
    videoId: String(row[0] || ''),
    publishedAt: normalizeToIsoString_(row[1]),
    viewCount: toSafeNumber_(row[2]),
    likeCount: toSafeNumber_(row[3]),
    commentCount: toSafeNumber_(row[4]),
    fetchedAt: normalizeToIsoString_(row[5]),
  })).filter((item) => item.videoId);
}

// ============================================================
// TrendingPool 热门池相关函数
// ============================================================

const TRENDING_POOL_HEADERS = [
  'videoId',
  'title',
  'channelTitle',
  'publishedAt',
  'views_day',
  'views_week',
  'views_15d',
  'views_month',
  'growth_day',
  'growth_week',
  'sources',
  'category',
  'regionRestricted',
  'membershipOnly',
  'url',
];

const TRENDING_POOL_SHEET_NAME = 'TrendingPool';

/**
 * 获取或创建 TrendingPool 工作表。
 */
function getOrCreateTrendingPoolSheet_() {
  const spreadsheet = SpreadsheetApp.getActiveSpreadsheet();
  if (!spreadsheet) {
    throw new Error('No active spreadsheet. Bind this script to a Google Sheet.');
  }

  let sheet = spreadsheet.getSheetByName(TRENDING_POOL_SHEET_NAME);
  if (!sheet) {
    sheet = spreadsheet.insertSheet(TRENDING_POOL_SHEET_NAME);
  }
  return sheet;
}

/**
 * 确保 TrendingPool 表头存在。
 */
function ensureTrendingPoolHeader_(sheet) {
  const headerRange = sheet.getRange(1, 1, 1, TRENDING_POOL_HEADERS.length);
  const currentHeaders = headerRange.getValues()[0];

  const hasHeader = currentHeaders.some((cell) => String(cell || '').trim() !== '');
  if (!hasHeader) {
    headerRange.setValues([TRENDING_POOL_HEADERS]);
    sheet.setFrozenRows(1);
  }
}

/**
 * 获取北京时区（UTC+8）的日期边界。
 */
function getBeijingTimeBoundaries_() {
  const now = new Date();
  // 转换为北京时区
  const beijingOffset = 8 * 60 * 60 * 1000;
  const nowBeijing = new Date(now.getTime() + beijingOffset - now.getTimezoneOffset() * 60 * 1000);

  const year = nowBeijing.getFullYear();
  const month = nowBeijing.getMonth();
  const date = nowBeijing.getDate();
  const day = nowBeijing.getDay();

  // 今日开始（北京时间）
  const todayStart = new Date(Date.UTC(year, month, date, 0, 0, 0));
  const todayStartBeijingMs = todayStart.getTime() - beijingOffset;

  // 本周开始（周一 北京时间）
  const daysSinceMonday = day === 0 ? 6 : day - 1;
  const weekStart = new Date(Date.UTC(year, month, date - daysSinceMonday, 0, 0, 0));
  const weekStartBeijingMs = weekStart.getTime() - beijingOffset;

  // 本月开始
  const monthStart = new Date(Date.UTC(year, month, 1, 0, 0, 0));
  const monthStartBeijingMs = monthStart.getTime() - beijingOffset;

  // 15天前
  const fifteenDaysAgo = new Date(Date.UTC(year, month, date - 15, 0, 0, 0));
  const fifteenDaysAgoMs = fifteenDaysAgo.getTime() - beijingOffset;

  return {
    todayStartMs: todayStartBeijingMs,
    weekStartMs: weekStartBeijingMs,
    monthStartMs: monthStartBeijingMs,
    fifteenDaysAgoMs: fifteenDaysAgoMs,
    nowMs: now.getTime(),
  };
}

/**
 * 根据发布时间和抓取记录，计算指定时间段的播放量。
 * @param {Array} history - 该视频的所有历史记录（按 fetchedAt 升序）
 * @param {number} periodStartMs - 周期开始时间（毫秒，UTC）
 * @param {number} periodEndMs - 周期结束时间（毫秒，UTC）
 * @returns {number} 该时间段的播放量增量
 */
function computeViewsInPeriod_(history, periodStartMs, periodEndMs) {
  if (!history || history.length === 0) {
    return 0;
  }

  // 找到周期结束前的最新记录
  let latestBeforePeriod = null;
  let earliestInPeriod = null;

  for (let i = 0; i < history.length; i++) {
    const recordTime = new Date(history[i].fetchedAt).getTime();

    if (recordTime < periodStartMs) {
      latestBeforePeriod = history[i];
    }
    if (recordTime >= periodStartMs && recordTime <= periodEndMs && !earliestInPeriod) {
      earliestInPeriod = history[i];
    }
  }

  // 如果周期内没有数据，返回0
  if (!earliestInPeriod) {
    return 0;
  }

  // 计算增量：期末 - 期初
  const startViews = latestBeforePeriod ? latestBeforePeriod.viewCount : 0;
  const endViews = earliestInPeriod.viewCount;

  return Math.max(0, endViews - startViews);
}

/**
 * 构建 videoId -> history 映射。
 */
function buildVideoHistoryMap_(history) {
  const map = new Map();
  history.forEach((record) => {
    if (!map.has(record.videoId)) {
      map.set(record.videoId, []);
    }
    map.get(record.videoId).push(record);
  });

  // 对每个视频的历史按时间排序
  map.forEach((records, videoId) => {
    records.sort((a, b) => new Date(a.fetchedAt).getTime() - new Date(b.fetchedAt).getTime());
  });

  return map;
}

/**
 * 生成 TrendingPool 数据。
 * 读取 MetricsHistory 和 Videos，计算每个视频的日/周/15天/月播放量及增速。
 */
function computeTrendingPool_() {
  const history = readMetricsHistory_();
  if (history.length === 0) {
    return [];
  }

  const historyMap = buildVideoHistoryMap_(history);
  const boundaries = getBeijingTimeBoundaries_();
  const nowMs = boundaries.nowMs;

  // 读取最新 Videos 快照获取标题、频道等信息
  const videosSheet = getOrCreateVideosSheet_();
  const lastRow = videosSheet.getLastRow();
  const videosMap = new Map();

  if (lastRow >= 2) {
    const videoValues = videosSheet.getRange(2, 1, lastRow - 1, HEADERS.length).getValues();
    videoValues.forEach((row) => {
      const videoId = String(row[0] || '');
      if (videoId) {
        videosMap.set(videoId, {
          title: String(row[1] || ''),
          channelTitle: String(row[2] || ''),
          publishedAt: normalizeToIsoString_(row[3]),
          sources: String(row[12] || ''),
          category: String(row[13] || ''),
          regionRestricted: String(row[14] || ''),
          membershipOnly: String(row[15] || ''),
          url: String(row[11] || ''),
        });
      }
    });
  }

  const trendingRows = [];

  historyMap.forEach((records, videoId) => {
    const latestRecord = records[records.length - 1];
    const videoInfo = videosMap.get(videoId) || {};

    // 计算各周期播放量
    const views_day = computeViewsInPeriod_(records, boundaries.todayStartMs, nowMs);
    const views_week = computeViewsInPeriod_(records, boundaries.weekStartMs, nowMs);
    const views_15d = computeViewsInPeriod_(records, boundaries.fifteenDaysAgoMs, nowMs);
    const views_month = computeViewsInPeriod_(records, boundaries.monthStartMs, nowMs);

    // 计算增速（如果有历史数据）
    let growth_day = 0;
    let growth_week = 0;

    // 昨日播放量用于计算日增速
    const yesterdayStartMs = boundaries.todayStartMs - 24 * 60 * 60 * 1000;
    const views_yesterday = computeViewsInPeriod_(records, yesterdayStartMs, boundaries.todayStartMs);
    if (views_yesterday > 0) {
      growth_day = (views_day - views_yesterday) / views_yesterday;
    }

    // 上周播放量用于计算周增速
    const lastWeekStartMs = boundaries.weekStartMs - 7 * 24 * 60 * 60 * 1000;
    const views_lastWeek = computeViewsInPeriod_(records, lastWeekStartMs, boundaries.weekStartMs);
    if (views_lastWeek > 0) {
      growth_week = (views_week - views_lastWeek) / views_lastWeek;
    }

    // 只有当有播放量时才加入热门池
    if (views_day > 0 || views_week > 0 || views_15d > 0 || views_month > 0) {
      trendingRows.push([
        videoId,
        videoInfo.title || '',
        videoInfo.channelTitle || '',
        videoInfo.publishedAt || '',
        views_day,
        views_week,
        views_15d,
        views_month,
        growth_day,
        growth_week,
        videoInfo.sources || '',
        videoInfo.category || '',
        videoInfo.regionRestricted || '',
        videoInfo.membershipOnly || '',
        videoInfo.url || '',
      ]);
    }
  });

  return trendingRows;
}

/**
 * 写入 TrendingPool 表。
 */
function writeTrendingPool_(rows) {
  const sheet = getOrCreateTrendingPoolSheet_();
  ensureTrendingPoolHeader_(sheet);

  const lastRow = sheet.getLastRow();
  if (lastRow > 1) {
    sheet.getRange(2, 1, lastRow - 1, TRENDING_POOL_HEADERS.length).clearContent();
  }

  if (rows.length) {
    sheet.getRange(2, 1, rows.length, TRENDING_POOL_HEADERS.length).setValues(rows);
  }

  logInfo_('trendingPool.written', {
    count: rows.length,
  });
}

/**
 * 定时任务：每日更新 TrendingPool。
 * 可以在 runHourlySync 完成后调用，或单独设置每日触发器。
 */
function runDailyTrendingPoolUpdate() {
  logInfo_('trendingPool.update.started', {});

  try {
    const rows = computeTrendingPool_();
    writeTrendingPool_(rows);

    logInfo_('trendingPool.update.completed', {
      count: rows.length,
    });

    return {
      count: rows.length,
      message: 'TrendingPool updated.',
    };
  } catch (error) {
    logError_('trendingPool.update.failed', error, {});
    throw error;
  }
}

// ============================================================
// LateBloomers 潜力挖掘相关函数
// ============================================================

const LATE_BLOOMERS_HEADERS = [
  'videoId',
  'title',
  'channelTitle',
  'publishedAt',
  'views_at_3d',
  'views_at_7d',
  'views_at_14d',
  'views_at_30d',
  'views_at_60d',
  'views_at_90d',
  'growthPattern',
  'url',
  'fetchedAt',
];

const LATE_BLOOMERS_SHEET_NAME = 'LateBloomers';

/**
 * 获取或创建 LateBloomers 工作表。
 */
function getOrCreateLateBloomersSheet_() {
  const spreadsheet = SpreadsheetApp.getActiveSpreadsheet();
  if (!spreadsheet) {
    throw new Error('No active spreadsheet. Bind this script to a Google Sheet.');
  }

  let sheet = spreadsheet.getSheetByName(LATE_BLOOMERS_SHEET_NAME);
  if (!sheet) {
    sheet = spreadsheet.insertSheet(LATE_BLOOMERS_SHEET_NAME);
  }
  return sheet;
}

/**
 * 确保 LateBloomers 表头存在。
 */
function ensureLateBloomersHeader_(sheet) {
  const headerRange = sheet.getRange(1, 1, 1, LATE_BLOOMERS_HEADERS.length);
  const currentHeaders = headerRange.getValues()[0];

  const hasHeader = currentHeaders.some((cell) => String(cell || '').trim() !== '');
  if (!hasHeader) {
    headerRange.setValues([LATE_BLOOMERS_HEADERS]);
    sheet.setFrozenRows(1);
  }
}

/**
 * 根据发布时间和历史记录，估算特定天数的播放量。
 * 使用线性插值或最接近的点。
 * @param {Array} history - 该视频的历史记录（按 fetchedAt 升序）
 * @param {string} publishedAt - 发布时间
 * @param {number} targetDays - 目标天数
 * @returns {number} 估算的播放量
 */
function estimateViewsAtDay_(history, publishedAt, targetDays) {
  if (!history || history.length === 0 || !publishedAt) {
    return 0;
  }

  const publishTime = new Date(publishedAt).getTime();
  const targetTime = publishTime + targetDays * 24 * 60 * 60 * 1000;

  // 找到最接近目标时间的记录
  let closest = null;
  let minDiff = Infinity;

  for (let i = 0; i < history.length; i++) {
    const recordTime = new Date(history[i].fetchedAt).getTime();
    const diff = Math.abs(recordTime - targetTime);

    if (diff < minDiff) {
      minDiff = diff;
      closest = history[i];
    }
  }

  // 如果最接近的记录超过目标时间 7 天，返回0（数据太旧）
  const diffDays = minDiff / (24 * 60 * 60 * 1000);
  if (diffDays > 7) {
    return 0;
  }

  return closest ? closest.viewCount : 0;
}

/**
 * 确定增长模式标签。
 */
function determineGrowthPattern_(views_3d, views_7d, views_14d, views_30d, views_60d, views_90d) {
  // 90天爆发
  if (views_90d > 0 && views_60d > 0 && views_90d >= 5 * views_60d) {
    return '90d-burst';
  }
  // 60天爆发
  if (views_60d > 0 && views_30d > 0 && views_60d >= 5 * views_30d) {
    return '60d-burst';
  }
  // 30天爆发
  if (views_30d > 0 && views_14d > 0 && views_30d >= 5 * views_14d) {
    return '30d-burst';
  }
  // 14天爆发
  if (views_14d > 0 && views_7d > 0 && views_14d >= 3 * views_7d) {
    return '14d-burst';
  }
  // 7天爆发
  if (views_7d > 0 && views_3d > 0 && views_7d >= 3 * views_3d) {
    return '7d-burst';
  }
  // 慢热型
  if (views_90d > 10000 && views_7d < 1000) {
    return 'slow-burn';
  }

  return 'stable';
}

/**
 * 生成 LateBloomers 数据。
 */
function computeLateBloomers_() {
  const history = readMetricsHistory_();
  if (history.length === 0) {
    return [];
  }

  const historyMap = buildVideoHistoryMap_(history);

  // 读取最新 Videos 快照获取标题、频道等信息
  const videosSheet = getOrCreateVideosSheet_();
  const lastRow = videosSheet.getLastRow();
  const videosMap = new Map();

  if (lastRow >= 2) {
    const videoValues = videosSheet.getRange(2, 1, lastRow - 1, HEADERS.length).getValues();
    videoValues.forEach((row) => {
      const videoId = String(row[0] || '');
      if (videoId) {
        videosMap.set(videoId, {
          title: String(row[1] || ''),
          channelTitle: String(row[2] || ''),
          publishedAt: normalizeToIsoString_(row[3]),
          url: String(row[11] || ''),
        });
      }
    });
  }

  const lateBloomersRows = [];
  const now = new Date().toISOString();

  historyMap.forEach((records, videoId) => {
    const latestRecord = records[records.length - 1];
    const videoInfo = videosMap.get(videoId) || {};
    const publishedAt = videoInfo.publishedAt || latestRecord.publishedAt;

    if (!publishedAt) {
      return;
    }

    // 计算各节点播放量
    const views_3d = estimateViewsAtDay_(history, publishedAt, 3);
    const views_7d = estimateViewsAtDay_(history, publishedAt, 7);
    const views_14d = estimateViewsAtDay_(history, publishedAt, 14);
    const views_30d = estimateViewsAtDay_(history, publishedAt, 30);
    const views_60d = estimateViewsAtDay_(history, publishedAt, 60);
    const views_90d = estimateViewsAtDay_(history, publishedAt, 90);

    // 判断是否为潜力视频（需要有一定增长）
    const growthPattern = determineGrowthPattern_(views_3d, views_7d, views_14d, views_30d, views_60d, views_90d);

    // 只有存在有效增长模式的才加入
    if (growthPattern !== 'stable') {
      lateBloomersRows.push([
        videoId,
        videoInfo.title || '',
        videoInfo.channelTitle || '',
        publishedAt,
        views_3d,
        views_7d,
        views_14d,
        views_30d,
        views_60d,
        views_90d,
        growthPattern,
        videoInfo.url || '',
        now,
      ]);
    }
  });

  // 按 90天播放量降序排序
  lateBloomersRows.sort((a, b) => Number(b[9] || 0) - Number(a[9] || 0));

  return lateBloomersRows;
}

/**
 * 写入 LateBloomers 表。
 */
function writeLateBloomers_(rows) {
  const sheet = getOrCreateLateBloomersSheet_();
  ensureLateBloomersHeader_(sheet);

  const lastRow = sheet.getLastRow();
  if (lastRow > 1) {
    sheet.getRange(2, 1, lastRow - 1, LATE_BLOOMERS_HEADERS.length).clearContent();
  }

  if (rows.length) {
    sheet.getRange(2, 1, rows.length, LATE_BLOOMERS_HEADERS.length).setValues(rows);
  }

  logInfo_('lateBloomers.written', {
    count: rows.length,
  });
}

/**
 * 每周潜力挖掘任务。
 * 建议每周一凌晨 2:00 执行。
 */
function runWeeklyPotentialMining() {
  logInfo_('lateBloomers.mining.started', {});

  try {
    const rows = computeLateBloomers_();
    writeLateBloomers_(rows);

    logInfo_('lateBloomers.mining.completed', {
      count: rows.length,
    });

    return {
      count: rows.length,
      message: 'LateBloomers updated.',
    };
  } catch (error) {
    logError_('lateBloomers.mining.failed', error, {});
    throw error;
  }
}

/**
 * 设置每周潜力挖掘触发器（每周一凌晨 2:00）。
 */
function setupWeeklyPotentialMiningTrigger() {
  // 删除已有触发器
  const triggers = ScriptApp.getProjectTriggers();
  triggers.forEach((trigger) => {
    if (trigger.getHandlerFunction() === 'runWeeklyPotentialMining') {
      ScriptApp.deleteTrigger(trigger);
    }
  });

  // 创建每周一凌晨 2:00 的触发器
  // 注意：Google Apps Script 的周触发器不支持精确到分钟和小时
  // 这里设置为每周日凌晨，然后脚本内部判断是否为周一
  ScriptApp.newTrigger('runWeeklyPotentialMining')
    .timeBased()
    .onWeekDay(ScriptApp.WeekDay.SUNDAY)
    .atHour(2)
    .create();

  logInfo_('trigger.weeklyMining.setup', {
    handler: 'runWeeklyPotentialMining',
    schedule: 'Sunday 2:00 AM',
  });

  return {
    message: 'Weekly potential mining trigger created.',
  };
}

/**
 * 获取或创建 Videos 工作表。
 */
function getOrCreateVideosSheet_() {
  const spreadsheet = SpreadsheetApp.getActiveSpreadsheet();
  if (!spreadsheet) {
    throw new Error('No active spreadsheet. Bind this script to a Google Sheet.');
  }

  let sheet = spreadsheet.getSheetByName(CONFIG.SHEET_NAME);
  if (!sheet) {
    sheet = spreadsheet.insertSheet(CONFIG.SHEET_NAME);
  }
  return sheet;
}

/**
 * 表头校验：无表头时自动写入。
 */
function ensureHeader_(sheet) {
  const headerRange = sheet.getRange(1, 1, 1, HEADERS.length);
  const currentHeaders = headerRange.getValues()[0];

  const hasHeader = currentHeaders.some((cell) => String(cell || '').trim() !== '');
  if (!hasHeader) {
    headerRange.setValues([HEADERS]);
    sheet.setFrozenRows(1);
    return;
  }

  const mismatch = HEADERS.some(
    (header, index) => String(currentHeaders[index] || '') !== header
  );
  if (mismatch) {
    headerRange.setValues([HEADERS]);
  }
}

/**
 * 标记来源（minecraft / roblox / trending）。
 */
function markSources_(sourceMap, ids, sourceTag) {
  ids.forEach((id) => {
    if (!sourceMap.has(id)) {
      sourceMap.set(id, new Set());
    }
    sourceMap.get(id).add(sourceTag);
  });
}

/**
 * 将 videos.list 结果映射为表格行。
 */
/**
 * 推导 category 列：根据 sources 判断是沙盒游戏还是热门
 * - 包含 minecraft/roblox/miniworld -> sandbox_xxx
 * - 仅 trending -> trending
 * - 混合来源 -> sandbox 优先
 */
function deriveCategory_(sources) {
  if (!sources || sources.length === 0) {
    return '';
  }
  const sourceSet = sources instanceof Set ? sources : new Set(sources);

  if (sourceSet.has('minecraft')) return 'sandbox_minecraft';
  if (sourceSet.has('roblox')) return 'sandbox_roblox';
  if (sourceSet.has('miniworld')) return 'sandbox_miniworld';
  if (sourceSet.has('trending') && sourceSet.size === 1) return 'trending';
  if (sourceSet.has('trending')) return 'mixed';

  return sourceSet.values().next().value || '';
}

/**
 * 解析地区限制和会员标记
 * @param {Object} video - YouTube API 返回的视频对象
 * @returns {Object} { regionRestricted, membershipOnly, restrictionNote }
 */
function parseRestrictions_(video) {
  const contentDetails = video.contentDetails || {};
  const contentRating = video.contentRating || {};

  let regionRestricted = '';
  let membershipOnly = '';
  let restrictionNote = '';

  // 地区限制
  const regionRestriction = contentDetails.regionRestriction || {};
  if (regionRestriction.blocked && regionRestriction.blocked.length > 0) {
    regionRestricted = 'blocked:' + regionRestriction.blocked.join(',');
    restrictionNote += 'blocked in ' + regionRestriction.blocked.join(',') + '; ';
  }
  if (regionRestriction.allowed && regionRestriction.allowed.length > 0) {
    if (!regionRestricted) {
      regionRestricted = 'allowed:' + regionRestriction.allowed.join(',');
      restrictionNote += 'only available in ' + regionRestriction.allowed.join(',') + '; ';
    }
  }

  // 会员专属 / 付费
  if (contentDetails.paid === true) {
    membershipOnly = 'paid';
    restrictionNote += 'paid content; ';
  }
  if (contentDetails.subscriptionPricing && contentDetails.subscriptionPricing.length > 0) {
    membershipOnly = membershipOnly || 'subscription';
    restrictionNote += 'subscription required; ';
  }

  // 版权内容标记
  if (contentDetails.licensedContent === true) {
    restrictionNote += 'licensed content; ';
  }

  // 年龄限制
  if (contentRating && (contentRating.ytRating === 'ytAgeRestricted' || contentRating.ageLimit > 0)) {
    restrictionNote += 'age restricted; ';
  }

  // 清理最后的分号空格
  restrictionNote = restrictionNote.replace(/;\s*$/, '');

  return {
    regionRestricted: regionRestricted,
    membershipOnly: membershipOnly,
    restrictionNote: restrictionNote,
  };
}

function mapVideoToRow_(video, sourceMap, fetchedAt, previousMetricsMap) {
  const snippet = video.snippet || {};
  const statistics = video.statistics || {};
  const contentDetails = video.contentDetails || {};
  const id = video.id;
  const sourceSet = sourceMap.get(id) || new Set();

  const viewCount = toSafeNumber_(statistics.viewCount);
  const dailyViewIncrease = estimateDailyViewIncrease_(
    id,
    viewCount,
    fetchedAt,
    previousMetricsMap
  );

  // 推导 category
  const category = deriveCategory_(sourceSet);

  // 解析地区限制和会员标记
  const restrictions = parseRestrictions_(video);

  return [
    id,
    snippet.title || '',
    snippet.channelTitle || '',
    snippet.publishedAt || '',
    truncateText_(snippet.description || '', CONFIG.DESCRIPTION_MAX_LENGTH),
    pickThumbnail_(snippet),
    contentDetails.duration || '',
    viewCount,
    dailyViewIncrease === null ? '' : dailyViewIncrease,
    toSafeNumber_(statistics.likeCount),
    toSafeNumber_(statistics.commentCount),
    id ? 'https://www.youtube.com/watch?v=' + id : '',
    Array.from(sourceSet).sort().join(','),
    category,
    restrictions.regionRestricted,
    restrictions.membershipOnly,
    restrictions.restrictionNote,
    fetchedAt,
  ];
}

/**
 * 默认排序策略：按播放量降序。
 */
function sortRows_(rows) {
  if (CONFIG.DEFAULT_SORT === 'viewCountDesc') {
    // viewCount 在第 8 列（索引 7）
    rows.sort((a, b) => Number(b[7] || 0) - Number(a[7] || 0));
    return;
  }

  // publishedAt 在第 4 列（索引 3）
  rows.sort((a, b) => String(b[3] || '').localeCompare(String(a[3] || '')));
}

/**
 * 是否判定为 Shorts（按时长 + 文案标记）。
 */
function isShortVideo_(video) {
  const snippet = video.snippet || {};
  const contentDetails = video.contentDetails || {};
  const durationSeconds = parseIsoDurationToSeconds_(contentDetails.duration || '');

  if (durationSeconds > 0 && durationSeconds <= CONFIG.SHORTS_MAX_SECONDS) {
    return true;
  }

  const markerText =
    (snippet.title || '') + ' ' + (snippet.description || '');

  if (/(^|\W)#shorts(\W|$)/i.test(markerText)) {
    return true;
  }

  if (/(^|\W)shorts(\W|$)/i.test(markerText)) {
    return true;
  }

  return false;
}

/**
 * 估算“日增播放量”：根据上一次快照按时间间隔折算到24小时。
 */
function estimateDailyViewIncrease_(
  videoId,
  currentViewCount,
  currentFetchedAt,
  previousMetricsMap
) {
  if (!videoId || !previousMetricsMap || !previousMetricsMap.has(videoId)) {
    return null;
  }

  const previous = previousMetricsMap.get(videoId);
  const previousViewCount = toSafeNumber_(previous.viewCount);
  const delta = currentViewCount - previousViewCount;

  const previousAtMs = Date.parse(previous.fetchedAt || '');
  const currentAtMs = Date.parse(currentFetchedAt || '');
  if (!Number.isFinite(previousAtMs) || !Number.isFinite(currentAtMs)) {
    return delta;
  }

  const diffMs = currentAtMs - previousAtMs;
  if (diffMs <= 0) {
    return delta;
  }

  const diffHours = diffMs / 3600000;
  return Math.round((delta * 24) / diffHours);
}

/**
 * 优先取质量更高缩略图。
 */
function pickThumbnail_(snippet) {
  const thumbs = (snippet && snippet.thumbnails) || {};
  return (
    (thumbs.maxres && thumbs.maxres.url) ||
    (thumbs.standard && thumbs.standard.url) ||
    (thumbs.high && thumbs.high.url) ||
    (thumbs.medium && thumbs.medium.url) ||
    (thumbs.default && thumbs.default.url) ||
    ''
  );
}

function toSafeNumber_(value) {
  if (value === null || value === undefined || value === '') {
    return 0;
  }
  const num = Number(value);
  return Number.isFinite(num) ? num : 0;
}

function truncateText_(text, maxLength) {
  if (!text || text.length <= maxLength) {
    return text || '';
  }
  return text.slice(0, maxLength - 1) + '...';
}

function chunkArray_(arr, size) {
  const out = [];
  for (let i = 0; i < arr.length; i += size) {
    out.push(arr.slice(i, i + size));
  }
  return out;
}

function toQueryString_(params) {
  return Object.keys(params)
    .filter((key) => params[key] !== undefined && params[key] !== null)
    .map((key) =>
      encodeURIComponent(key) + '=' + encodeURIComponent(String(params[key]))
    )
    .join('&');
}

function normalizeToIsoString_(value) {
  if (value instanceof Date) {
    return value.toISOString();
  }
  if (value === null || value === undefined || value === '') {
    return '';
  }
  return String(value);
}

/**
 * 将 ISO8601 时长（PT#H#M#S）转换为秒。
 */
function parseIsoDurationToSeconds_(isoDuration) {
  const text = String(isoDuration || '');
  const match = text.match(/^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$/i);
  if (!match) {
    return 0;
  }

  const hours = Number(match[1] || 0);
  const minutes = Number(match[2] || 0);
  const seconds = Number(match[3] || 0);

  return hours * 3600 + minutes * 60 + seconds;
}

/**
 * 启动前校验关键配置，避免运行时隐性失败。
 */
function validateConfig_() {
  if (!CONFIG.REGION_CODE) {
    throw new Error('CONFIG.REGION_CODE is required for mostPopular query.');
  }
  if (!Array.isArray(CONFIG.SOURCES) || !CONFIG.SOURCES.length) {
    throw new Error('CONFIG.SOURCES must contain at least one source.');
  }
  if (CONFIG.WRITE_MODE !== 'snapshot_overwrite') {
    throw new Error('Unsupported WRITE_MODE: ' + CONFIG.WRITE_MODE);
  }
  if (
    !Number.isFinite(Number(CONFIG.SHORTS_MAX_SECONDS)) ||
    Number(CONFIG.SHORTS_MAX_SECONDS) <= 0
  ) {
    throw new Error('CONFIG.SHORTS_MAX_SECONDS must be a positive number.');
  }
}

/**
 * 读取 Script Properties 的 YouTube API Key。
 */
function getYoutubeApiKey_() {
  const apiKey = PropertiesService.getScriptProperties().getProperty(
    'YOUTUBE_API_KEY'
  );
  if (!apiKey) {
    throw new Error(
      'Missing script property YOUTUBE_API_KEY. Please set it before running sync.'
    );
  }
  return apiKey;
}

function logInfo_(event, payload) {
  const info = payload || {};
  console.log(
    JSON.stringify({
      level: 'INFO',
      event,
      timestamp: new Date().toISOString(),
      data: info,
    })
  );
}

function logError_(event, error, payload) {
  const info = payload || {};
  console.error(
    JSON.stringify({
      level: 'ERROR',
      event,
      timestamp: new Date().toISOString(),
      message: error && error.message ? error.message : String(error),
      stack: error && error.stack ? String(error.stack) : '',
      data: info,
    })
  );
}
