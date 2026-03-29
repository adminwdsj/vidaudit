<script lang="ts">
  import { formatDateTime } from '../lib/format';
  import { reportHref } from '../lib/paths';
  import { getContentCategoryLabel, getReportTitle } from '../lib/report-list';
  import type { ReportListItem } from '../lib/report-types';
  import { clampTaskProgress, getTaskStatusLabel, getTaskStatusTone } from '../lib/task-feed.svelte.ts';

  interface Props {
    item: ReportListItem;
  }

  let { item }: Props = $props();

  let title = $derived(getReportTitle(item));
  let status = $derived(getTaskStatusLabel(String(item.task_status || 'queued')));
  let tone = $derived(getTaskStatusTone(String(item.task_status || 'queued')));
  let progress = $derived(clampTaskProgress(item.task_progress));
  let latestText = $derived(item.task_error || item.oneliner || '任务已创建，等待执行。');
  let updatedAt = $derived(formatDateTime(item.task_updated_at || item.task_created_at || item.submitted_at));
  let categoryLabel = $derived(getContentCategoryLabel(String(item.case_label || item.content_category || 'task_live')));
  let typeLabel = $derived(item.content_kind === 'text' ? '文本任务' : '视频任务');
  let reportReady = $derived(Boolean(item.report_ready));
  let href = $derived(reportHref(item.vid));
</script>

