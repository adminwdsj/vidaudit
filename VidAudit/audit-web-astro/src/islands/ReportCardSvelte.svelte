<script lang="ts">
  import { formatCompactCount, formatDurationShort } from '../lib/format';
  import { reportHref } from '../lib/paths';
  import { buildReportDecisionTags, getReportCoverGrade, getReportPlainSummary, getReportTitle } from '../lib/report-list';
  import type { ReportListItem } from '../lib/report-types';
  import GradeBadge from './GradeBadgeSvelte.svelte';

  interface Props {
    item: ReportListItem;
  }

  let { item }: Props = $props();

  let href = $derived(reportHref(item.vid));
  let title = $derived(getReportTitle(item));
  let summary = $derived(getReportPlainSummary(item));
  let channel = $derived(item.channel || '未知频道');
  let coverGrade = $derived(getReportCoverGrade(item));
  let decisionTags = $derived.by(() => buildReportDecisionTags(item).slice(0, 2));
  let durationText = $derived(formatDurationShort(item.duration));
  let viewCountText = $derived(formatCompactCount(item.view_count));
  let dailyViewsText = $derived(formatCompactCount(item.daily_views));
  let isVideo = $derived(item.content_kind !== 'text');
  let thumbnailUrl = $derived(
    isVideo && item.vid ? `https://i.ytimg.com/vi/${item.vid}/mqdefault.jpg` : ''
  );
</script>

<article class="card">
  <a href={href} class="card__link">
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
      {#if decisionTags.length > 0}
        <div class="card__tags" aria-label="报告推荐标签">
          {#each decisionTags as tag (tag.label)}
            <span class="card__tag" data-tone={tag.tone}>{tag.label}</span>
          {/each}
        </div>
      {/if}

      <div class="card__copy">
        <h3 class="card__title">{title}</h3>
        <p class="card__summary">{summary}</p>
      </div>
    </div>
  </a>

  <details class="card__details">
    <summary class="card__details-summary">展开次要信息</summary>

    <div class="card__metrics" aria-label="报告次要指标">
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
  </details>
</article>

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
  }

  .card:hover {
    border-color: color-mix(in srgb, var(--text-secondary) 30%, var(--border));
    background: color-mix(in srgb, var(--surface-card-hover) 88%, var(--surface-card));
  }

  .card__link {
    display: flex;
    flex: 1;
    flex-direction: column;
    text-decoration: none;
    color: inherit;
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
    flex: 1;
    flex-direction: column;
    gap: 0.75rem;
    padding: 1rem;
  }

  .card__tags {
    display: flex;
    flex-wrap: wrap;
    gap: 0.45rem;
  }

  .card__tag {
    display: inline-flex;
    align-items: center;
    min-height: 1.55rem;
    padding: 0 0.58rem;
    border: 1px solid var(--border-subtle);
    border-radius: 999px;
    background: color-mix(in srgb, var(--surface-card) 94%, transparent);
    font-size: 0.68rem;
    font-weight: 600;
    line-height: 1;
    color: var(--text-secondary);
    white-space: nowrap;
  }

  .card__tag[data-tone='accent'] {
    border-color: color-mix(in srgb, var(--accent) 22%, var(--border));
    background: color-mix(in srgb, var(--accent) 10%, var(--surface-card));
    color: color-mix(in srgb, var(--accent) 82%, var(--text-primary));
  }

  .card__tag[data-tone='success'] {
    border-color: color-mix(in srgb, var(--success) 20%, var(--border));
    background: color-mix(in srgb, var(--success) 10%, var(--surface-card));
    color: color-mix(in srgb, var(--success) 80%, var(--text-primary));
  }

  .card__tag[data-tone='warn'] {
    border-color: color-mix(in srgb, var(--warning) 24%, var(--border));
    background: color-mix(in srgb, var(--warning) 12%, var(--surface-card));
    color: color-mix(in srgb, var(--warning) 76%, var(--text-primary));
  }

  .card__copy {
    display: flex;
    min-height: 0;
    flex: 1;
    flex-direction: column;
    gap: 0.45rem;
  }

  .card__title {
    margin: 0;
    font-size: 1rem;
    font-weight: 600;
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
    font-size: 0.9rem;
    line-height: 1.65;
    color: var(--text-secondary);
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
  }

  .card__details {
    border-top: 1px solid var(--border-subtle);
    background: color-mix(in srgb, var(--surface-card) 88%, transparent);
  }

  .card__details-summary {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.75rem;
    padding: 0.8rem 1rem;
    font-size: 0.76rem;
    font-weight: 600;
    letter-spacing: 0.04em;
    color: var(--text-muted);
    cursor: pointer;
    list-style: none;
    user-select: none;
  }

  .card__details-summary::-webkit-details-marker {
    display: none;
  }

  .card__details-summary::after {
    content: '+';
    font-size: 0.95rem;
    line-height: 1;
    color: var(--text-dim);
  }

  .card__details[open] .card__details-summary::after {
    content: '−';
  }

  .card__metrics {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 0.75rem 1rem;
    padding: 0 1rem 1rem;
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
    font-size: 0.88rem;
    font-weight: 500;
    color: var(--text-muted);
  }

  .card__metric-value--truncate {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
</style>
