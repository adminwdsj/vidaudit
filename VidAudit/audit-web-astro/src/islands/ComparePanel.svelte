<script lang="ts">
  import { onDestroy, onMount } from 'svelte';
  import { fetchCompare } from '../lib/api';
  import { formatCompactCount, formatDurationShort } from '../lib/format';
  import { compareHref } from '../lib/paths';
  import type { CompareVideo, TaskRecord } from '../lib/report-types';
  import GradeBadge from './GradeBadgeSvelte.svelte';

  const MIN_VIDS = 1;
  const MIN_COMPARE_RESULTS = 2;
  const MAX_VIDS = 5;

  type MetricRow = {
    key: string;
    label: string;
    detail: string;
    getValue: (video: CompareVideo) => string;
    getNumeric?: (video: CompareVideo) => number | null;
    expandText?: (video: CompareVideo) => string;
  };

  type CompareHistoryItem = {
    id: string;
    vids: string[];
    rawInput: string;
    savedAt: number;
  };

  const COMPARE_HISTORY_KEY = 'vidaudit.compare.history.v1';
  const MAX_COMPARE_HISTORY = 8;

  let inputText = $state('');
  let loading = $state(false);
  let requestError = $state('');
  let videos = $state.raw<CompareVideo[]>([]);
  let comparedVids = $state.raw<string[]>([]);
  let autoFilledVids = $state.raw<string[]>([]);
  let missingVids = $state.raw<string[]>([]);
  let pendingTasks = $state.raw<Array<Pick<TaskRecord, 'task_id' | 'vid' | 'title' | 'status' | 'progress' | 'stage' | 'line' | 'source_url'>>>([]);
  let analysisStarted = $state(false);
  let expandedMetricKey = $state('');
  let sortMode = $state<'input' | 'score' | 'views' | 'risk' | 'quality'>('input');
  let copyNotice = $state('');
  let compareHistory = $state.raw<CompareHistoryItem[]>([]);
  let restoredFromHistory = $state(false);

  let requestSerial = 0;
  let autoRefreshTimer: ReturnType<typeof setTimeout> | null = null;

  function extractVid(token: string): string {
    const raw = token.trim();
    if (!raw) return '';

    try {
      const url = new URL(raw);
      const reportMatch = url.pathname.match(/\/r\/([^/]+)/i);
      if (reportMatch?.[1]) return reportMatch[1];
      const youtubeVid = url.searchParams.get('v');
      if (youtubeVid) return youtubeVid;
      const shortMatch = url.hostname.includes('youtu.be') ? url.pathname.replace(/^\//, '').split('/')[0] : '';
      if (shortMatch) return shortMatch;
    } catch {
      // 不是 URL，继续按普通 VID 处理
    }

    const localReportMatch = raw.match(/\/r\/([^/?#\s]+)/i);
    if (localReportMatch?.[1]) return localReportMatch[1];
    const youtubeParamMatch = raw.match(/[?&]v=([^&#\s]+)/i);
    if (youtubeParamMatch?.[1]) return youtubeParamMatch[1];
    return raw.replace(/^@+/, '').replace(/[?#].*$/, '').trim();
  }

  function parseVids(source: string): string[] {
    const chunks = source
      .split(/[\s,，]+/)
      .map(extractVid)
      .filter(Boolean);

    return Array.from(new Set(chunks));
  }

  function buildHistoryId(vids: string[]): string {
    return vids.join('|');
  }

  function formatHistoryTime(value: number): string {
    const date = new Date(value);
    if (!Number.isFinite(date.getTime())) return '未知时间';
    return date.toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' });
  }

  function loadCompareHistory(): CompareHistoryItem[] {
    if (typeof window === 'undefined') return [];
    try {
      const parsed = JSON.parse(window.localStorage.getItem(COMPARE_HISTORY_KEY) || '[]');
      if (!Array.isArray(parsed)) return [];
      return parsed
        .map((item): CompareHistoryItem | null => {
          const vids = Array.isArray(item?.vids) ? item.vids.map(String).filter(Boolean).slice(0, MAX_VIDS) : [];
          if (vids.length === 0) return null;
          return {
            id: buildHistoryId(vids),
            vids,
            rawInput: typeof item.rawInput === 'string' && item.rawInput.trim() ? item.rawInput : vids.join('\n'),
            savedAt: Number.isFinite(Number(item.savedAt)) ? Number(item.savedAt) : Date.now(),
          };
        })
        .filter((item): item is CompareHistoryItem => item !== null)
        .slice(0, MAX_COMPARE_HISTORY);
    } catch {
      return [];
    }
  }

  function persistCompareHistory(items: CompareHistoryItem[]) {
    if (typeof window === 'undefined') return;
    try {
      window.localStorage.setItem(COMPARE_HISTORY_KEY, JSON.stringify(items.slice(0, MAX_COMPARE_HISTORY)));
    } catch {
      // 本地存储不可用时忽略，不影响对比主流程
    }
  }

  function saveCompareHistory(vids: string[], rawInput = inputText) {
    const normalized = Array.from(new Set(vids.filter(Boolean))).slice(0, MAX_VIDS);
    if (normalized.length === 0) return;
    const id = buildHistoryId(normalized);
    const next: CompareHistoryItem = {
      id,
      vids: normalized,
      rawInput: rawInput.trim() || normalized.join('\n'),
      savedAt: Date.now(),
    };
    compareHistory = [next, ...compareHistory.filter((item) => item.id !== id)].slice(0, MAX_COMPARE_HISTORY);
    persistCompareHistory(compareHistory);
  }

  function formatMetric(value: number | null | undefined): string {
    if (value === null || value === undefined || !Number.isFinite(value)) return '—';
    const abs = Math.abs(value);
    const digits = abs >= 100 ? 1 : abs >= 10 ? 2 : 3;
    return value.toFixed(digits).replace(/\.?0+$/, '');
  }

  function getComparableScore(video: CompareVideo): number | null {
    if (video.weighted !== null && video.weighted !== undefined && Number.isFinite(video.weighted)) {
      return Number(video.weighted);
    }

    const scoreAsNumber = Number(video.score);
    return Number.isFinite(scoreAsNumber) ? scoreAsNumber : null;
  }

  function pickVideoByMetric(
    items: CompareVideo[],
    metric: (video: CompareVideo) => number | null,
    direction: 'max' | 'min',
  ): CompareVideo | null {
    let picked: CompareVideo | null = null;
    let pickedValue: number | null = null;

    for (const item of items) {
      const value = metric(item);
      if (value === null) continue;

      if (picked === null || pickedValue === null) {
        picked = item;
        pickedValue = value;
        continue;
      }

      if ((direction === 'max' && value > pickedValue) || (direction === 'min' && value < pickedValue)) {
        picked = item;
        pickedValue = value;
      }
    }

    return picked;
  }

  function getPrimaryTitle(video: CompareVideo): string {
    return video.title_zh?.trim() || video.title?.trim() || '未命名视频';
  }

  function getSecondaryTitle(video: CompareVideo): string {
    const original = video.title?.trim() || '';
    const translated = video.title_zh?.trim() || '';
    if (!original || original === translated) return '';
    return original;
  }

  function isHttpSource(source: string): boolean {
    return /^https?:\/\//i.test(source);
  }

  function getSourceLabel(source: string): string {
    if (!source) return '—';
    if (!isHttpSource(source)) return source;

    try {
      return new URL(source).hostname.replace(/^www\./, '');
    } catch {
      return source;
    }
  }

  function getDataQualityLabel(video: CompareVideo): string {
    const score = Number(video.data_quality ?? 0);
    if (score >= 8) return '完整';
    if (score >= 5) return '可用';
    if (score > 0) return '偏少';
    return '缺失';
  }

  function getContentKindLabel(video: CompareVideo): string {
    const kind = String(video.content_kind || video.source_type || '').toLowerCase();
    if (kind === 'text' || kind === 'document') return '文本/文档';
    if (kind === 'local_video') return '本地视频';
    return '视频';
  }

  function getLearningValueLabel(value: string | undefined): string {
    const normalized = String(value || '').toLowerCase();
    if (normalized === 'high') return '高';
    if (normalized === 'medium') return '中';
    if (normalized === 'low') return '低';
    return value || '—';
  }

  function getRiskLabel(video: CompareVideo): string {
    if (video.redline_has_risk) return video.redline_label || '疑似踩红线';
    if (video.degraded) return '降级报告';
    const level = String(video.risk_level || '').toLowerCase();
    if (level === 'high') return '高风险';
    if (level === 'medium') return '中风险';
    if (level === 'low') return '低风险';
    return '正常';
  }

  function getReportHref(video: CompareVideo): string {
    return video.detail_url || `/r/${encodeURIComponent(video.vid)}/`;
  }

  function buildErrorMessage(error: unknown): string {
    if (!(error instanceof Error)) {
      return '对比接口调用失败了，请稍后再试。';
    }

    const message = error.message?.trim();
    if (!message) {
      return '对比接口返回了空错误，请稍后再试。';
    }

    if (/^HTTP\s+\d+$/i.test(message)) {
      const status = message.replace(/^HTTP\s+/i, '');
      return `接口请求失败，状态码 ${status}。请确认后端服务已经启动。`;
    }

    return message;
  }

  function updateUrl(vids: string[]) {
    if (typeof window === 'undefined') return;
    window.history.replaceState(window.history.state, '', compareHref(vids));
  }

  function clearAutoRefresh() {
    if (autoRefreshTimer) {
      clearTimeout(autoRefreshTimer);
      autoRefreshTimer = null;
    }
  }

  function scheduleAutoRefresh(vids: string[]) {
    if (typeof window === 'undefined') return;
    clearAutoRefresh();
    autoRefreshTimer = setTimeout(() => {
      void runCompare(vids, false);
    }, 8000);
  }

  async function runCompare(vids: string[], shouldSyncUrl = true) {
    if (vids.length < MIN_VIDS || vids.length > MAX_VIDS) {
      return;
    }

    const serial = ++requestSerial;
    comparedVids = [...vids];
    autoFilledVids = [];
    missingVids = [];
    pendingTasks = [];
    analysisStarted = false;
    requestError = '';
    videos = [];
    loading = true;
    expandedMetricKey = '';

    if (shouldSyncUrl) {
      updateUrl(vids);
    }
    saveCompareHistory(vids);

    try {
      const payload = await fetchCompare(vids);
      if (serial !== requestSerial) return;
      videos = Array.isArray(payload.videos) ? payload.videos : [];
      autoFilledVids = Array.isArray(payload.auto_filled_vids) ? payload.auto_filled_vids : [];
      missingVids = Array.isArray(payload.missing_vids) ? payload.missing_vids : [];
      pendingTasks = Array.isArray(payload.pending_tasks) ? payload.pending_tasks : [];
      analysisStarted = Boolean(payload.analysis_started);
      comparedVids = videos.length > 0 ? videos.map((video) => video.vid) : [...vids];
      if (pendingTasks.length > 0) {
        scheduleAutoRefresh([...vids]);
      } else {
        clearAutoRefresh();
      }
    } catch (error) {
      if (serial !== requestSerial) return;
      videos = [];
      requestError = buildErrorMessage(error);
    } finally {
      if (serial === requestSerial) {
        loading = false;
      }
    }
  }

  function syncFromUrl(shouldAutoRun: boolean) {
    if (typeof window === 'undefined') return;

    const params = new URLSearchParams(window.location.search);
    let nextVids = parseVids(params.get('vids') ?? '');
    let restoredRawInput = '';

    if (nextVids.length === 0) {
      const latest = compareHistory[0];
      if (latest?.vids?.length) {
        nextVids = latest.vids;
        restoredRawInput = latest.rawInput;
        restoredFromHistory = true;
        updateUrl(nextVids);
      } else {
        restoredFromHistory = false;
      }
    } else {
      restoredFromHistory = false;
    }

    inputText = restoredRawInput || nextVids.join('\n');

    if (!shouldAutoRun) return;

    if (nextVids.length === 0) {
      comparedVids = [];
      videos = [];
      requestError = '';
      loading = false;
      return;
    }

    if (nextVids.length >= MIN_VIDS && nextVids.length <= MAX_VIDS) {
      void runCompare(nextVids, false);
    }
  }

  function handleSubmit(event: SubmitEvent) {
    event.preventDefault();
    if (!canSubmit) return;
    void runCompare([...normalizedVids]);
  }

  function handleClear() {
    clearAutoRefresh();
    inputText = '';
    comparedVids = [];
    autoFilledVids = [];
    missingVids = [];
    pendingTasks = [];
    analysisStarted = false;
    videos = [];
    requestError = '';
    expandedMetricKey = '';
    sortMode = 'input';
    copyNotice = '';
    updateUrl([]);
  }

  function handleRestoreHistory(item: CompareHistoryItem) {
    inputText = item.rawInput || item.vids.join('\n');
    restoredFromHistory = true;
    void runCompare([...item.vids]);
  }

  function handleClearHistory() {
    compareHistory = [];
    persistCompareHistory([]);
    restoredFromHistory = false;
  }

  async function handleCopyLink() {
    if (typeof window === 'undefined') return;
    const href = `${window.location.origin}${compareHref(comparedVids.length ? comparedVids : normalizedVids)}`;
    try {
      await navigator.clipboard?.writeText(href);
      copyNotice = '已复制对比链接';
    } catch {
      copyNotice = href;
    }
  }

  function handleWindowPopState() {
    syncFromUrl(true);
  }

  function getDeltaClass(metric: MetricRow, currentIndex: number): string {
    if (!metric.getNumeric || displayVideos.length <= 1) return 'delta-neutral';

    const numbers = displayVideos.map((video) => metric.getNumeric?.(video)).filter((value): value is number => value !== null && Number.isFinite(value));
    if (numbers.length <= 1) return 'delta-neutral';

    const current = metric.getNumeric(displayVideos[currentIndex]);
    if (current === null || !Number.isFinite(current)) return 'delta-neutral';

    const max = Math.max(...numbers);
    const min = Math.min(...numbers);
    if (max === min) return 'delta-neutral';
    if (current === max) return 'delta-positive';
    if (current === min) return 'delta-negative';
    return 'delta-neutral';
  }

  const metricRows: MetricRow[] = [
    {
      key: 'score',
      label: '综合评分',
      detail: '分档 + 加权结果',
      getValue: (video) => video.score || '—',
      getNumeric: getComparableScore,
      expandText: (video) => `加权分 ${formatMetric(video.weighted)} / 分档 ${video.score || '—'}`,
    },
    {
      key: 'cover',
      label: '封面评级',
      detail: '点击冲动判断',
      getValue: (video) => video.cover_grade || '—',
      expandText: (video) => `封面评级 ${video.cover_grade || '—'} / 受众 ${video.audience || '未标注'}`,
    },
    {
      key: 'd2',
      label: '维度 D2',
      detail: '结构推进',
      getValue: (video) => formatMetric(video.d2),
      getNumeric: (video) => video.d2,
      expandText: (video) => `结构推进分 ${formatMetric(video.d2)} / 结论：${video.oneliner || '暂无结论'}`,
    },
    {
      key: 'd3',
      label: '维度 D3',
      detail: '节奏与桥段',
      getValue: (video) => formatMetric(video.d3),
      getNumeric: (video) => video.d3,
      expandText: (video) => `节奏与桥段分 ${formatMetric(video.d3)} / 架构 ${video.architecture || '—'}`,
    },
    {
      key: 'd6',
      label: '维度 D6',
      detail: '复用价值',
      getValue: (video) => formatMetric(video.d6),
      getNumeric: (video) => video.d6,
      expandText: (video) => `复用价值分 ${formatMetric(video.d6)} / 一句话结论：${video.oneliner || '暂无结论'}`,
    },
    {
      key: 'improvement_count',
      label: '问题数',
      detail: '改进项数量',
      getValue: (video) => String(video.improvement_count ?? 0),
      getNumeric: (video) => Number.isFinite(video.improvement_count) ? Number(video.improvement_count) * -1 : null,
      expandText: (video) => `共 ${video.improvement_count ?? 0} 个改进项 / 置信度 ${String(video.confidence ?? '—')}`,
    },
    {
      key: 'views',
      label: '播放量',
      detail: '样本影响力',
      getValue: (video) => formatCompactCount(video.view_count),
      getNumeric: (video) => Number.isFinite(video.view_count) ? Number(video.view_count) : null,
      expandText: (video) => `播放量 ${formatCompactCount(video.view_count)} / 频道 ${video.channel || '—'}`,
    },
    {
      key: 'duration',
      label: '时长',
      detail: '内容长度',
      getValue: (video) => formatDurationShort(video.duration),
      getNumeric: (video) => Number.isFinite(video.duration) ? Number(video.duration) : null,
      expandText: (video) => `时长 ${formatDurationShort(video.duration)} / 来源 ${getSourceLabel(video.source_url || video.source)}`,
    },
    {
      key: 'risk',
      label: '风险状态',
      detail: '红线 / 降级',
      getValue: getRiskLabel,
      getNumeric: (video) => video.redline_has_risk ? -3 : video.degraded ? -2 : String(video.risk_level || '').toLowerCase() === 'high' ? -1 : 0,
      expandText: (video) => video.redline_summary || (video.degraded ? '该报告为降级产物，建议后续重跑完整分析。' : '暂无红线风险摘要。'),
    },
    {
      key: 'learning',
      label: '学习价值',
      detail: '是否值得复用',
      getValue: (video) => getLearningValueLabel(video.learning_value),
      getNumeric: (video) => ({ high: 3, medium: 2, low: 1 }[String(video.learning_value || '').toLowerCase()] ?? null),
      expandText: (video) => `学习价值：${getLearningValueLabel(video.learning_value)} / 内容类型：${getContentKindLabel(video)}`,
    },
    {
      key: 'quality',
      label: '数据完整度',
      detail: '指标可用程度',
      getValue: getDataQualityLabel,
      getNumeric: (video) => Number.isFinite(video.data_quality) ? Number(video.data_quality) : null,
      expandText: (video) => `数据完整度 ${video.data_quality ?? 0}/10；${video.report_ready ? '详情页已生成' : '缺少详情页产物'}`,
    },
    {
      key: 'kind',
      label: '内容类型',
      detail: '视频 / 文档',
      getValue: getContentKindLabel,
      expandText: (video) => `内容类型：${getContentKindLabel(video)} / 来源：${video.source_type || video.source || '—'}`,
    },
    {
      key: 'oneliner',
      label: '一句话结论',
      detail: '快速判断方向',
      getValue: (video) => video.oneliner || '暂无结论',
      expandText: (video) => video.oneliner || '暂无一句话结论。',
    },
  ];

  let normalizedVids = $derived(parseVids(inputText));
  let hasCompareHistory = $derived(compareHistory.length > 0);
  let inputError = $derived.by(() => {
    if (normalizedVids.length === 0) return '';
    if (normalizedVids.length < MIN_VIDS) return `至少输入 ${MIN_VIDS} 个样本 ID（VID）；只输入 1 个时，系统会自动推荐对比样本。`;
    if (normalizedVids.length > MAX_VIDS) return `最多只支持 ${MAX_VIDS} 个样本 ID（VID），请删掉多余项。`;
    return '';
  });
  let inputHint = $derived.by(() => {
    if (normalizedVids.length === 0) {
      return `请输入 ${MIN_VIDS} 到 ${MAX_VIDS} 个样本 ID（VID）或报告/YouTube 链接；只填 1 个会自动补推荐样本。`;
    }

    if (normalizedVids.length === 1) return '当前识别到 1 个样本，开始后会自动补充推荐样本。';
    return `当前识别到 ${normalizedVids.length} 个样本 ID（VID）。最多 ${MAX_VIDS} 个。`;
  });
  let canSubmit = $derived(!loading && normalizedVids.length >= MIN_VIDS && normalizedVids.length <= MAX_VIDS);
  let hasPendingAnalysis = $derived(pendingTasks.length > 0);
  let pendingStatusText = $derived.by(() => {
    if (!pendingTasks.length) return '';
    const running = pendingTasks.filter((task) => task.status === 'running').length;
    const queued = pendingTasks.filter((task) => task.status === 'queued' || task.status === 'retry_scheduled').length;
    const failed = pendingTasks.filter((task) => task.status === 'failed').length;
    return `待生成报告 ${pendingTasks.length} 个：运行中 ${running}，排队/等待重试 ${queued}${failed ? `，失败 ${failed}` : ''}`;
  });
  let highestScoreVideo = $derived(pickVideoByMetric(videos, getComparableScore, 'max'));
  let lowestScoreVideo = $derived(pickVideoByMetric(videos, getComparableScore, 'min'));
  let highestViewVideo = $derived(
    pickVideoByMetric(videos, (video) => (Number.isFinite(video.view_count) ? Number(video.view_count) : null), 'max'),
  );
  let riskyCount = $derived(videos.filter((video) => video.redline_has_risk || video.degraded || String(video.risk_level || '').toLowerCase() === 'high').length);
  let averageScore = $derived.by(() => {
    const scores = videos.map(getComparableScore).filter((value): value is number => value !== null && Number.isFinite(value));
    if (!scores.length) return null;
    return scores.reduce((sum, value) => sum + value, 0) / scores.length;
  });
  let displayVideos = $derived.by(() => {
    const indexed = videos.map((video, index) => ({ video, index }));
    if (sortMode === 'score') {
      indexed.sort((a, b) => (getComparableScore(b.video) ?? -Infinity) - (getComparableScore(a.video) ?? -Infinity));
    } else if (sortMode === 'views') {
      indexed.sort((a, b) => Number(b.video.view_count || 0) - Number(a.video.view_count || 0));
    } else if (sortMode === 'risk') {
      indexed.sort((a, b) => Number(Boolean(b.video.redline_has_risk || b.video.degraded)) - Number(Boolean(a.video.redline_has_risk || a.video.degraded)));
    } else if (sortMode === 'quality') {
      indexed.sort((a, b) => Number(b.video.data_quality || 0) - Number(a.video.data_quality || 0));
    }
    return indexed.map((item) => item.video);
  });
  let insightText = $derived.by(() => {
    if (!videos.length) return '';
    const best = highestScoreVideo ? getPrimaryTitle(highestScoreVideo) : '';
    const weakest = lowestScoreVideo && lowestScoreVideo !== highestScoreVideo ? getPrimaryTitle(lowestScoreVideo) : '';
    const riskText = riskyCount > 0 ? `其中 ${riskyCount} 个样本有红线/降级风险，需要优先复核。` : '本组样本未发现明显红线/降级风险。';
    if (best && weakest) return `综合来看，${best} 当前最值得优先参考；${weakest} 是主要短板样本。${riskText}`;
    if (best) return `综合来看，${best} 当前最值得优先参考。${riskText}`;
    return riskText;
  });
  let overviewCards = $derived([
    {
      key: 'samples',
      label: '样本数',
      value: videos.length ? videos.length.toLocaleString('zh-CN') : '—',
      detail: videos.length ? `本次返回 ${videos.length} 条结果` : '等待返回结果',
    },
    {
      key: 'best-score',
      label: '最高分',
      value: highestScoreVideo ? `${highestScoreVideo.score || '—'} / ${formatMetric(getComparableScore(highestScoreVideo))}` : '—',
      detail: highestScoreVideo ? highestScoreVideo.vid : '没有可比较分数',
    },
    {
      key: 'lowest-score',
      label: '最低分',
      value: lowestScoreVideo ? `${lowestScoreVideo.score || '—'} / ${formatMetric(getComparableScore(lowestScoreVideo))}` : '—',
      detail: lowestScoreVideo ? lowestScoreVideo.vid : '没有可比较分数',
    },
    {
      key: 'avg-score',
      label: '平均分',
      value: averageScore === null ? '—' : formatMetric(averageScore),
      detail: averageScore === null ? '没有可比较分数' : '本组样本均值',
    },
    {
      key: 'highest-views',
      label: '最高播放',
      value: highestViewVideo ? formatCompactCount(highestViewVideo.view_count) : '—',
      detail: highestViewVideo ? highestViewVideo.vid : '没有播放量数据',
    },
    {
      key: 'risk-count',
      label: '风险样本',
      value: videos.length ? String(riskyCount) : '—',
      detail: riskyCount ? '建议优先复核' : '暂无明显风险',
    },
  ]);

  onMount(() => {
    compareHistory = loadCompareHistory();
    syncFromUrl(true);
  });

  onDestroy(() => {
    clearAutoRefresh();
  });
</script>

<svelte:window onpopstate={handleWindowPopState} />

<section class="compare-panel" aria-label="样本对比工作台">
  <div class="compare-shell">
    <header class="compare-shell__header">
      <div>
        <div class="ui-kicker">Comparison Desk</div>
        <h2 class="compare-shell__title">矩阵化对比工作台</h2>
        <p class="compare-shell__description">这一版不是只看分数，而是把结构分、封面、问题数、播放量、时长和一句话结论都摊进同一张矩阵。</p>
      </div>
      <div class="compare-header__caps ui-mono">
        <span>MIN {MIN_VIDS}</span>
        <span>MAX {MAX_VIDS}</span>
      </div>
    </header>

    <form class="compare-input-shell" onsubmit={handleSubmit}>
      <div class="compare-input-layout">
        <label class="compare-field">
          <span class="ui-label">样本 ID（VID）输入区</span>
          <textarea
            class="compare-textarea"
            bind:value={inputText}
            rows="4"
            placeholder="示例：\nabc123\n或：abc123, def456\n也支持粘贴 /r/abc123/ 报告链接"
            autocomplete="off"
            autocapitalize="off"
            spellcheck="false"
          ></textarea>
          <div class="compare-field__foot ui-mono">
            <span>{inputHint}</span>
            <span>支持逗号 / 空格 / 换行</span>
          </div>
        </label>

        <div class="compare-action-box">
          <div>
            <div class="ui-label">执行</div>
            <p class="compare-action-box__text">点一次就会调用对比接口，返回后自动刷新矩阵和概览。</p>
          </div>
          <div class="compare-action-buttons">
            <button class="compare-primary-button" type="submit" disabled={!canSubmit}>
              {loading ? '对比中…' : '开始对比'}
            </button>
            <button class="compare-secondary-button" type="button" onclick={handleClear} disabled={loading && videos.length === 0}>
              清空
            </button>
          </div>
        </div>
      </div>

      {#if normalizedVids.length > 0}
        <div class="compare-token-row" aria-label="已识别的样本 ID（VID）列表">
          {#each normalizedVids as vid (vid)}
            <span class="compare-token-chip ui-mono">{vid}</span>
          {/each}
        </div>
      {/if}

      {#if inputError}
        <div class="compare-notice compare-notice--danger" role="alert">
          <strong>输入不符合要求：</strong>
          <span>{inputError}</span>
        </div>
      {/if}
    </form>

    {#if restoredFromHistory && comparedVids.length > 0}
      <section class="compare-state-shell compare-state-shell--info" role="status">
        <h3>已自动恢复上次横向对比</h3>
        <p>这次页面没有带参数，所以已帮你恢复最近一次对比：{comparedVids.join('、')}。</p>
      </section>
    {/if}

    {#if hasCompareHistory}
      <section class="compare-history-panel" aria-label="最近横向对比记录">
        <div class="compare-history-head">
          <div>
            <div class="ui-kicker">Recent Compare</div>
            <h3>最近对比记录</h3>
          </div>
          <button class="compare-secondary-button" type="button" onclick={handleClearHistory}>清除记录</button>
        </div>
        <div class="compare-history-list">
          {#each compareHistory as item (item.id)}
            <button class="compare-history-item" type="button" onclick={() => handleRestoreHistory(item)}>
              <span class="compare-history-item__vids ui-mono">{item.vids.join(' / ')}</span>
              <span class="compare-history-item__meta">{formatHistoryTime(item.savedAt)} · 点击恢复</span>
            </button>
          {/each}
        </div>
      </section>
    {/if}

    <div class="compare-result-stack" aria-busy={loading}>
      {#if loading}
        <section class="compare-state-shell" role="status" aria-live="polite">
          <div class="compare-loading-row">
            <span class="compare-spinner" aria-hidden="true"></span>
            <div>
              <h3>正在拉取对比结果</h3>
              <p>已提交 {comparedVids.length} 个样本 ID（VID），接口返回后会自动刷新下面的概览和矩阵。</p>
            </div>
          </div>
        </section>
      {/if}

      {#if !loading && requestError}
        <section class="compare-state-shell compare-state-shell--danger" role="alert">
          <h3>对比失败了</h3>
          <p>{requestError}</p>
        </section>
      {/if}

      {#if !loading && !requestError && comparedVids.length === 0}
        <section class="compare-state-shell">
          <h3>先输入样本 ID（VID），再开始对比</h3>
          <p>这里会在成功后显示概览卡、横向矩阵和可展开的子指标说明。</p>
        </section>
      {/if}

      {#if !loading && !requestError && comparedVids.length > 0 && videos.length === 0 && !hasPendingAnalysis}
        <section class="compare-state-shell">
          <h3>接口已经返回，但没有可展示的结果</h3>
          <p>请检查这些样本 ID（VID）是否存在报告产物，或者稍后重试一次。</p>
        </section>
      {/if}

      {#if !loading && !requestError && autoFilledVids.length > 0}
        <section class="compare-state-shell compare-state-shell--info" role="status">
          <h3>已自动补齐推荐样本</h3>
          <p>你只输入了部分样本，系统已自动加入 {autoFilledVids.join('、')} 进行横向对比。</p>
        </section>
      {/if}

      {#if !loading && !requestError && hasPendingAnalysis}
        <section class="compare-state-shell compare-state-shell--info" role="status" aria-live="polite">
          <h3>{analysisStarted ? '已自动创建分析任务' : '正在等待分析任务完成'}</h3>
          <p>{pendingStatusText}。页面会每 8 秒自动刷新一次，报告完成后会自动进入横向对比。</p>
          <div class="compare-pending-list">
            {#each pendingTasks as task (task.task_id || task.vid)}
              <article class="compare-pending-item">
                <div>
                  <strong>{task.title || task.vid}</strong>
                  <span class="ui-mono">{task.vid}</span>
                </div>
                <div class="compare-pending-progress">
                  <span>{task.status} / {task.stage}</span>
                  <span>{Math.round(Number(task.progress || 0))}%</span>
                </div>
                {#if task.line}
                  <p>{task.line}</p>
                {/if}
              </article>
            {/each}
          </div>
        </section>
      {/if}

      {#if !loading && !requestError && missingVids.length > 0 && !hasPendingAnalysis}
        <section class="compare-state-shell compare-state-shell--danger" role="alert">
          <h3>部分样本没有找到报告</h3>
          <p>未找到：{missingVids.join('、')}。请确认报告已经生成并同步。</p>
        </section>
      {/if}

      {#if videos.length > 0}
        <section class="compare-control-panel" aria-label="对比排序与结论">
          <div>
            <div class="ui-kicker">Auto Insight</div>
            <p>{insightText}</p>
          </div>
          <div class="compare-control-actions">
            <label class="compare-sort-field">
              <span>排序</span>
              <select bind:value={sortMode}>
                <option value="input">按输入顺序</option>
                <option value="score">按综合评分</option>
                <option value="views">按播放量</option>
                <option value="risk">风险优先</option>
                <option value="quality">数据完整优先</option>
              </select>
            </label>
            <button class="compare-secondary-button" type="button" onclick={handleCopyLink}>复制链接</button>
          </div>
          {#if copyNotice}
            <div class="compare-copy-notice">{copyNotice}</div>
          {/if}
        </section>

        <section class="compare-overview-grid" aria-label="对比概览卡">
          {#each overviewCards as card (card.key)}
            <article class="compare-overview-card">
              <div class="compare-overview-card__label ui-mono">{card.label}</div>
              <div class="compare-overview-card__value">{card.value}</div>
              <div class="compare-overview-card__detail">{card.detail}</div>
            </article>
          {/each}
        </section>

        <section class="compare-matrix-shell" aria-label="多视频矩阵对比">
          <div class="compare-matrix-wrap">
            <div class="compare-matrix-left">
              <div class="compare-matrix-corner">
                <span class="ui-kicker">Metric Engine</span>
              </div>
              {#each metricRows as metric (metric.key)}
                <button
                  type="button"
                  class="compare-metric-row"
                  class:is-expanded={expandedMetricKey === metric.key}
                  onclick={() => (expandedMetricKey = expandedMetricKey === metric.key ? '' : metric.key)}
                >
                  <span class="compare-metric-row__label">{metric.label}</span>
                  <span class="compare-metric-row__detail ui-mono">{metric.detail}</span>
                </button>
              {/each}
            </div>

            <div class="compare-matrix-scroll">
              <div class="compare-matrix-columns" style={`grid-template-columns: repeat(${displayVideos.length}, minmax(260px, 1fr));`}>
                {#each displayVideos as video, index (video.vid)}
                  <article class="compare-video-column">
                    <header class="compare-video-column__header">
                      <div class="compare-video-column__topline ui-mono">
                        <span>#{String(index + 1).padStart(2, '0')}</span>
                        <span>{video.vid}</span>
                      </div>
                      <div class="compare-video-column__title-line">
                        <h3 class="compare-video-column__title">{getPrimaryTitle(video)}</h3>
                        <GradeBadge value={video.score} size="sm" />
                      </div>
                      {#if getSecondaryTitle(video)}
                        <p class="compare-video-column__subtitle">{getSecondaryTitle(video)}</p>
                      {/if}
                      <div class="compare-video-column__chips">
                        <span>{getContentKindLabel(video)}</span>
                        <span>{getDataQualityLabel(video)}</span>
                        {#if video.redline_has_risk || video.degraded}
                          <span data-tone="danger">{getRiskLabel(video)}</span>
                        {/if}
                      </div>
                    </header>

                    {#each metricRows as metric (metric.key)}
                      <div class={['compare-metric-cell', getDeltaClass(metric, index)].join(' ')}>
                        <div class="compare-metric-cell__value">{metric.getValue(video)}</div>
                        {#if expandedMetricKey === metric.key}
                          <div class="compare-metric-cell__expand">{metric.expandText ? metric.expandText(video) : metric.getValue(video)}</div>
                        {/if}
                      </div>
                    {/each}

                    <footer class="compare-video-column__footer ui-mono">
                      <div>
                        <span>Channel</span>
                        <strong>{video.channel || '—'}</strong>
                      </div>
                      <div>
                        <span>Report</span>
                        <strong><a class="compare-source-link" href={getReportHref(video)}>打开报告</a></strong>
                      </div>
                      <div>
                        <span>Source</span>
                        <strong>
                          {#if isHttpSource(video.source_url || video.source)}
                            <a class="compare-source-link" href={video.source_url || video.source} target="_blank" rel="noreferrer">{getSourceLabel(video.source_url || video.source)}</a>
                          {:else}
                            {video.source_url || video.source || '—'}
                          {/if}
                        </strong>
                      </div>
                    </footer>
                  </article>
                {/each}
              </div>
            </div>
          </div>
        </section>
      {/if}
    </div>
  </div>
</section>

<style>
  .compare-panel {
    border: 1px solid var(--panel-border);
    background: color-mix(in srgb, var(--surface-container-lowest) 100%, transparent);
    padding: 1rem;
  }

  .compare-shell {
    display: flex;
    flex-direction: column;
    gap: 1rem;
  }

  .compare-shell__header {
    display: flex;
    flex-wrap: wrap;
    align-items: end;
    justify-content: space-between;
    gap: 1rem;
    padding-bottom: 1rem;
    border-bottom: 1px solid var(--panel-border);
  }

  .compare-shell__title {
    margin: 0.45rem 0 0;
    font-size: 1.5rem;
    font-weight: 700;
    letter-spacing: -0.05em;
    color: var(--text-primary);
  }

  .compare-shell__description {
    margin: 0.7rem 0 0;
    max-width: 72ch;
    font-size: 0.88rem;
    line-height: 1.7;
    color: var(--text-secondary);
  }

  .compare-header__caps {
    display: flex;
    gap: 0.4rem;
    font-size: 0.68rem;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--text-muted);
  }

  .compare-header__caps span,
  .compare-token-chip,
  .compare-primary-button,
  .compare-overview-card__label,
  .compare-metric-row__detail,
  .compare-video-column__topline,
  .compare-video-column__footer,
  .compare-field__foot,
  .compare-metric-row__label,
  .compare-source-link {
    font-family: var(--font-mono);
  }

  .compare-input-shell {
    border: 1px solid var(--panel-border);
    background: color-mix(in srgb, var(--surface-container-low) 92%, transparent);
    padding: 1rem;
  }

  .compare-input-layout {
    display: grid;
    gap: 0.85rem;
  }

  .compare-field {
    display: flex;
    min-width: 0;
    flex-direction: column;
    gap: 0.45rem;
  }

  .compare-textarea {
    min-height: 7.25rem;
    width: 100%;
    resize: vertical;
    border: 1px solid var(--panel-border);
    background: color-mix(in srgb, var(--surface-container-lowest) 96%, transparent);
    color: var(--text-primary);
    padding: 0.85rem;
    font-size: 0.88rem;
    line-height: 1.7;
    outline: none;
    transition:
      border-color 180ms cubic-bezier(0.32, 0.72, 0, 1),
      background-color 180ms cubic-bezier(0.32, 0.72, 0, 1);
  }

  .compare-textarea::placeholder {
    color: var(--text-dim);
  }

  .compare-textarea:focus-visible,
  .compare-primary-button:focus-visible,
  .compare-secondary-button:focus-visible,
  .compare-history-item:focus-visible,
  .compare-sort-field select:focus-visible,
  .compare-metric-row:focus-visible,
  .compare-source-link:focus-visible {
    outline: none;
    border-color: var(--highlight-border);
    box-shadow: inset 0 0 0 1px var(--highlight-border);
  }

  .compare-field__foot {
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    gap: 0.45rem;
    font-size: 0.68rem;
    letter-spacing: 0.04em;
    color: var(--text-muted);
  }

  .compare-action-box {
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    gap: 0.75rem;
    border: 1px solid var(--panel-border);
    background: color-mix(in srgb, var(--surface-container-lowest) 96%, transparent);
    padding: 0.9rem;
  }

  .compare-action-box__text {
    margin: 0.45rem 0 0;
    font-size: 0.82rem;
    line-height: 1.7;
    color: var(--text-secondary);
  }

  .compare-action-buttons {
    display: grid;
    gap: 0.5rem;
  }

  .compare-primary-button,
  .compare-secondary-button {
    min-height: 2.5rem;
    border: 1px solid var(--highlight-border);
    background: var(--highlight-bg);
    padding: 0 0.9rem;
    font-size: 0.72rem;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--text-primary);
    transition:
      transform 180ms cubic-bezier(0.32, 0.72, 0, 1),
      border-color 180ms cubic-bezier(0.32, 0.72, 0, 1),
      background-color 180ms cubic-bezier(0.32, 0.72, 0, 1),
      opacity 180ms cubic-bezier(0.32, 0.72, 0, 1);
  }

  .compare-primary-button:hover:enabled {
    background: color-mix(in srgb, var(--highlight-bg) 80%, var(--surface-container-high) 20%);
  }

  .compare-secondary-button {
    border-color: var(--panel-border);
    background: color-mix(in srgb, var(--surface-container-lowest) 96%, transparent);
    color: var(--text-secondary);
  }

  .compare-secondary-button:hover:enabled {
    border-color: var(--highlight-border);
    color: var(--text-primary);
  }

  .compare-primary-button:active:enabled {
    transform: scale(0.98);
  }

  .compare-primary-button:disabled,
  .compare-secondary-button:disabled {
    cursor: not-allowed;
    opacity: 0.45;
  }

  .compare-token-row {
    display: flex;
    flex-wrap: wrap;
    gap: 0.4rem;
    margin-top: 0.8rem;
  }

  .compare-token-chip {
    border: 1px solid var(--panel-border);
    background: var(--panel-bg);
    padding: 0.34rem 0.5rem;
    font-size: 0.66rem;
    letter-spacing: 0.04em;
    color: var(--text-secondary);
    word-break: break-all;
  }

  .compare-history-panel {
    border: 1px solid var(--panel-border);
    background: color-mix(in srgb, var(--surface-container-low) 92%, transparent);
    padding: 1rem;
  }

  .compare-history-head {
    display: flex;
    flex-wrap: wrap;
    align-items: end;
    justify-content: space-between;
    gap: 0.75rem;
  }

  .compare-history-head h3 {
    margin: 0.35rem 0 0;
    color: var(--text-primary);
    font-size: 1rem;
    font-weight: 700;
  }

  .compare-history-list {
    display: grid;
    gap: 0.45rem;
    margin-top: 0.75rem;
  }

  .compare-history-item {
    display: grid;
    gap: 0.25rem;
    width: 100%;
    border: 1px solid var(--panel-border);
    background: color-mix(in srgb, var(--surface-container-lowest) 96%, transparent);
    padding: 0.7rem 0.8rem;
    text-align: left;
    color: var(--text-secondary);
  }

  .compare-history-item:hover {
    border-color: var(--highlight-border);
    color: var(--text-primary);
  }

  .compare-history-item__vids {
    color: var(--text-primary);
    font-size: 0.72rem;
    word-break: break-all;
  }

  .compare-history-item__meta {
    color: var(--text-muted);
    font-size: 0.72rem;
  }

  .compare-notice,
  .compare-state-shell {
    border: 1px solid var(--panel-border);
    background: color-mix(in srgb, var(--surface-container-low) 92%, transparent);
    padding: 1rem;
  }

  .compare-notice {
    display: flex;
    flex-wrap: wrap;
    gap: 0.35rem;
    font-size: 0.82rem;
    line-height: 1.6;
    color: var(--text-primary);
  }

  .compare-notice--danger,
  .compare-state-shell--danger {
    border-color: color-mix(in srgb, var(--danger) 32%, var(--panel-border) 68%);
    background: color-mix(in srgb, var(--danger) 8%, var(--surface-container-low) 92%);
  }

  .compare-result-stack {
    display: flex;
    flex-direction: column;
    gap: 1rem;
  }

  .compare-state-shell h3 {
    margin: 0;
    font-size: 1rem;
    font-weight: 700;
    letter-spacing: -0.04em;
    color: var(--text-primary);
  }

  .compare-state-shell p {
    margin: 0.5rem 0 0;
    font-size: 0.84rem;
    line-height: 1.7;
    color: var(--text-secondary);
  }

  .compare-loading-row {
    display: flex;
    align-items: start;
    gap: 0.75rem;
  }

  .compare-spinner {
    width: 1rem;
    height: 1rem;
    flex-shrink: 0;
    margin-top: 0.1rem;
    border: 2px solid var(--panel-border);
    border-top-color: var(--accent);
    border-radius: 999px;
    animation: compare-spin 0.8s linear infinite;
  }

  .compare-control-panel {
    display: grid;
    gap: 0.8rem;
    border: 1px solid var(--panel-border);
    background: color-mix(in srgb, var(--surface-container-low) 92%, transparent);
    padding: 1rem;
  }

  .compare-control-panel p {
    margin: 0.4rem 0 0;
    color: var(--text-secondary);
    font-size: 0.86rem;
    line-height: 1.7;
  }

  .compare-control-actions {
    display: flex;
    flex-wrap: wrap;
    align-items: end;
    gap: 0.6rem;
  }

  .compare-sort-field {
    display: grid;
    gap: 0.35rem;
    min-width: 12rem;
    color: var(--text-muted);
    font-size: 0.68rem;
    letter-spacing: 0.08em;
    text-transform: uppercase;
  }

  .compare-sort-field select {
    min-height: 2.5rem;
    border: 1px solid var(--panel-border);
    background: color-mix(in srgb, var(--surface-container-lowest) 96%, transparent);
    color: var(--text-primary);
    padding: 0 0.7rem;
  }

  .compare-copy-notice {
    color: var(--text-muted);
    font-family: var(--font-mono);
    font-size: 0.68rem;
    word-break: break-all;
  }

  .compare-pending-list {
    display: grid;
    gap: 0.55rem;
    margin-top: 0.75rem;
  }

  .compare-pending-item {
    display: grid;
    gap: 0.45rem;
    border: 1px solid var(--panel-border);
    background: color-mix(in srgb, var(--surface-container-lowest) 95%, transparent);
    padding: 0.75rem;
  }

  .compare-pending-item strong,
  .compare-pending-item span {
    display: block;
  }

  .compare-pending-item strong {
    color: var(--text-primary);
    font-size: 0.88rem;
  }

  .compare-pending-progress {
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    gap: 0.5rem;
    color: var(--text-muted);
    font-family: var(--font-mono);
    font-size: 0.68rem;
  }

  .compare-pending-item p {
    margin: 0;
    color: var(--text-secondary);
    font-size: 0.75rem;
    line-height: 1.6;
  }

  .compare-overview-grid {
    display: grid;
    gap: 0.45rem;
  }

  .compare-overview-card {
    border: 1px solid var(--panel-border);
    background: color-mix(in srgb, var(--surface-container-low) 92%, transparent);
    padding: 0.9rem;
  }

  .compare-overview-card__label {
    font-size: 0.64rem;
    letter-spacing: 0.12em;
    text-transform: uppercase;
    color: var(--text-muted);
  }

  .compare-overview-card__value {
    margin-top: 0.35rem;
    font-size: 1.18rem;
    font-weight: 700;
    line-height: 1;
    letter-spacing: -0.05em;
    color: var(--text-primary);
  }

  .compare-overview-card__detail {
    margin-top: 0.35rem;
    font-size: 0.75rem;
    line-height: 1.55;
    color: var(--text-muted);
    word-break: break-all;
  }

  .compare-matrix-shell {
    --compare-header-height: 9.25rem;
    --compare-row-height: 4.1rem;
    border: 1px solid var(--panel-border);
    background: color-mix(in srgb, var(--surface-container-lowest) 100%, transparent);
    overflow: hidden;
  }

  .compare-matrix-wrap {
    display: grid;
    grid-template-columns: 180px minmax(0, 1fr);
  }

  .compare-matrix-left {
    position: sticky;
    left: 0;
    z-index: 2;
    background: color-mix(in srgb, var(--surface-container-high) 92%, transparent);
    border-right: 1px solid var(--panel-border);
  }

  .compare-matrix-corner {
    display: flex;
    align-items: center;
    height: var(--compare-header-height);
    padding: 0.9rem;
    border-bottom: 1px solid var(--panel-border);
  }

  .compare-metric-row {
    display: flex;
    width: 100%;
    height: var(--compare-row-height);
    flex-direction: column;
    align-items: flex-start;
    justify-content: center;
    gap: 0.15rem;
    border: 0;
    border-bottom: 1px solid var(--panel-border);
    background: transparent;
    padding: 0.75rem 0.9rem;
    text-align: left;
    color: var(--text-secondary);
    overflow: hidden;
    transition:
      background-color 180ms cubic-bezier(0.32, 0.72, 0, 1),
      color 180ms cubic-bezier(0.32, 0.72, 0, 1),
      transform 180ms cubic-bezier(0.32, 0.72, 0, 1);
  }

  .compare-metric-row:hover {
    background: var(--panel-bg);
    color: var(--text-primary);
  }

  .compare-metric-row:active {
    transform: scale(0.98);
  }

  .compare-metric-row.is-expanded {
    background: var(--highlight-bg);
    color: var(--text-primary);
    box-shadow: inset 2px 0 0 var(--accent);
  }

  .compare-metric-row__label {
    font-size: 0.75rem;
    letter-spacing: 0.04em;
  }

  .compare-metric-row__detail {
    font-size: 0.62rem;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--text-muted);
  }

  .compare-matrix-scroll {
    overflow-x: auto;
  }

  .compare-matrix-columns {
    display: grid;
  }

  .compare-video-column {
    border-right: 1px solid var(--panel-border);
    min-width: 0;
  }

  .compare-video-column:last-child {
    border-right: 0;
  }

  .compare-video-column__header {
    height: var(--compare-header-height);
    padding: 0.9rem;
    border-bottom: 1px solid var(--panel-border);
    background: color-mix(in srgb, var(--surface-container-low) 92%, transparent);
    overflow: hidden;
  }

  .compare-video-column__topline {
    display: flex;
    flex-wrap: wrap;
    gap: 0.35rem;
    font-size: 0.64rem;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--text-muted);
  }

  .compare-video-column__title-line {
    display: flex;
    align-items: start;
    justify-content: space-between;
    gap: 0.6rem;
    margin-top: 0.55rem;
  }

  .compare-video-column__title {
    display: -webkit-box;
    margin: 0;
    overflow: hidden;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
    font-size: 1rem;
    line-height: 1.15;
    font-weight: 700;
    letter-spacing: -0.05em;
    color: var(--text-primary);
  }

  .compare-video-column__subtitle {
    display: -webkit-box;
    margin: 0.35rem 0 0;
    overflow: hidden;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 1;
    font-size: 0.72rem;
    line-height: 1.55;
    color: var(--text-dim);
  }

  .compare-video-column__chips {
    display: flex;
    flex-wrap: wrap;
    gap: 0.35rem;
    margin-top: 0.55rem;
  }

  .compare-video-column__chips span {
    border: 1px solid var(--panel-border);
    background: color-mix(in srgb, var(--surface-container-lowest) 90%, transparent);
    padding: 0.2rem 0.38rem;
    color: var(--text-muted);
    font-size: 0.62rem;
    line-height: 1;
  }

  .compare-video-column__chips span[data-tone='danger'] {
    border-color: color-mix(in srgb, var(--danger) 38%, var(--panel-border) 62%);
    color: var(--danger);
  }

  .compare-metric-cell {
    height: var(--compare-row-height);
    padding: 0.75rem 0.9rem;
    border-bottom: 1px solid var(--panel-border);
    background: color-mix(in srgb, var(--surface-container-lowest) 100%, transparent);
    overflow: hidden;
  }

  .compare-metric-cell__value {
    font-size: 0.84rem;
    line-height: 1.55;
    color: var(--text-primary);
    word-break: break-word;
  }

  .compare-metric-cell__expand {
    margin-top: 0.35rem;
    font-size: 0.72rem;
    line-height: 1.6;
    color: var(--text-muted);
  }

  .delta-positive {
    background: color-mix(in srgb, var(--accent) 7%, var(--surface-container-lowest) 93%);
    box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--accent) 18%, transparent);
  }

  .delta-negative {
    background: color-mix(in srgb, var(--danger) 7%, var(--surface-container-lowest) 93%);
    box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--danger) 18%, transparent);
  }

  .delta-neutral {
    background: color-mix(in srgb, var(--surface-container-lowest) 100%, transparent);
  }

  .compare-video-column__footer {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 0.6rem;
    padding: 0.85rem 0.9rem;
    font-size: 0.62rem;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--text-muted);
  }

  .compare-video-column__footer span,
  .compare-video-column__footer strong {
    display: block;
  }

  .compare-video-column__footer strong {
    margin-top: 0.2rem;
    font-size: 0.72rem;
    letter-spacing: 0.04em;
    text-transform: none;
    color: var(--text-primary);
    word-break: break-word;
  }

  .compare-source-link {
    text-decoration: underline;
    text-decoration-color: var(--panel-border);
    text-underline-offset: 0.2em;
    color: var(--text-primary);
  }

  @keyframes compare-spin {
    to {
      transform: rotate(360deg);
    }
  }

  @media (min-width: 900px) {
    .compare-input-layout {
      grid-template-columns: minmax(0, 1fr) 220px;
      align-items: stretch;
    }

    .compare-overview-grid {
      grid-template-columns: repeat(4, minmax(0, 1fr));
    }
  }

  @media (max-width: 899px) {
    .compare-matrix-wrap {
      grid-template-columns: 150px minmax(0, 1fr);
    }
  }

  @media (max-width: 640px) {
    .compare-panel {
      padding: 0.8rem;
    }

    .compare-matrix-wrap {
      grid-template-columns: 132px minmax(0, 1fr);
    }

    .compare-video-column__footer {
      grid-template-columns: minmax(0, 1fr);
    }
  }
</style>
