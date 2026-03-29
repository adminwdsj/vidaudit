<script lang="ts">
  import { onMount } from 'svelte';
  import {
    buildCategoryOptions,
    buildReportCollectionMetrics,
    filterReportList,
    getContentCategoryLabel,
    getContentCategoryTone,
    getEntryFamilyLabel,
    sortReportList,
  } from '../lib/report-list';
  import type { ReportKindFilter, ReportListItem, ReportSortKey, ReportViewMode } from '../lib/report-types';
  import { readFeedUiState, persistFeedUiState } from '../lib/feed-state.svelte.ts';
  import { bootstrapTaskFeed, getRunningTaskCount, getTaskFeedItems, insertOptimisticTask, taskFeed } from '../lib/task-feed.svelte.ts';
  import {
    batchRerunReports,
    batchTrashReports,
    deleteReport,
    deleteTrashReportForever,
    listTrashReports,
    rerunReport,
    restoreReport,
  } from '../lib/api';
  import ReportCard from './ReportCardSvelte.svelte';
  import ReportRow from './ReportRowSvelte.svelte';
  import TaskFeedCard from './TaskFeedCard.svelte';

  interface Props {
    items: ReportListItem[];
  }

  interface TrashItem {
    vid: string;
    trashed_at?: string;
    file_count?: number;
    files?: string[];
  }

  const ROWS_INITIAL_COUNT = 12;
  const ROWS_STEP = 12;
  const CARDS_INITIAL_COUNT = 6;
  const CARDS_STEP = 6;

  const VIEW_OPTIONS: Array<{ value: ReportViewMode; label: string; hint: string }> = [
    { value: 'rows', label: '列表', hint: '高密度扫读' },
    { value: 'cards', label: '卡片', hint: '适合混排' },
  ];

  const KIND_OPTIONS: Array<{ value: ReportKindFilter; label: string; hint: string }> = [
    { value: 'all', label: '全部', hint: '任务 + 报告' },
    { value: 'task', label: '任务', hint: '看队列状态' },
    { value: 'report', label: '报告', hint: '只看产出' },
    { value: 'video', label: '视频', hint: '聚焦视频源' },
    { value: 'text', label: '文本', hint: '聚焦文本源' },
  ];

  const SORT_OPTIONS: Array<{ value: ReportSortKey; label: string }> = [
    { value: 'recent', label: '最新' },
    { value: 'score', label: '评分' },
    { value: 'views', label: '播放量' },
    { value: 'daily_views', label: '日均播放' },
    { value: 'duration', label: '时长' },
  ];

  let { items }: Props = $props();

  const persistedUiState = readFeedUiState();
  let keyword = $state(persistedUiState.keyword);
  let kindFilter = $state<ReportKindFilter>(persistedUiState.kindFilter);
  let categoryFilter = $state(persistedUiState.categoryFilter);
  let sortKey = $state<ReportSortKey>(persistedUiState.sortKey);
  let viewMode = $state<ReportViewMode>(persistedUiState.viewMode);
  let rowVisibleCount = $state(ROWS_INITIAL_COUNT);
  let cardVisibleCount = $state(CARDS_INITIAL_COUNT);
  let selectedVids = $state.raw<string[]>([]);
  let actionNotice = $state('');
  let actionNoticeTone = $state<'neutral' | 'success' | 'danger'>('neutral');
  let actionBusy = $state(false);
  let localItems = $state.raw<ReportListItem[]>(items);
  let trashItems = $state.raw<TrashItem[]>([]);
  let trashVisible = $state(false);
  let trashLoading = $state(false);

  onMount(() => {
    void bootstrapTaskFeed();
  });

  function persistUiState() {
    persistFeedUiState({
      keyword,
      kindFilter,
      categoryFilter,
      sortKey,
      viewMode,
    });
  }

  let taskItems = $derived(getTaskFeedItems());
  let mergedItems = $derived([...taskItems, ...localItems]);
  let collectionMetrics = $derived(buildReportCollectionMetrics(mergedItems));
  let categoryOptions = $derived(buildCategoryOptions(mergedItems));
  let filteredItems = $derived(filterReportList(mergedItems, keyword, kindFilter, categoryFilter));
  let filteredMetrics = $derived(buildReportCollectionMetrics(filteredItems));
  let sortedItems = $derived(sortReportList(filteredItems, sortKey));
  let visibleCount = $derived(viewMode === 'rows' ? rowVisibleCount : cardVisibleCount);
  let visibleItems = $derived(sortedItems.slice(0, visibleCount));
  let remainingCount = $derived(Math.max(sortedItems.length - visibleCount, 0));
  let activeQuery = $derived(keyword.trim());
  let runningTaskCount = $derived(getRunningTaskCount());
  let hasActiveFilters = $derived(activeQuery.length > 0 || kindFilter !== 'all' || categoryFilter !== 'all' || sortKey !== 'recent');
  let selectedCount = $derived(selectedVids.length);

  let helperText = $derived.by(() => {
    if (sortedItems.length === 0) {
      if (hasActiveFilters) return '当前条件下没有命中内容，可以调宽关键词或切回全部。';
      if (taskFeed.loading) return '正在同步任务和报告清单，请稍等。';
      return '当前首页还没有可展示的任务或报告。';
    }

    const fragments = [`共 ${collectionMetrics.total} 条内容`, `当前命中 ${sortedItems.length} 条`];

    if (taskFeed.streamState === 'live') {
      fragments.push(`实时任务 ${collectionMetrics.taskCount} 条`);
    }

    if (runningTaskCount > 0) {
      fragments.push(`进行中 ${runningTaskCount} 条`);
    }

    if (activeQuery.length > 0) {
      fragments.push(`关键词：${activeQuery}`);
    }

    if (categoryFilter !== 'all') {
      fragments.push(`分类：${getContentCategoryLabel(categoryFilter)}`);
    }

    fragments.push(`视图：${viewMode === 'rows' ? '列表' : '卡片'}`);

    return fragments.join(' · ');
  });

  let toolbarStats = $derived([
    {
      key: 'total',
      label: '主列表总数',
      value: String(collectionMetrics.total),
      detail: `任务 ${collectionMetrics.taskCount} / 报告 ${collectionMetrics.reportCount}`,
    },
    {
      key: 'running',
      label: '进行中任务',
      value: String(runningTaskCount),
      detail: taskFeed.streamState === 'live' ? '刷新后也会保留' : '正在建立实时连接',
    },
    {
      key: 'filtered',
      label: '当前命中',
      value: String(filteredMetrics.total),
      detail: activeQuery.length > 0 ? `关键词 ${activeQuery}` : '无关键词过滤',
    },
    {
      key: 'high-score',
      label: '高分报告',
      value: String(filteredMetrics.highScoreCount),
      detail: '评分高于当前基准线',
    },
  ]);

  function resetVisibleCounts() {
    rowVisibleCount = ROWS_INITIAL_COUNT;
    cardVisibleCount = CARDS_INITIAL_COUNT;
  }

  function handleViewChange(nextView: ReportViewMode) {
    viewMode = nextView;
    resetVisibleCounts();
    persistUiState();
  }

  function handleSearchInput(event: Event) {
    keyword = (event.currentTarget as HTMLInputElement).value;
    resetVisibleCounts();
    persistUiState();
  }

  function handleKindChange(nextKind: ReportKindFilter) {
    kindFilter = nextKind;
    resetVisibleCounts();
    persistUiState();
  }

  function handleCategoryChange(event: Event) {
    categoryFilter = (event.currentTarget as HTMLSelectElement).value;
    resetVisibleCounts();
    persistUiState();
  }

  function handleSortChange(event: Event) {
    sortKey = (event.currentTarget as HTMLSelectElement).value as ReportSortKey;
    resetVisibleCounts();
    persistUiState();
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
    categoryFilter = 'all';
    sortKey = 'recent';
    resetVisibleCounts();
    persistUiState();
  }

  function toggleSelectedVid(vid: string, nextState?: boolean) {
    const exists = selectedVids.includes(vid);
    const shouldSelect = nextState ?? !exists;
    if (shouldSelect && !exists) {
      selectedVids = [...selectedVids, vid];
      return;
    }
    if (!shouldSelect && exists) {
      selectedVids = selectedVids.filter((item) => item !== vid);
    }
  }

  function clearSelection() {
    selectedVids = [];
  }

  async function loadTrashItems() {
    trashLoading = true;
    try {
      const response = await listTrashReports();
      trashItems = (response.items || []) as TrashItem[];
    } catch (error) {
      actionNotice = error instanceof Error ? error.message : '回收站加载失败，请稍后再试。';
      actionNoticeTone = 'danger';
    } finally {
      trashLoading = false;
    }
  }

  async function toggleTrashVisible() {
    trashVisible = !trashVisible;
    if (trashVisible) {
      await loadTrashItems();
    }
  }

  function removeLocalReports(vids: string[]) {
    localItems = localItems.filter((item) => !vids.includes(item.vid));
  }

  async function handleDeleteReport(vid: string) {
    const confirmed = window.confirm(`确定把 ${vid} 放入回收站吗？之后还能恢复。`);
    if (!confirmed) return;

    actionBusy = true;
    try {
      await deleteReport(vid);
      removeLocalReports([vid]);
      selectedVids = selectedVids.filter((item) => item !== vid);
      actionNotice = `已移入回收站：${vid}`;
      actionNoticeTone = 'success';
    } catch (error) {
      actionNotice = error instanceof Error ? error.message : '删除失败，请稍后再试。';
      actionNoticeTone = 'danger';
    } finally {
      actionBusy = false;
    }
  }

  async function handleRerunReport(vid: string) {
    actionBusy = true;
    try {
      const response = await rerunReport(vid);
      insertOptimisticTask(response.task);
      actionNotice = `已重新发起分析：${vid}`;
      actionNoticeTone = 'success';
    } catch (error) {
      actionNotice = error instanceof Error ? error.message : '重跑失败，请稍后再试。';
      actionNoticeTone = 'danger';
    } finally {
      actionBusy = false;
    }
  }

  async function handleBatchTrash() {
    if (selectedVids.length === 0) return;
    const confirmed = window.confirm(`确定把选中的 ${selectedVids.length} 条报告放入回收站吗？`);
    if (!confirmed) return;

    actionBusy = true;
    try {
      await batchTrashReports(selectedVids);
      removeLocalReports(selectedVids);
      actionNotice = `已批量移入回收站：${selectedVids.length} 条`;
      actionNoticeTone = 'success';
      clearSelection();
    } catch (error) {
      actionNotice = error instanceof Error ? error.message : '批量删除失败，请稍后再试。';
      actionNoticeTone = 'danger';
    } finally {
      actionBusy = false;
    }
  }

  async function handleBatchRerun() {
    if (selectedVids.length === 0) return;
    actionBusy = true;
    try {
      const response = await batchRerunReports(selectedVids);
      for (const task of response.tasks || []) {
        insertOptimisticTask(task);
      }
      actionNotice = `已批量重跑：${selectedVids.length} 条`;
      actionNoticeTone = 'success';
      clearSelection();
    } catch (error) {
      actionNotice = error instanceof Error ? error.message : '批量重跑失败，请稍后再试。';
      actionNoticeTone = 'danger';
    } finally {
      actionBusy = false;
    }
  }

  async function handleRestoreReport(vid: string) {
    actionBusy = true;
    try {
      await restoreReport(vid);
      trashItems = trashItems.filter((item) => item.vid !== vid);
      actionNotice = `已恢复报告：${vid}`;
      actionNoticeTone = 'success';
    } catch (error) {
      actionNotice = error instanceof Error ? error.message : '恢复失败，请稍后再试。';
      actionNoticeTone = 'danger';
    } finally {
      actionBusy = false;
    }
  }

  async function handleDeleteTrashForever(vid: string) {
    const confirmed = window.confirm(`确定永久删除 ${vid} 吗？此操作不可恢复。`);
    if (!confirmed) return;

    actionBusy = true;
    try {
      await deleteTrashReportForever(vid);
      trashItems = trashItems.filter((item) => item.vid !== vid);
      actionNotice = `已永久删除：${vid}`;
      actionNoticeTone = 'success';
    } catch (error) {
      actionNotice = error instanceof Error ? error.message : '永久删除失败，请稍后再试。';
      actionNoticeTone = 'danger';
    } finally {
      actionBusy = false;
    }
  }