{#snippet cardBody()}
  <div class="task-card__head">
    <div class="task-card__eyebrow-row">
      <span class="task-card__eyebrow">{typeLabel}</span>
      <span class="task-card__chip">{categoryLabel}</span>
    </div>
    <span class="task-card__status" data-tone={tone}>{status}</span>
  </div>

  <div class="task-card__body">
    <h3 class="task-card__title">{title}</h3>
    <p class="task-card__summary">{latestText}</p>
  </div>

  <div class="task-card__progress-row">
    <span>进度</span>
    <div class="task-card__progress-track" aria-hidden="true">
      <div class="task-card__progress-fill" data-tone={tone} style={`width: ${progress}%`}></div>
    </div>
    <span class="task-card__progress-value">{progress}%</span>
  </div>

  <div class="task-card__meta-grid">
    <div>
      <span class="task-card__meta-label">阶段</span>
      <span class="task-card__meta-value">{item.task_stage || '等待开始'}</span>
    </div>
    <div>
      <span class="task-card__meta-label">最近更新</span>
      <span class="task-card__meta-value">{updatedAt}</span>
    </div>
    <div>
      <span class="task-card__meta-label">VID</span>
      <span class="task-card__meta-value task-card__meta-value--mono">{item.vid || '—'}</span>
    </div>
    <div>
      <span class="task-card__meta-label">动作</span>
      <span class="task-card__meta-value">{reportReady ? '查看报告' : '查看日志'}</span>
    </div>
  </div>
{/snippet}

{#if reportReady}
  <a href={href} class="task-card" data-tone={tone}>
    {@render cardBody()}
  </a>
{:else}
  <button type="button" class="task-card" data-tone={tone} data-task-drawer-trigger="recent">
    {@render cardBody()}
  </button>
{/if}

<style>
  .task-card {
    display: flex;
    flex-direction: column;
    gap: 0.95rem;
    height: 100%;
    width: 100%;
    border: 1px solid var(--panel-border);
    border-radius: var(--radius-xl);
    background: color-mix(in srgb, var(--surface-container-low) 92%, transparent);
    padding: 1rem;
    color: inherit;
    text-align: left;
    transition:
      border-color 180ms cubic-bezier(0.32, 0.72, 0, 1),
      background-color 180ms cubic-bezier(0.32, 0.72, 0, 1),
      transform 180ms cubic-bezier(0.32, 0.72, 0, 1);
  }

  .task-card:hover {
    border-color: var(--panel-border-strong);
    background: color-mix(in srgb, var(--surface-container-high) 94%, transparent);
    transform: translateY(-1px);
  }

  .task-card__head,
  .task-card__eyebrow-row,
  .task-card__progress-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.6rem;
  }

  .task-card__eyebrow-row {
    justify-content: flex-start;
    flex-wrap: wrap;
  }

  .task-card__eyebrow,
  .task-card__chip,
  .task-card__meta-label,
  .task-card__progress-value,
  .task-card__progress-row span {
    font-family: var(--font-mono);
  }

  .task-card__eyebrow,
  .task-card__chip {
    display: inline-flex;
    align-items: center;
    min-height: 1.45rem;
    padding: 0 0.45rem;
    border: 1px solid var(--panel-border);
    border-radius: 999px;
    font-size: 0.66rem;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--text-muted);
    background: color-mix(in srgb, var(--surface-container-lowest) 92%, transparent);
  }

  .task-card__status {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-height: 1.6rem;
    padding: 0 0.55rem;
    border-radius: 999px;
    border: 1px solid var(--panel-border);
    font-size: 0.72rem;
    color: var(--text-secondary);
    background: color-mix(in srgb, var(--surface-container-lowest) 88%, transparent);
  }

  .task-card__status[data-tone='accent'] {
    color: var(--accent);
    border-color: color-mix(in srgb, var(--accent) 34%, var(--panel-border) 66%);
    background: color-mix(in srgb, var(--accent) 10%, var(--surface-container-lowest) 90%);
  }

  .task-card__status[data-tone='success'] {
    color: var(--success);
    border-color: color-mix(in srgb, var(--success) 36%, var(--panel-border) 64%);
    background: color-mix(in srgb, var(--success) 10%, var(--surface-container-lowest) 90%);
  }

  .task-card__status[data-tone='danger'] {
    color: var(--danger);
    border-color: color-mix(in srgb, var(--danger) 40%, var(--panel-border) 60%);
    background: color-mix(in srgb, var(--danger) 10%, var(--surface-container-lowest) 90%);
  }

  .task-card__body {
    display: flex;
    flex-direction: column;
    gap: 0.45rem;
  }

  .task-card__title {
    margin: 0;
    font-size: 1rem;
    line-height: 1.4;
    letter-spacing: -0.03em;
    color: var(--text-primary);
  }

  .task-card__summary {
    margin: 0;
    font-size: 0.88rem;
    line-height: 1.65;
    color: var(--text-secondary);
    display: -webkit-box;
    -webkit-line-clamp: 3;
    -webkit-box-orient: vertical;
    overflow: hidden;
  }

  .task-card__progress-row {
    gap: 0.75rem;
    font-size: 0.72rem;
    color: var(--text-muted);
  }

  .task-card__progress-track {
    flex: 1;
    height: 0.38rem;
    border-radius: 999px;
    overflow: hidden;
    background: color-mix(in srgb, var(--surface-container-highest) 82%, transparent);
  }

  .task-card__progress-fill {
    height: 100%;
    border-radius: inherit;
    background: color-mix(in srgb, var(--text-muted) 68%, transparent);
  }

  .task-card__progress-fill[data-tone='accent'] {
    background: linear-gradient(90deg, color-mix(in srgb, var(--accent) 78%, white 22%), var(--accent));
  }

  .task-card__progress-fill[data-tone='success'] {
    background: linear-gradient(90deg, color-mix(in srgb, var(--success) 70%, white 30%), var(--success));
  }

  .task-card__progress-fill[data-tone='danger'] {
    background: linear-gradient(90deg, color-mix(in srgb, var(--danger) 76%, white 24%), var(--danger));
  }

  .task-card__progress-value {
    min-width: 2.6rem;
    text-align: right;
    color: var(--text-primary);
  }

  .task-card__meta-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 0.8rem 1rem;
    border-top: 1px solid var(--panel-border);
    padding-top: 0.85rem;
  }

  .task-card__meta-grid > div {
    display: flex;
    flex-direction: column;
    gap: 0.16rem;
    min-width: 0;
  }

  .task-card__meta-label {
    font-size: 0.64rem;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--text-dim);
  }

  .task-card__meta-value {
    font-size: 0.84rem;
    line-height: 1.45;
    color: var(--text-secondary);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .task-card__meta-value--mono {
    font-family: var(--font-mono);
  }

  @media (max-width: 640px) {
    .task-card__meta-grid {
      grid-template-columns: 1fr;
    }
  }
</style>
