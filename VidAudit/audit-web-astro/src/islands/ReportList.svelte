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
    { value: 'rows', label: '列表', hint: '先看结论' },
    { value: 'cards', label: '卡片', hint: '挑题材与封面' },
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

  const props = $props<Props>();

  let items = $derived.by(() => props.items ?? []);

  let keyword = $state('');
  let kindFilter = $state<ReportKindFilter>('all');
  let sortKey = $state<ReportSortKey>('recent');
  let viewMode = $state<ReportViewMode>('rows');
  let rowVisibleCount = $state(ROWS_INITIAL_COUNT);
  let cardVisibleCount = $state(CARDS_INITIAL_COUNT);

  let collectionMetrics = $derived.by(() => buildReportCollectionMetrics(items));
  let filteredItems = $derived.by(() => filterReportList(items, keyword, kindFilter));
  let filteredMetrics = $derived.by(() => buildReportCollectionMetrics(filteredItems));
  let sortedItems = $derived.by(() => sortReportList(filteredItems, sortKey));
  let visibleCount = $derived.by(() => (viewMode === 'rows' ? rowVisibleCount : cardVisibleCount));
  let visibleItems = $derived.by(() => sortedItems.slice(0, visibleCount));
  let remainingCount = $derived.by(() => Math.max(sortedItems.length - visibleCount, 0));
  let activeQuery = $derived.by(() => keyword.trim());
  let hasActiveFilters = $derived.by(() => activeQuery.length > 0 || kindFilter !== 'all' || sortKey !== 'recent');
  let helperText = $derived.by(() => {
    if (sortedItems.length === 0) {
      if (hasActiveFilters) return '当前条件下没有匹配结果，可以换个关键词或重置筛选。';
      return '当前清单还没有任何可展示的报告。';
    }

    const fragments = [`共 ${collectionMetrics.total} 条`, `当前 ${sortedItems.length} 条`];

    if (activeQuery.length > 0) {
      fragments.push(`搜索“${activeQuery}”`);
    }

    if (kindFilter !== 'all') {
      fragments.push(kindFilter === 'video' ? '仅视频' : '仅文本');
    }

    fragments.push(viewMode === 'rows' ? '列表视图' : '卡片视图');

    return fragments.join(' · ');
  });
  let leadText = $derived.by(() =>
    viewMode === 'rows'
      ? '先看推荐标签和一句话结论，再决定进哪份报告细读。'
      : '先对比封面、题材和推荐标签，再挑要点开的报告。'
  );

  let summaryBadges = $derived.by(() => [
    {
      key: 'total',
      label: '总样本',
      value: String(collectionMetrics.total),
    },
    {
      key: 'filtered',
      label: '当前命中',
      value: String(filteredMetrics.total),
    },
    {
      key: 'high-score',
      label: '高分',
      value: String(filteredMetrics.highScoreCount),
    },
    {
      key: 'flagged',
      label: '预警',
      value: String(filteredMetrics.flaggedCount),
    },
  ]);

  function resetVisibleCounts() {
    rowVisibleCount = ROWS_INITIAL_COUNT;
    cardVisibleCount = CARDS_INITIAL_COUNT;
  }

  function setKeyword(nextKeyword: string) {
    keyword = nextKeyword;
    resetVisibleCounts();
  }

  function setKindFilter(nextKind: ReportKindFilter) {
    kindFilter = nextKind;
    resetVisibleCounts();
  }

  function setSort(nextSortKey: ReportSortKey) {
    sortKey = nextSortKey;
    resetVisibleCounts();
  }

  function setView(nextView: ReportViewMode) {
    viewMode = nextView;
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
  <header class="report-workbench__header">
    <div class="report-workbench__title-block">
      <div class="ui-kicker">Reading entry</div>
      <h2 class="report-workbench__title">报告列表</h2>
      <p class="report-workbench__intro">{leadText}</p>
      <p class="report-workbench__helper">{helperText}</p>
    </div>

    <div class="report-workbench__summary" aria-label="报告统计概览">
      {#each summaryBadges as badge (badge.key)}
        <div class="summary-chip">
          <span class="summary-chip__label">{badge.label}</span>
          <strong class="summary-chip__value">{badge.value}</strong>
        </div>
      {/each}
    </div>
  </header>

  <section class="report-toolbar surface-panel" aria-label="报告筛选工具栏">
    <label class="toolbar-search">
      <span class="toolbar-caption">搜索</span>
      <div class="toolbar-search__field">
        <svg class="toolbar-search__icon" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <circle cx="11" cy="11" r="7"></circle>
          <path d="m20 20-3.5-3.5"></path>
        </svg>
        <input
          class="toolbar-input"
          type="search"
          bind:value={
            () => keyword,
            (nextValue) => setKeyword(nextValue)
          }
          placeholder="搜索标题 / 频道 / VID / 受众"
          autocomplete="off"
          autocapitalize="off"
          spellcheck="false"
          aria-label="搜索报告"
        />
      </div>
    </label>

    <div class="toolbar-cluster">
      <span class="toolbar-caption">类型</span>
      <div class="toolbar-pills" role="group" aria-label="筛选报告类型">
        {#each KIND_OPTIONS as option (option.value)}
          <button
            type="button"
            class="toolbar-pill"
            data-active={kindFilter === option.value ? 'true' : undefined}
            aria-pressed={kindFilter === option.value}
            onclick={() => setKindFilter(option.value)}
          >
            {option.label}
          </button>
        {/each}
      </div>
    </div>

    <label class="toolbar-cluster toolbar-cluster--sort">
      <span class="toolbar-caption">排序</span>
      <div class="toolbar-select-wrap">
        <select
          class="toolbar-input toolbar-select"
          bind:value={
            () => sortKey,
            (nextValue) => setSort(nextValue as ReportSortKey)
          }
          aria-label="排序方式"
        >
          {#each SORT_OPTIONS as option (option.value)}
            <option value={option.value}>{option.label}</option>
          {/each}
        </select>
      </div>
    </label>

    <div class="toolbar-cluster toolbar-cluster--view">
      <span class="toolbar-caption">视图</span>
      <div class="toolbar-pills toolbar-pills--segmented" role="group" aria-label="切换报告列表视图">
        {#each VIEW_OPTIONS as option (option.value)}
          <button
            type="button"
            class="toolbar-pill toolbar-pill--view"
            data-active={viewMode === option.value ? 'true' : undefined}
            aria-pressed={viewMode === option.value}
            onclick={() => setView(option.value)}
          >
            <span class="toolbar-pill__label">{option.label}</span>
            <span class="toolbar-pill__hint">{option.hint}</span>
          </button>
        {/each}
      </div>
    </div>

    {#if hasActiveFilters}
      <button type="button" class="toolbar-reset" onclick={clearFilters}>清空筛选</button>
    {/if}
  </section>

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
            继续加载 {remainingCount} 条
          </button>
        </div>
      {/if}
    {:else}
      <div class="empty-state">
        <div class="ui-kicker">Empty result</div>
        <h3 class="empty-state__title">没有找到匹配的报告</h3>
        <p class="empty-state__description">换个关键词试试，或者清空筛选回到全部内容。</p>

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

  .report-workbench__header {
    display: grid;
    gap: 1rem;
    padding-bottom: 1rem;
  }

  .report-workbench__title {
    margin: 0.35rem 0 0;
    font-size: 1.5rem;
    font-weight: 700;
    letter-spacing: -0.05em;
    color: var(--text-primary);
  }

  .report-workbench__intro {
    margin: 0.5rem 0 0;
    max-width: 46ch;
    font-size: 0.98rem;
    line-height: 1.65;
    color: var(--text-primary);
  }

  .report-workbench__helper {
    margin: 0.35rem 0 0;
    max-width: 72ch;
    font-size: 0.9rem;
    line-height: 1.7;
    color: var(--text-secondary);
  }

  .report-workbench__summary {
    display: flex;
    flex-wrap: wrap;
    gap: 0.65rem;
  }

  .summary-chip {
    display: inline-flex;
    align-items: baseline;
    gap: 0.5rem;
    min-height: 2.4rem;
    padding: 0.55rem 0.8rem;
    border: 1px solid var(--border-subtle);
    border-radius: 999px;
    background: color-mix(in srgb, var(--surface-card) 90%, transparent);
  }

  .summary-chip__label {
    font-size: 0.72rem;
    color: var(--text-muted);
    white-space: nowrap;
  }

  .summary-chip__value {
    font-size: 0.98rem;
    font-weight: 700;
    color: var(--text-primary);
    letter-spacing: -0.03em;
  }

  .report-toolbar {
    display: grid;
    gap: 0.75rem;
    padding: 0.9rem;
  }

  .toolbar-caption {
    font-size: 0.68rem;
    font-weight: 600;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--text-muted);
  }

  .toolbar-search,
  .toolbar-cluster {
    display: flex;
    flex-direction: column;
    gap: 0.38rem;
    min-width: 0;
  }

  .toolbar-search__field,
  .toolbar-select-wrap {
    position: relative;
  }

  .toolbar-search__icon {
    position: absolute;
    left: 0.85rem;
    top: 50%;
    transform: translateY(-50%);
    color: var(--text-dim);
    pointer-events: none;
  }

  .toolbar-input,
  .toolbar-pill,
  .toolbar-reset,
  .load-more-button {
    border: 1px solid var(--border);
    border-radius: var(--radius-lg);
    background: color-mix(in srgb, var(--surface-card) 92%, transparent);
    color: var(--text-primary);
    transition:
      border-color 180ms cubic-bezier(0.32, 0.72, 0, 1),
      background-color 180ms cubic-bezier(0.32, 0.72, 0, 1),
      color 180ms cubic-bezier(0.32, 0.72, 0, 1),
      transform 180ms cubic-bezier(0.32, 0.72, 0, 1),
      box-shadow 180ms cubic-bezier(0.32, 0.72, 0, 1);
  }

  .toolbar-input {
    width: 100%;
    min-height: 2.85rem;
    padding: 0 0.95rem;
    outline: none;
  }

  .toolbar-search .toolbar-input {
    padding-left: 2.5rem;
  }

  .toolbar-input::placeholder {
    color: var(--text-dim);
  }

  .toolbar-input:focus,
  .toolbar-pill:focus-visible,
  .toolbar-reset:focus-visible,
  .load-more-button:focus-visible {
    outline: none;
    border-color: color-mix(in srgb, var(--accent) 40%, var(--border));
    box-shadow: 0 0 0 3px var(--accent-muted);
  }

  .toolbar-input:hover,
  .toolbar-pill:hover,
  .toolbar-reset:hover,
  .load-more-button:hover {
    border-color: color-mix(in srgb, var(--accent) 20%, var(--border));
    background: color-mix(in srgb, var(--surface-card-hover) 92%, transparent);
  }

  .toolbar-pill:active,
  .toolbar-reset:active,
  .load-more-button:active {
    transform: translateY(1px);
  }

  .toolbar-select {
    appearance: none;
    padding-right: 2.5rem;
  }

  .toolbar-select-wrap::after {
    content: '▾';
    position: absolute;
    right: 0.9rem;
    top: 50%;
    transform: translateY(-50%);
    color: var(--text-dim);
    pointer-events: none;
  }

  .toolbar-pills {
    display: flex;
    flex-wrap: wrap;
    gap: 0.45rem;
  }

  .toolbar-pills--segmented {
    gap: 0.5rem;
  }

  .toolbar-pill {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-height: 2.55rem;
    padding: 0 0.9rem;
    font-size: 0.82rem;
    font-weight: 500;
    white-space: nowrap;
  }

  .toolbar-pill[data-active='true'] {
    border-color: color-mix(in srgb, var(--accent) 36%, var(--border));
    background: color-mix(in srgb, var(--accent) 10%, var(--surface-card));
    color: var(--text-primary);
  }

  .toolbar-pill--view {
    flex-direction: column;
    align-items: flex-start;
    gap: 0.1rem;
    min-width: 5.6rem;
    padding: 0.55rem 0.8rem;
    text-align: left;
  }

  .toolbar-pill__label {
    font-size: 0.8rem;
    font-weight: 600;
    color: inherit;
  }

  .toolbar-pill__hint {
    font-size: 0.7rem;
    line-height: 1.3;
    color: var(--text-muted);
  }

  .toolbar-reset,
  .load-more-button {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-height: 2.75rem;
    padding: 0 1rem;
    font-size: 0.82rem;
    font-weight: 600;
  }

  .toolbar-reset {
    width: 100%;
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
    border: 1px dashed var(--border);
    border-radius: var(--radius-xl);
    background: color-mix(in srgb, var(--surface-card) 92%, transparent);
    text-align: center;
    padding: 1.5rem;
  }

  .empty-state__title {
    margin: 0;
    font-size: 1.1rem;
    font-weight: 700;
    letter-spacing: -0.04em;
    color: var(--text-primary);
  }

  .empty-state__description {
    margin: 0;
    max-width: 40ch;
    font-size: 0.9rem;
    line-height: 1.7;
    color: var(--text-secondary);
  }

  @media (min-width: 768px) {
    .report-grid {
      grid-template-columns: repeat(2, minmax(0, 1fr));
    }
  }

  @media (min-width: 900px) {
    .report-toolbar {
      grid-template-columns: minmax(0, 1.5fr) auto 210px auto;
      align-items: end;
    }

    .toolbar-reset {
      width: auto;
      align-self: end;
    }
  }

  @media (min-width: 1200px) {
    .report-workbench__header {
      grid-template-columns: minmax(0, 1fr) auto;
      align-items: end;
    }
  }

  @media (min-width: 1280px) {
    .report-grid {
      grid-template-columns: repeat(3, minmax(0, 1fr));
    }
  }
</style>