</script>

<section class="report-workbench">
  <div class="report-workbench__hero surface-panel-strong">
    <div class="report-workbench__top">
      <div class="report-workbench__intro">
        <div class="ui-kicker">Hybrid Home Feed</div>
        <h2 class="report-workbench__title">任务与报告共用一个主列表</h2>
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

      <div class="report-workbench__signal-card">
        <div class="report-workbench__signal-head">
          <span class="ui-label">任务信号</span>
          <span class="report-workbench__live-chip" data-state={taskFeed.streamState}>
            {taskFeed.streamState === 'live' ? '实时在线' : taskFeed.streamState === 'reconnecting' ? '重连中' : taskFeed.streamState === 'connecting' ? '连接中' : '未启动'}
          </span>
        </div>

        <div class="report-workbench__signal-grid">
          <div>
            <div class="report-workbench__signal-value">{collectionMetrics.taskCount}</div>
            <div class="report-workbench__signal-label">已注入主列表的任务数</div>
          </div>
          <div>
            <div class="report-workbench__signal-value">{collectionMetrics.reportCount}</div>
            <div class="report-workbench__signal-label">当前报告数</div>
          </div>
        </div>

        <p class="report-workbench__signal-note">
          刷新页面后先读缓存，再补拉最新任务；提交新任务后也会直接进入这里。
        </p>

        {#if taskFeed.error}
          <div class="report-workbench__inline-notice" data-tone="danger">{taskFeed.error}</div>
        {:else if taskFeed.streamError}
          <div class="report-workbench__inline-notice" data-tone="neutral">{taskFeed.streamError}</div>
        {/if}

        <div class="report-workbench__signal-actions">
          <button type="button" class="load-more-button" onclick={toggleTrashVisible} disabled={trashLoading}>
            {trashVisible ? '收起回收站' : '查看回收站'}
          </button>
          <button type="button" class="load-more-button" onclick={loadTrashItems} disabled={trashLoading || !trashVisible}>
            {trashLoading ? '加载中…' : '刷新回收站'}
          </button>
        </div>

        {#if actionNotice}
          <div class="report-workbench__inline-notice" data-tone={actionNoticeTone}>{actionNotice}</div>
        {/if}
      </div>
    </div>

    <div class="report-workbench__controls">
      <label class="control-block control-block--search">
        <span class="ui-label">搜索</span>
        <input
          class="control-input"
          type="search"
          value={keyword}
          placeholder="搜索标题 / 频道 / VID / 任务阶段"
          autocomplete="off"
          autocapitalize="off"
          spellcheck="false"
          oninput={handleSearchInput}
        />
      </label>

      <div class="control-block">
        <span class="ui-label">内容来源</span>
        <div class="choice-row" role="group" aria-label="筛选任务或报告">
          {#each KIND_OPTIONS as option (option.value)}
            <button
              type="button"
              class="choice-button"
              data-active={kindFilter === option.value ? 'true' : undefined}
              aria-pressed={kindFilter === option.value}
              onclick={() => handleKindChange(option.value)}
            >
              <span class="choice-button__label">{option.label}</span>
              <span class="choice-button__hint">{option.hint}</span>
            </button>
          {/each}
        </div>
      </div>

      <label class="control-block control-block--category">
        <span class="ui-label">基础分类</span>
        <select class="control-input control-select" onchange={handleCategoryChange}>
          {#each categoryOptions as option (option.value)}
            <option value={option.value} selected={categoryFilter === option.value}>{option.label}</option>
          {/each}
        </select>
      </label>

      <label class="control-block control-block--sort">
        <span class="ui-label">排序</span>
        <select class="control-input control-select" onchange={handleSortChange}>
          {#each SORT_OPTIONS as option (option.value)}
            <option value={option.value} selected={sortKey === option.value}>{option.label}</option>
          {/each}
        </select>
      </label>
    </div>

    <div class="report-workbench__view-switch">
      <div class="ui-label">视图切换</div>
      <div class="segmented-control" role="group" aria-label="切换首页列表视图">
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

  {#if selectedCount > 0}
    <div class="batch-bar surface-panel-strong">
      <div class="batch-bar__copy">已选中 {selectedCount} 条报告</div>
      <div class="batch-bar__actions">
        <button type="button" class="load-more-button" onclick={handleBatchTrash} disabled={actionBusy}>批量回收</button>
        <button type="button" class="load-more-button" onclick={handleBatchRerun} disabled={actionBusy}>批量重跑</button>
        <button type="button" class="load-more-button" onclick={clearSelection} disabled={actionBusy}>取消选择</button>
      </div>
    </div>
  {/if}

  {#if trashVisible}
    <section class="trash-panel surface-panel-strong">
      <div class="trash-panel__header">
        <div>
          <div class="ui-kicker">Trash</div>
          <h3 class="trash-panel__title">回收站</h3>
        </div>
        <div class="trash-panel__count">{trashItems.length} 条</div>
      </div>

      {#if trashItems.length > 0}
        <div class="trash-panel__list">
          {#each trashItems as item (item.vid)}
            <article class="trash-panel__item">
              <div>
                <div class="trash-panel__item-title">{item.vid}</div>
                <div class="trash-panel__item-meta">移入时间：{item.trashed_at || '—'} · 文件数：{item.file_count || 0}</div>
              </div>
              <div class="report-actions">
                <button type="button" class="load-more-button" onclick={() => handleRestoreReport(item.vid)} disabled={actionBusy}>恢复</button>
                <button type="button" class="load-more-button" onclick={() => handleDeleteTrashForever(item.vid)} disabled={actionBusy}>永久删除</button>
              </div>
            </article>
          {/each}
        </div>
      {:else}
        <p class="trash-panel__empty">回收站当前为空。</p>
      {/if}
    </section>
  {/if}

  <div class="report-workbench__content">
    {#if sortedItems.length > 0}
      {#if viewMode === 'rows'}
        <div class="report-rows">
          {#each visibleItems as item, index (item.task_id || item.vid || `row-${index}`)}
            {#if item.entry_kind === 'task'}
              <div class="task-row-shell">
                <TaskFeedCard item={item} />
              </div>
            {:else}
              <div class="report-row-shell">
                <label class="report-selector">
                  <input
                    type="checkbox"
                    checked={selectedVids.includes(item.vid)}
                    onchange={(event) => toggleSelectedVid(item.vid, (event.currentTarget as HTMLInputElement).checked)}
                  />
                  选中
                </label>
                <ReportRow item={item} index={index} />
                <div class="report-actions">
                  <button type="button" class="load-more-button" onclick={() => handleRerunReport(item.vid)} disabled={actionBusy}>重跑</button>
                  <button type="button" class="load-more-button" onclick={() => handleDeleteReport(item.vid)} disabled={actionBusy}>回收</button>
                </div>
              </div>
            {/if}
          {/each}
        </div>
      {:else}
        <div class="report-grid">
          {#each visibleItems as item, index (item.task_id || item.vid || `card-${index}`)}
            <article class="feed-card-shell" data-entry-kind={item.entry_kind || 'report'} data-tone={getContentCategoryTone(String(item.case_label || item.content_category || 'uncategorized'))}>
              <div class="feed-card-shell__meta">
                <span class="feed-card-shell__badge">{getEntryFamilyLabel(item)}</span>
                <span class="feed-card-shell__badge feed-card-shell__badge--soft">{getContentCategoryLabel(String(item.case_label || item.content_category || 'uncategorized'))}</span>
              </div>

              {#if item.entry_kind === 'task'}
                <TaskFeedCard item={item} />
              {:else}
                <div class="feed-card-shell__report-toolbar">
                  <label class="report-selector">
                    <input
                      type="checkbox"
                      checked={selectedVids.includes(item.vid)}
                      onchange={(event) => toggleSelectedVid(item.vid, (event.currentTarget as HTMLInputElement).checked)}
                    />
                    选中
                  </label>
                  <div class="report-actions">
                    <button type="button" class="load-more-button" onclick={() => handleRerunReport(item.vid)} disabled={actionBusy}>重跑</button>
                    <button type="button" class="load-more-button" onclick={() => handleDeleteReport(item.vid)} disabled={actionBusy}>回收</button>
                  </div>
                </div>
                <ReportCard item={item} />
              {/if}
            </article>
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
      <div class="empty-state surface-panel">
        <div class="ui-kicker">Empty Result</div>
        <h3 class="empty-state__title">没有找到匹配的任务或报告</h3>
        <p class="empty-state__description">可以试试缩短关键词，或把来源和分类切回“全部”。</p>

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

  .report-workbench__hero {
    padding: 1.2rem;
    background:
      radial-gradient(circle at top left, color-mix(in srgb, var(--accent) 10%, transparent), transparent 34%),
      color-mix(in srgb, var(--surface-container-low) 88%, transparent);
  }

  .report-workbench__top {
    display: grid;
    gap: 1rem;
    align-items: start;
  }

  .report-workbench__title {
    margin: 0.45rem 0 0;
    font-size: clamp(1.45rem, 2.8vw, 1.9rem);
    font-weight: 700;
    letter-spacing: -0.05em;
    color: var(--text-primary);
  }

  .report-workbench__helper {
    margin: 0.7rem 0 0;
    max-width: 72ch;
    font-size: 0.92rem;
    line-height: 1.75;
    color: var(--text-secondary);
  }

  .report-workbench__stats {
    display: grid;
    gap: 0.5rem;
    margin-top: 1rem;
  }

  .report-stat-box {
    border: 1px solid var(--panel-border);
    border-radius: var(--radius-lg);
    background: color-mix(in srgb, var(--surface-container-lowest) 90%, transparent);
    padding: 0.9rem;
  }

  .report-stat-box__label,
  .report-stat-box__detail,
  .control-input,
  .choice-button,
  .load-more-button,
  .segmented-button__hint,
  .choice-button__hint,
  .feed-card-shell__badge,
  .report-workbench__live-chip,
  .report-workbench__inline-notice {
    font-family: var(--font-mono);
  }

  .report-stat-box__label {
    font-size: 0.65rem;
    letter-spacing: 0.12em;
    text-transform: uppercase;
    color: var(--text-muted);
  }

  .report-stat-box__value {
    margin-top: 0.35rem;
    font-size: 1.28rem;
    font-weight: 700;
    line-height: 1;
    letter-spacing: -0.05em;
    color: var(--text-primary);
  }

  .report-stat-box__detail {
    margin-top: 0.32rem;
    font-size: 0.72rem;
    line-height: 1.55;
    color: var(--text-muted);
  }

  .report-workbench__signal-card {
    display: flex;
    flex-direction: column;
    gap: 0.9rem;
    border: 1px solid var(--panel-border);
    border-radius: var(--radius-xl);
    background: color-mix(in srgb, var(--surface-container-lowest) 92%, transparent);
    padding: 1rem;
  }

  .report-workbench__signal-head,
  .report-workbench__signal-grid {
    display: flex;
    justify-content: space-between;
    gap: 0.8rem;
  }

  .report-workbench__signal-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .report-workbench__signal-value {
    font-size: 1.6rem;
    line-height: 1;
    font-weight: 700;
    letter-spacing: -0.05em;
    color: var(--text-primary);
  }

  .report-workbench__signal-label,
  .report-workbench__signal-note {
    font-size: 0.8rem;
    line-height: 1.6;
    color: var(--text-secondary);
  }

  .report-workbench__signal-note {
    margin: 0;
  }

  .report-workbench__signal-actions {
    display: flex;
    gap: 0.6rem;
    flex-wrap: wrap;
  }

  .report-workbench__live-chip {
    display: inline-flex;
    align-items: center;
    min-height: 1.7rem;
    padding: 0 0.55rem;
    border-radius: 999px;
    border: 1px solid var(--panel-border);
    font-size: 0.68rem;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--text-secondary);
    background: color-mix(in srgb, var(--surface-container-low) 90%, transparent);
  }

  .report-workbench__live-chip[data-state='live'] {
    color: var(--success);
    border-color: color-mix(in srgb, var(--success) 34%, var(--panel-border) 66%);
  }

  .report-workbench__live-chip[data-state='reconnecting'],
  .report-workbench__live-chip[data-state='connecting'] {
    color: var(--accent);
    border-color: color-mix(in srgb, var(--accent) 36%, var(--panel-border) 64%);
  }

  .report-workbench__inline-notice {
    padding: 0.7rem 0.85rem;
    border-radius: var(--radius-md);
    border: 1px solid var(--panel-border);
    font-size: 0.72rem;
    line-height: 1.6;
    color: var(--text-secondary);
    background: color-mix(in srgb, var(--surface-container-low) 92%, transparent);
  }

  .report-workbench__inline-notice[data-tone='danger'] {
    border-color: color-mix(in srgb, var(--danger) 34%, var(--panel-border) 66%);
    color: color-mix(in srgb, var(--danger) 72%, white 28%);
    background: color-mix(in srgb, var(--danger) 10%, var(--surface-container-lowest) 90%);
  }

  .report-workbench__inline-notice[data-tone='success'] {
    border-color: color-mix(in srgb, var(--success) 34%, var(--panel-border) 66%);
    color: color-mix(in srgb, var(--success) 72%, white 28%);
    background: color-mix(in srgb, var(--success) 10%, var(--surface-container-lowest) 90%);
  }

  .report-workbench__controls {
    display: grid;
    gap: 0.8rem;
    margin-top: 1rem;
  }

  .control-block {
    display: flex;
    flex-direction: column;
    gap: 0.45rem;
  }

  .control-input {
    min-height: 2.75rem;
    width: 100%;
    border: 1px solid var(--panel-border);
    border-radius: var(--radius-lg);
    background: color-mix(in srgb, var(--surface-container-lowest) 92%, transparent);
    color: var(--text-primary);
    padding: 0 0.9rem;
    outline: none;
    transition:
      border-color 180ms cubic-bezier(0.32, 0.72, 0, 1),
      background-color 180ms cubic-bezier(0.32, 0.72, 0, 1),
      color 180ms cubic-bezier(0.32, 0.72, 0, 1),
      box-shadow 180ms cubic-bezier(0.32, 0.72, 0, 1);
  }

  .control-input::placeholder {
    color: var(--text-dim);
  }

  .control-input:focus,
  .choice-button:focus-visible,
  .segmented-button:focus-visible,
  .load-more-button:focus-visible {
    outline: none;
    border-color: var(--highlight-border);
    box-shadow: 0 0 0 1px var(--highlight-border);
  }

  .control-select {
    appearance: none;
  }

  .choice-row {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(112px, 1fr));
    gap: 0.45rem;
  }

  .choice-button,
  .load-more-button {
    min-height: 2.8rem;
    border: 1px solid var(--panel-border);
    border-radius: var(--radius-lg);
    background: color-mix(in srgb, var(--surface-container-lowest) 92%, transparent);
    padding: 0.6rem 0.8rem;
    color: var(--text-secondary);
    transition:
      border-color 180ms cubic-bezier(0.32, 0.72, 0, 1),
      background-color 180ms cubic-bezier(0.32, 0.72, 0, 1),
      color 180ms cubic-bezier(0.32, 0.72, 0, 1),
      transform 180ms cubic-bezier(0.32, 0.72, 0, 1);
  }

  .choice-button {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: 0.16rem;
    text-align: left;
  }

  .choice-button:hover,
  .segmented-button:hover,
  .load-more-button:hover {
    background: color-mix(in srgb, var(--surface-container-high) 94%, transparent);
    color: var(--text-primary);
  }

  .choice-button:active,
  .segmented-button:active,
  .load-more-button:active {
    transform: scale(0.98);
  }

  .choice-button[data-active='true'] {
    border-color: var(--highlight-border);
    background: var(--highlight-bg);
    color: var(--text-primary);
  }

  .choice-button__label {
    font-size: 0.76rem;
    letter-spacing: 0.1em;
    text-transform: uppercase;
  }

  .choice-button__hint {
    font-size: 0.62rem;
    line-height: 1.45;
    color: var(--text-muted);
  }

  .report-workbench__view-switch {
    display: flex;
    flex-direction: column;
    gap: 0.45rem;
    margin-top: 1rem;
  }

  .segmented-control {
    display: inline-flex;
    flex-wrap: wrap;
    gap: 0.25rem;
    border: 1px solid var(--panel-border);
    border-radius: calc(var(--radius-lg) + 2px);
    background: color-mix(in srgb, var(--surface-container-lowest) 86%, transparent);
    padding: 0.25rem;
  }

  .segmented-button {
    min-width: 7rem;
    border: 0;
    border-radius: var(--radius-md);
    background: transparent;
    padding: 0.6rem 0.75rem;
    text-align: left;
    color: var(--text-secondary);
    transition:
      background-color 180ms cubic-bezier(0.32, 0.72, 0, 1),
      color 180ms cubic-bezier(0.32, 0.72, 0, 1),
      transform 180ms cubic-bezier(0.32, 0.72, 0, 1);
  }

  .segmented-button[data-active='true'] {
    background: var(--highlight-bg);
    color: var(--text-primary);
    box-shadow: inset 0 0 0 1px var(--highlight-border);
  }

  .segmented-button__label {
    display: block;
    font-size: 0.72rem;
    letter-spacing: 0.11em;
    text-transform: uppercase;
  }

  .segmented-button__hint {
    display: block;
    margin-top: 0.18rem;
    font-size: 0.62rem;
    line-height: 1.45;
    color: var(--text-muted);
  }

  .batch-bar,
  .trash-panel {
    margin-top: 1rem;
    padding: 0.9rem 1rem;
    display: flex;
    flex-direction: column;
    gap: 1rem;
  }

  .batch-bar {
    flex-direction: row;
    align-items: center;
    justify-content: space-between;
  }

  .batch-bar__copy {
    color: var(--text-primary);
    font-weight: 600;
  }

  .trash-panel__header,
  .trash-panel__item,
  .batch-bar__actions,
  .report-actions,
  .feed-card-shell__report-toolbar {
    display: flex;
    gap: 0.5rem;
    align-items: center;
  }

  .trash-panel__header,
  .trash-panel__item {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 1rem;
  }

  .trash-panel__title,
  .trash-panel__item-title {
    margin: 0;
    color: var(--text-primary);
    font-weight: 600;
  }

  .trash-panel__count,
  .trash-panel__item-meta,
  .trash-panel__empty {
    color: var(--text-secondary);
    font-size: 0.82rem;
  }

  .trash-panel__list {
    display: grid;
    gap: 0.75rem;
  }

  .trash-panel__item {
    padding: 0.8rem 0.9rem;
    border-radius: var(--radius-lg);
    border: 1px solid var(--panel-border);
    background: color-mix(in srgb, var(--surface-container-lowest) 92%, transparent);
  }

  .report-workbench__content {
    margin-top: 1.25rem;
  }

  .report-rows,
  .report-grid {
    display: grid;
    gap: 1rem;
  }

  .report-grid {
    grid-template-columns: repeat(1, minmax(0, 1fr));
  }

  .feed-card-shell {
    border: 1px solid var(--panel-border);
    border-radius: var(--radius-xl);
    background: color-mix(in srgb, var(--surface-container-low) 92%, transparent);
    padding: 0.75rem;
  }

  .feed-card-shell__meta,
  .report-row-shell {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.75rem;
    margin-bottom: 0.65rem;
  }

  .report-row-shell {
    margin-bottom: 0;
    gap: 1rem;
  }

  .feed-card-shell__badge,
  .report-selector {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    min-height: 1.55rem;
    padding: 0 0.45rem;
    border-radius: 999px;
    border: 1px solid var(--panel-border);
    color: var(--text-muted);
    background: color-mix(in srgb, var(--surface-container-lowest) 92%, transparent);
    font-size: 0.68rem;
    letter-spacing: 0.08em;
    text-transform: uppercase;
  }

  .feed-card-shell__badge--soft {
    color: var(--text-secondary);
  }

  .feed-card-shell__report-toolbar {
    justify-content: space-between;
    margin-bottom: 0.65rem;
  }

  .report-workbench__footer {
    display: flex;
    justify-content: center;
    margin-top: 1.1rem;
  }

  .empty-state {
    padding: 1.35rem;
  }

  .empty-state__title {
    margin: 0.35rem 0 0;
    color: var(--text-primary);
  }

  .empty-state__description {
    margin: 0.55rem 0 0;
    color: var(--text-secondary);
    line-height: 1.7;
  }

  @media (min-width: 768px) {
    .report-workbench__stats {
      grid-template-columns: repeat(4, minmax(0, 1fr));
    }

    .report-workbench__controls {
      grid-template-columns: repeat(4, minmax(0, 1fr));
    }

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
