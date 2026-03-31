<script lang="ts">
  import { formatCompactCount, formatDurationShort } from '../lib/format';
  import { reportHref } from '../lib/paths';
  import { getReportCoverGrade, getReportIssueCount, getReportTitle } from '../lib/report-list';
  import type { ReportListItem } from '../lib/report-types';
  import GradeBadge from './GradeBadgeSvelte.svelte';

  interface Props {
    item: ReportListItem;
  }

  let { item }: Props = $props();

  let href = $derived(reportHref(item.vid));
  let title = $derived(getReportTitle(item));
  let summary = $derived(item.oneliner || '暂无一句话结论。');
  let channel = $derived(item.channel || '未知频道');
  let coverGrade = $derived(getReportCoverGrade(item));
  let issueCount = $derived(getReportIssueCount(item));
  let durationText = $derived(formatDurationShort(item.duration));
  let viewCountText = $derived(formatCompactCount(item.view_count));
  let dailyViewsText = $derived(formatCompactCount(item.daily_views));
  let learningValue = $derived(item.learning_value || '中');
  let isVideo = $derived(item.content_kind !== 'text');
  let thumbnailUrl = $derived(
    isVideo && item.vid ? `https://i.ytimg.com/vi/${item.vid}/mqdefault.jpg` : ''
  );
</script>

<a href={href} class="card">
  <div class="card__thumb">
    {#if thumbnailUrl}
      <img src={thumbnailUrl} alt={title} class="card__img" loading="lazy" referrerpolicy="no-referrer" />
    {:else}
      <div class="card__placeholder" aria-hidden="true"></div>
    {/if}
    <span class="card__duration">{durationText}</span>
    <div class="card__badge-wrap">
      <GradeBadge value={item.score} size="md" />
    </div>
  </div>

  <div class="card__body">
    <h3 class="card__title">{title}</h3>
    <p class="card__summary">{summary}</p>

    <div class="card__metrics">
      <div class="card__metric">
        <span class="card__metric-label">播放量</span>
        <span class="card__metric-value">{viewCountText}</span>
      </div>
      <div class="card__metric">
        <span class="card__metric-label">封面评级</span>
        <span class="card__metric-value">{coverGrade}</span>
      </div>
      <div class="card__metric">
        <span class="card__metric-label">日均播放</span>
        <span class="card__metric-value">{dailyViewsText}</span>
      </div>
      <div class="card__metric">
        <span class="card__metric-label">频道</span>
        <span class="card__metric-value card__metric-value--truncate">{channel}</span>
      </div>
    </div>

    <div class="card__foot">
      <span class="card__tag">{isVideo ? '视频' : '文本'}</span>
      <span class="card__foot-text">价值: <strong>{learningValue}</strong></span>
      {#if issueCount > 0}
        <span class="card__foot-issues">{issueCount} 个问题</span>
      {/if}
    </div>
  </div>
</a>

<style>
  .card {
    display: flex;
    flex-direction: column;
    height: 100%;
    border: 1px solid var(--border);
    border-radius: var(--radius-xl);
    background: color-mix(in srgb, var(--surface-card) 92%, transparent);
    overflow: hidden;
    transition: border-color 200ms, background-color 200ms;
    text-decoration: none;
    color: inherit;
  }

  .card:hover {
    border-color: color-mix(in srgb, var(--text-secondary) 30%, var(--border));
    background: color-mix(in srgb, var(--surface-card-hover) 88%, var(--surface-card));
  }

  .card__thumb {
    position: relative;
    aspect-ratio: 16 / 9;
    background: var(--surface-dim);
    overflow: hidden;
    border-bottom: 1px solid var(--border-subtle);
  }

  .card__img {
    width: 100%;
    height: 100%;
    object-fit: cover;
    transition: transform 500ms;
  }

  .card:hover .card__img {
    transform: scale(1.05);
  }

  .card__placeholder {
    width: 100%;
    height: 100%;
    background: linear-gradient(
      135deg,
      color-mix(in srgb, var(--surface-card-hover) 88%, var(--surface)),
      color-mix(in srgb, var(--surface-dim) 94%, var(--surface))
    );
  }

  .card__duration {
    position: absolute;
    bottom: 0.5rem;
    right: 0.5rem;
    padding: 0.15rem 0.4rem;
    border-radius: 4px;
    border: 1px solid color-mix(in srgb, var(--text-primary) 10%, transparent);
    background: color-mix(in srgb, var(--surface-dim) 82%, transparent);
    font-family: var(--font-mono);
    font-size: 0.65rem;
    color: var(--text-primary);
  }

  .card__badge-wrap {
    position: absolute;
    top: 0.5rem;
    right: 0.5rem;
    padding: 0.25rem;
    border-radius: var(--radius-lg);
    background: color-mix(in srgb, var(--surface-dim) 72%, transparent);
    backdrop-filter: blur(8px);
    border: 1px solid color-mix(in srgb, var(--text-primary) 10%, transparent);
    box-shadow: var(--panel-shadow);
  }

  .card__body {
    display: flex;
    flex-direction: column;
    flex: 1;
    gap: 0.75rem;
    padding: 1rem;
  }

  .card__title {
    margin: 0;
    font-size: 1rem;
    font-weight: 500;
    line-height: 1.4;
    color: var(--text-primary);
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
    transition: color 200ms;
  }

  .card:hover .card__title {
    color: var(--accent);
  }

  .card__summary {
    margin: 0;
    font-size: 0.875rem;
    line-height: 1.6;
    color: var(--text-muted);
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
    flex: 1;
  }

  .card__metrics {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 0.75rem 1rem;
    margin-top: 0.25rem;
  }

  .card__metric {
    display: flex;
    flex-direction: column;
    gap: 0.15rem;
  }

  .card__metric-label {
    font-size: 0.68rem;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: var(--text-dim);
  }

  .card__metric-value {
    font-size: 0.95rem;
    font-weight: 500;
    color: var(--text-secondary);
  }

  .card__metric-value--truncate {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .card__foot {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    padding-top: 0.75rem;
    margin-top: 0.25rem;
    border-top: 1px solid var(--border-subtle);
    font-size: 0.65rem;
    text-transform: uppercase;
    letter-spacing: 0.04em;
  }

  .card__tag {
    padding: 0.15rem 0.4rem;
    border: 1px solid var(--border);
    border-radius: 4px;
    background: color-mix(in srgb, var(--surface-dim) 88%, var(--surface-card));
    color: var(--text-muted);
  }

  .card__foot-text {
    color: var(--text-dim);
  }

  .card__foot-text strong {
    color: var(--text-muted);
  }

  .card__foot-issues {
    margin-left: auto;
    color: var(--warning);
  }
</style>
