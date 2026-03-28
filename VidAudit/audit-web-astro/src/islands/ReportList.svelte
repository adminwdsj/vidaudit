<script lang="ts">
  import { buildReportCollectionMetrics, filterReportList, sortReportList } from '../lib/report-list';
  import type { ReportKindFilter, ReportListItem, ReportSortKey, ReportViewMode } from '../lib/report-types';
  import ReportCard from './ReportCardSvelte.svelte';
  import ReportRow from './ReportRowSvelte.svelte';

  interface Props {
    items: ReportListItem[];
  }

  const ROWS_INITIAL_COUNT = 12;
  const ROWS_STEP = 12;
  const CARDS_INITIAL_COUNT = 6;
  const CARDS_STEP = 6;

  const VIEW_OPTIONS: Array<{ value: ReportViewMode; label: string; hint: string }> = [
    { value: 'rows', label: '列表', hint: '高密度扫读' },
    { value: 'cards', label: '卡片', hint: '适合对比' },
  ];

  const KIND_OPTIONS: Array<{ value: ReportKindFilter; label: string }> = [
    { value: 'all', label: '全部' },
    { value: 'video', label: '视频' },
    { value: 'text', label: '文本' },
  ];

  const SORT_OPTIONS: Array<{ value: ReportSortKey; label: string }> = [
    { value: 'recent', label: '最新' },
    { value: 'score', label: '评分' },
    { value: 'views', label: '播放量' },
    { value: 'daily_views', label: '日均播放' },
    { value: 'duration', label: '时长' },
  ];

  let { items }: Props = $props();

  let keyword = $state('');
  let kindFilter = $state<ReportKindFilter>('all');
  let sortKey = $state<ReportSortKey>('recent');
  let viewMode = $state<ReportViewMode>('rows');
  let rowVisibleCount = $state(ROWS_INITIAL_COUNT);
  let cardVisibleCount = $state(CARDS_INITIAL_COUNT);

  let collectionMetrics = $derived(buildReportCollectionMetrics(items));
  let filteredItems = $derived(filterReportList(items, keyword, kindFilter));
  let filteredMetrics = $derived(buildReportCollectionMetrics(filteredItems));
  let sortedItems = $derived(sortReportList(filteredItems, sortKey));
  let visibleCount = $derived(viewMode === 'rows' ? rowVisibleCount : cardVisibleCount);
  let visibleItems = $derived(sortedItems.slice(0, visibleCount));
  let remainingCount = $derived(Math.max(sortedItems.length - visibleCount, 0));
  let activeQuery = $derived(keyword.trim());
  let hasActiveFilters = $derived(activeQuery.length > 0 || kindFilter !== 'all' || sortKey !== 'recent');
  let helperText = $derived.by(() => {
    if (sortedItems.length === 0) {
      if (hasActiveFilters) return '当前条件下没有匹配结果，可以调整关键词、筛选或排序。';
      return '当前清单还没有任何可展示的报告。';
    }

    const fragments = [`共 ${collectionMetrics.total} 条报告`, `当前命中 ${sortedItems.length} 条`];

    if (activeQuery.length > 0) {
      fragments.push(`关键词：${activeQuery}`);
    }

    if (kindFilter !== 'all') {
      fragments.push(`类型：${kindFilter === 'video' ? '视频' : '文本'}`);
    }

    const viewLabel = viewMode === 'rows' ? '列表' : '卡片';
    fragments.push(`视图：${viewLabel}`);

    return fragments.join(' · ');
  });

  let toolbarStats = $derived([
    {
      key: 'total',
      label: '样本总数',
      value: String(collectionMetrics.total),
      detail: `视频 ${collectionMetrics.videoCount} / 文本 ${collectionMetrics.textCount}`,
    },
    {
      key: 'filtered',
      label: '当前命中',
      value: String(filteredMetrics.total),
      detail: activeQuery.length > 0 ? `关键词 ${activeQuery}` : '无关键词过滤',
    },
    {
      key: 'high-score',
      label: '高分样本',
      value: String(filteredMetrics.highScoreCount),
      detail: '评分高于当前基准线',
    },
    {
      key: 'flagged',
      label: '预警样本',
      value: String(filteredMetrics.flaggedCount),
      detail: '风险中高，适合先排查',
    },
  ]);

  function resetVisibleCounts() {
    rowVisibleCount = ROWS_INITIAL_COUNT;
    cardVisibleCount = CARDS_INITIAL_COUNT;
  }

  function handleViewChange(nextView: ReportViewMode) {
    viewMode = nextView;
    resetVisibleCounts();
  }

  function handleSearchInput(event: Event) {
    keyword = (event.currentTarget as HTMLInputElement).value;
    resetVisibleCounts();
  }

  function handleKindChange(nextKind: ReportKindFilter) {
    kindFilter = nextKind;
    resetVisibleCounts();
  }

  function handleSortChange(event: Event) {
    sortKey = (event.currentTarget as HTMLSelectElement).value as ReportSortKey;
    resetVisibleCounts();
  }

  function handleLoadMore() {
    if (viewMode === 'rows') {
      rowVisibleCount += ROWS_STEP;
      return;
    }

    cardVisibleCount += CARDS_STEP;
  }

  function clearFilters() {
    keyword = '';
    kindFilter = 'all';
    sortKey = 'recent';
    resetVisibleCounts();
  }
