<script lang="ts">
  import { onMount } from 'svelte';
  import { fetchCompare } from '../lib/api';
  import { formatCompactCount, formatDurationShort } from '../lib/format';
  import { compareHref } from '../lib/paths';
  import type { CompareVideo } from '../lib/report-types';
  import GradeBadge from './GradeBadgeSvelte.svelte';

  const MIN_VIDS = 2;
  const MAX_VIDS = 5;

  type MetricRow = {
    key: string;
    label: string;
    detail: string;
    getValue: (video: CompareVideo) => string;
    getNumeric?: (video: CompareVideo) => number | null;
    expandText?: (video: CompareVideo) => string;
  };

  let inputText = $state('');
  let loading = $state(false);
  let requestError = $state('');
  let videos = $state.raw<CompareVideo[]>([]);
  let comparedVids = $state.raw<string[]>([]);
  let expandedMetricKey = $state('');

  let requestSerial = 0;

  function parseVids(source: string): string[] {
    const chunks = source
      .split(/[\s,，]+/)
      .map((item) => item.trim())
      .filter(Boolean);

    return Array.from(new Set(chunks));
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

  async function runCompare(vids: string[], shouldSyncUrl = true) {
    if (vids.length < MIN_VIDS || vids.length > MAX_VIDS) {
      return;
    }

    const serial = ++requestSerial;
    comparedVids = [...vids];
    requestError = '';
    videos = [];
    loading = true;
    expandedMetricKey = '';

    if (shouldSyncUrl) {
      updateUrl(vids);
    }

    try {
      const payload = await fetchCompare(vids);
      if (serial !== requestSerial) return;
      videos = Array.isArray(payload.videos) ? payload.videos : [];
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

    const nextVids = parseVids(new URLSearchParams(window.location.search).get('vids') ?? '');
    inputText = nextVids.join('\n');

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

  function handleWindowPopState() {
    syncFromUrl(true);
  }

  function getDeltaClass(metric: MetricRow, currentIndex: number): string {
    if (!metric.getNumeric || videos.length <= 1) return 'delta-neutral';

    const numbers = videos.map((video) => metric.getNumeric?.(video)).filter((value): value is number => value !== null && Number.isFinite(value));
    if (numbers.length <= 1) return 'delta-neutral';

    const current = metric.getNumeric(videos[currentIndex]);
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
      expandText: (video) => `时长 ${formatDurationShort(video.duration)} / 来源 ${getSourceLabel(video.source)}`,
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
  let inputError = $derived.by(() => {
    if (normalizedVids.length === 0) return '';
    if (normalizedVids.length < MIN_VIDS) return `至少输入 ${MIN_VIDS} 个样本 ID（VID）才能开始对比。`;
    if (normalizedVids.length > MAX_VIDS) return `最多只支持 ${MAX_VIDS} 个样本 ID（VID），请删掉多余项。`;
    return '';
  });
  let inputHint = $derived.by(() => {
    if (normalizedVids.length === 0) {
      return `请先输入 ${MIN_VIDS} 到 ${MAX_VIDS} 个样本 ID（VID），支持逗号、空格、换行分隔。`;
    }

    return `当前识别到 ${normalizedVids.length} 个样本 ID（VID）。至少 ${MIN_VIDS} 个，最多 ${MAX_VIDS} 个。`;
  });
  let canSubmit = $derived(!loading && normalizedVids.length >= MIN_VIDS && normalizedVids.length <= MAX_VIDS);
  let highestScoreVideo = $derived(pickVideoByMetric(videos, getComparableScore, 'max'));
  let lowestScoreVideo = $derived(pickVideoByMetric(videos, getComparableScore, 'min'));
  let highestViewVideo = $derived(
    pickVideoByMetric(videos, (video) => (Number.isFinite(video.view_count) ? Number(video.view_count) : null), 'max'),
  );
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
      key: 'highest-views',
      label: '最高播放',
      value: highestViewVideo ? formatCompactCount(highestViewVideo.view_count) : '—',
      detail: highestViewVideo ? highestViewVideo.vid : '没有播放量数据',
    },
  ]);

  onMount(() => {
    syncFromUrl(true);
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
            placeholder="示例：\nabc123, def456\nghi789"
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
          <button class="compare-primary-button" type="submit" disabled={!canSubmit}>
            {loading ? '对比中…' : '开始对比'}
          </button>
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

      {#if !loading && !requestError && comparedVids.length > 0 && videos.length === 0}
        <section class="compare-state-shell">
          <h3>接口已经返回，但没有可展示的结果</h3>
          <p>请检查这些样本 ID（VID）是否存在报告产物，或者稍后重试一次。</p>
        </section>
      {/if}

      {#if videos.length > 0}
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
              <div class="compare-matrix-columns" style={`grid-template-columns: repeat(${videos.length}, minmax(260px, 1fr));`}>
                {#each videos as video, index (video.vid)}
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
                        <span>Source</span>
                        <strong>
                          {#if isHttpSource(video.source)}
                            <a class="compare-source-link" href={video.source} target="_blank" rel="noreferrer">{getSourceLabel(video.source)}</a>
                          {:else}
                            {video.source || '—'}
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

  .compare-primary-button {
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

  .compare-primary-button:active:enabled {
    transform: scale(0.98);
  }

  .compare-primary-button:disabled {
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
    min-height: 7.75rem;
    padding: 0.9rem;
    border-bottom: 1px solid var(--panel-border);
  }

  .compare-metric-row {
    display: flex;
    width: 100%;
    flex-direction: column;
    align-items: flex-start;
    justify-content: center;
    gap: 0.15rem;
    min-height: 4.1rem;
    border: 0;
    border-bottom: 1px solid var(--panel-border);
    background: transparent;
    padding: 0.75rem 0.9rem;
    text-align: left;
    color: var(--text-secondary);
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
    min-height: 7.75rem;
    padding: 0.9rem;
    border-bottom: 1px solid var(--panel-border);
    background: color-mix(in srgb, var(--surface-container-low) 92%, transparent);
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
    margin: 0;
    font-size: 1rem;
    line-height: 1.15;
    font-weight: 700;
    letter-spacing: -0.05em;
    color: var(--text-primary);
  }

  .compare-video-column__subtitle {
    margin: 0.35rem 0 0;
    font-size: 0.72rem;
    line-height: 1.55;
    color: var(--text-dim);
  }

  .compare-metric-cell {
    min-height: 4.1rem;
    padding: 0.75rem 0.9rem;
    border-bottom: 1px solid var(--panel-border);
    background: color-mix(in srgb, var(--surface-container-lowest) 100%, transparent);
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
    grid-template-columns: repeat(2, minmax(0, 1fr));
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