</script>

<section class="report-workbench">
  <div class="report-workbench__top">
    <div class="report-workbench__intro">
      <div class="ui-kicker">Interactive Archive</div>
      <h2 class="report-workbench__title">交互式报告列表</h2>
      <p class="report-workbench__helper">{helperText}</p>

      <div class="report-workbench__stats">
        {#each toolbarStats as stat (stat.key)}
          <div class="report-stat-box">
            <div class="report-stat-box__label">{stat.label}</div>
            <div class="report-stat-box__value">{stat.value}</div>
            <div class="report-stat-box__detail">{stat.detail}</div>
          </div>
        {/each}
      </div>
    </div>

    <div class="report-workbench__view-switch">
      <div class="ui-label">视图切换</div>
      <div class="segmented-control" role="group" aria-label="切换报告列表视图">
        {#each VIEW_OPTIONS as option (option.value)}
          <button
            type="button"
            class="segmented-button"
            data-active={viewMode === option.value ? 'true' : undefined}
            aria-pressed={viewMode === option.value}
            onclick={() => handleViewChange(option.value)}
          >
            <span class="segmented-button__label">{option.label}</span>
            <span class="segmented-button__hint">{option.hint}</span>
          </button>
        {/each}
      </div>
    </div>
  </div>

  <div class="report-workbench__controls">
    <label class="control-block control-block--search">
      <span class="ui-label">搜索</span>
      <input
        class="control-input"
        type="search"
        value={keyword}
        placeholder="搜索标题 / 频道 / VID / 受众"
        autocomplete="off"
        autocapitalize="off"
        spellcheck="false"
        oninput={handleSearchInput}
      />
    </label>

    <div class="control-block">
      <span class="ui-label">类型筛选</span>
      <div class="choice-row" role="group" aria-label="筛选报告类型">
        {#each KIND_OPTIONS as option (option.value)}
          <button
            type="button"
            class="choice-button"
            data-active={kindFilter === option.value ? 'true' : undefined}
            aria-pressed={kindFilter === option.value}
            onclick={() => handleKindChange(option.value)}
          >
            {option.label}
          </button>
        {/each}
      </div>
    </div>

    <label class="control-block control-block--sort">
      <span class="ui-label">排序</span>
      <select class="control-input control-select" onchange={handleSortChange}>
        {#each SORT_OPTIONS as option (option.value)}
          <option value={option.value} selected={sortKey === option.value}>{option.label}</option>
        {/each}
      </select>
    </label>
  </div>

  <div class="report-workbench__content">
    {#if sortedItems.length > 0}
      {#if viewMode === 'rows'}
        <div class="report-rows">
          {#each visibleItems as item, index (item.vid)}
            <ReportRow item={item} index={index} />
          {/each}
        </div>
      {:else}
        <div class="report-grid">
          {#each visibleItems as item (item.vid)}
            <ReportCard item={item} />
          {/each}
        </div>
      {/if}

      {#if remainingCount > 0}
        <div class="report-workbench__footer">
          <button type="button" class="load-more-button" onclick={handleLoadMore}>
            加载更多（剩余 {remainingCount} 条）
          </button>
        </div>
      {/if}
    {:else}
      <div class="empty-state">
        <div class="ui-kicker">Empty Result</div>
        <h3 class="empty-state__title">没有找到匹配的报告</h3>
        <p class="empty-state__description">可以试试缩短关键词，或者把类型切回“全部”、排序切回“最新”。</p>

        {#if hasActiveFilters}
          <button type="button" class="load-more-button" onclick={clearFilters}>恢复默认筛选</button>
        {/if}
      </div>
    {/if}
  </div>
</section>

<style>
  .report-workbench {
    padding: 0;
  }

  .report-workbench__top {
    display: grid;
    gap: 1rem;
    padding-bottom: 1rem;
    border-bottom: 1px solid var(--border, #27272a);
  }

  .report-workbench__title {
    margin: 0.45rem 0 0;
    font-size: 1.45rem;
    font-weight: 700;
    letter-spacing: -0.05em;
    color: var(--text-primary);
  }

  .report-workbench__helper {
    margin: 0.65rem 0 0;
    max-width: 72ch;
    font-size: 0.88rem;
    line-height: 1.7;
    color: var(--text-secondary);
  }

  .report-workbench__stats {
    display: grid;
    gap: 0.35rem;
    margin-top: 1rem;
  }

  .report-stat-box {
    border: 1px solid var(--border, #27272a);
    background: rgba(24, 24, 27, 0.5);
    padding: 0.8rem 0.9rem;
  }

  .report-stat-box__label,
  .report-stat-box__detail,
  .control-input,
  .choice-button,
  .load-more-button,
  .segmented-button__hint {
    font-family: var(--font-mono);
  }

  .report-stat-box__label {
    font-size: 0.64rem;
    letter-spacing: 0.12em;
    text-transform: uppercase;
    color: var(--text-muted);
  }

  .report-stat-box__value {
    margin-top: 0.28rem;
    font-size: 1.2rem;
    font-weight: 700;
    line-height: 1;
    letter-spacing: -0.05em;
    color: var(--text-primary);
  }

  .report-stat-box__detail {
    margin-top: 0.28rem;
    font-size: 0.7rem;
    line-height: 1.55;
    color: var(--text-muted);
  }

  .report-workbench__view-switch {
    display: flex;
    flex-direction: column;
    gap: 0.45rem;
  }

  .segmented-control {
    display: inline-flex;
    flex-wrap: wrap;
    gap: 0.25rem;
    border: 1px solid var(--border, #27272a);
    background: rgba(24, 24, 27, 0.3);
    padding: 0.2rem;
  }

  .segmented-button {
    min-width: 7rem;
    border: 0;
    background: transparent;
    padding: 0.55rem 0.7rem;
    text-align: left;
    color: var(--text-secondary);
    transition:
      background-color 180ms cubic-bezier(0.32, 0.72, 0, 1),
      color 180ms cubic-bezier(0.32, 0.72, 0, 1),
      transform 180ms cubic-bezier(0.32, 0.72, 0, 1);
  }

  .segmented-button:hover,
  .choice-button:hover,
  .load-more-button:hover {
    background: rgba(39, 39, 42, 0.5);
    color: var(--text-primary);
  }

  .segmented-button:active,
  .choice-button:active,
  .load-more-button:active {
    transform: scale(0.98);
  }

  .segmented-button[data-active='true'] {
    background: rgba(59, 130, 246, 0.1);
    color: var(--text-primary);
    box-shadow: inset 0 0 0 1px rgba(59, 130, 246, 0.3);
  }

  .segmented-button__label {
    display: block;
    font-family: var(--font-label);
    font-size: 0.7rem;
    font-weight: 500;
    letter-spacing: 0.12em;
    text-transform: uppercase;
  }

  .segmented-button__hint {
    display: block;
    margin-top: 0.18rem;
    font-size: 0.62rem;
    line-height: 1.4;
    color: var(--text-muted);
  }

  .report-workbench__controls {
    display: grid;
    gap: 0.75rem;
    margin-top: 1rem;
    padding-bottom: 1rem;
    border-bottom: 1px solid var(--border, #27272a);
  }

  .control-block {
    display: flex;
    flex-direction: column;
    gap: 0.45rem;
  }

  .control-input {
    min-height: 2.75rem;
    width: 100%;
    border: 1px solid var(--border, #27272a);
    background: rgba(24, 24, 27, 0.5);
    color: var(--text-primary);
    padding: 0 0.8rem;
    outline: none;
    transition:
      border-color 180ms cubic-bezier(0.32, 0.72, 0, 1),
      background-color 180ms cubic-bezier(0.32, 0.72, 0, 1),
      color 180ms cubic-bezier(0.32, 0.72, 0, 1);
  }

  .control-input::placeholder {
    color: var(--text-dim);
  }

  .control-input:focus,
  .choice-button:focus-visible,
  .segmented-button:focus-visible,
  .load-more-button:focus-visible {
    outline: none;
    border-color: rgba(59, 130, 246, 0.3);
    box-shadow: inset 0 0 0 1px rgba(59, 130, 246, 0.3);
  }

  .control-select {
    appearance: none;
  }

  .choice-row {
    display: flex;
    flex-wrap: wrap;
    gap: 0.35rem;
  }

  .choice-button,
  .load-more-button {
    min-height: 2.5rem;
    border: 1px solid var(--border, #27272a);
    background: rgba(24, 24, 27, 0.5);
    padding: 0 0.85rem;
    font-size: 0.72rem;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--text-secondary);
    transition:
      border-color 180ms cubic-bezier(0.32, 0.72, 0, 1),
      background-color 180ms cubic-bezier(0.32, 0.72, 0, 1),
      color 180ms cubic-bezier(0.32, 0.72, 0, 1),
      transform 180ms cubic-bezier(0.32, 0.72, 0, 1);
  }

  .choice-button[data-active='true'] {
    border-color: rgba(59, 130, 246, 0.3);
    background: rgba(59, 130, 246, 0.1);
    color: var(--text-primary);
  }

  .report-workbench__content {
    margin-top: 1rem;
  }

  .report-rows {
    display: flex;
    flex-direction: column;
    gap: 0.5rem;
  }

  .report-grid {
    display: grid;
    grid-template-columns: 1fr;
    gap: 1rem;
  }

  .report-workbench__footer {
    display: flex;
    justify-content: center;
    margin-top: 1rem;
  }

  .empty-state {
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 0.6rem;
    min-height: 16rem;
    border: 1px dashed var(--border, #27272a);
    background: rgba(24, 24, 27, 0.5);
    text-align: center;
    padding: 1.5rem;
  }

  .empty-state__title {
    margin: 0;
    font-size: 1.12rem;
    font-weight: 700;
    letter-spacing: -0.05em;
    color: var(--text-primary);
  }

  .empty-state__description {
    margin: 0;
    max-width: 40ch;
    font-size: 0.88rem;
    line-height: 1.7;
    color: var(--text-secondary);
  }

  @media (min-width: 900px) {
    .report-workbench__controls {
      grid-template-columns: minmax(0, 1fr) auto 220px;
      align-items: end;
    }
  }

  @media (min-width: 1200px) {
    .report-workbench__top {
      grid-template-columns: minmax(0, 1.45fr) auto;
      align-items: end;
    }

    .report-workbench__stats {
      grid-template-columns: repeat(4, minmax(0, 1fr));
    }
  }

  @media (min-width: 768px) {
    .report-grid {
      grid-template-columns: repeat(2, minmax(0, 1fr));
    }
  }

  @media (min-width: 1280px) {
    .report-grid {
      grid-template-columns: repeat(3, minmax(0, 1fr));
    }
  }
</style>
