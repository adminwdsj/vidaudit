<script lang="ts">
  import { formatCompactCount, formatDurationShort, formatRelativeTime } from '../lib/format';
  import { reportHref } from '../lib/paths';
  import {
    buildReportDecisionTags,
    getReportCoverGrade,
    getReportPlainSummary,
    getReportRedlineSummary,
    getReportTitle,
    hasReportRedlineRisk,
  } from '../lib/report-list';
  import type { ReportListItem } from '../lib/report-types';
  import GradeBadge from './GradeBadgeSvelte.svelte';

  interface Props {
    item: ReportListItem;
    index?: number;
  }

  let { item, index = 0 }: Props = $props();

  let href = $derived(reportHref(item.vid));
  let title = $derived(getReportTitle(item));
  let summary = $derived(getReportPlainSummary(item));
  let channel = $derived(item.channel || '未知频道');
  let coverGrade = $derived(getReportCoverGrade(item));
  let decisionTags = $derived.by(() => buildReportDecisionTags(item).slice(0, 2));
  let hasRedlineRisk = $derived(hasReportRedlineRisk(item));
  let redlineSummary = $derived(getReportRedlineSummary(item));
  let viewCountText = $derived(formatCompactCount(item.view_count));
  let durationText = $derived(formatDurationShort(item.duration));
  let isVideo = $derived(item.content_kind !== 'text');
  let generatedTimeText = $derived(formatRelativeTime(item.report_generated_at || item.submitted_at));
  let isLatest = $derived(index === 0 && Boolean(item.report_generated_at));
  let thumbnailUrl = $derived(
    isVideo && item.vid ? `https://i.ytimg.com/vi/${item.vid}/default.jpg` : ''
  );
</script>

<article class="row-card">
  <a href={href} class="row">
    <div class="row__thumb">
      {#if thumbnailUrl}
        <img src={thumbnailUrl} alt={title} class="row__img" loading="lazy" referrerpolicy="no-referrer" />
      {:else}
        <div class="row__placeholder" aria-hidden="true"></div>
      {/if}
      <span class="row__dur">{durationText}</span>
    </div>

    <div class="row__grade">
      <GradeBadge value={item.score} size="sm" />
    </div>

    <div class="row__main">
      <div class="row__meta-line">
        {#if isLatest}
          <span class="row__fresh row__fresh--latest">最新生成</span>
        {/if}
        {#if generatedTimeText}
          <span class="row__fresh">{generatedTimeText}</span>
        {/if}
      </div>

      {#if decisionTags.length > 0}
        <div class="row__tags" aria-label="报告推荐标签">
          {#each decisionTags as tag (tag.label)}
            <span class="row__tag" data-tone={tag.tone}>{tag.label}</span>
          {/each}
        </div>
      {/if}

      {#if hasRedlineRisk}
        <p class="row__redline">
          <span class="row__redline-label">红线风险</span>
          <span class="row__redline-text">{redlineSummary || '疑似踩到中国平台审核红线，建议打开报告查看详情。'}</span>
        </p>
      {/if}

      <h3 class="row__title">{title}</h3>
      <p class="row__summary">{summary}</p>
    </div>
  </a>

  <details class="row__details">
    <summary class="row__details-summary">展开次要信息</summary>

    <div class="row__stats" aria-label="报告次要指标">
      <div class="row__stat">
        <span class="row__stat-label">频道</span>
        <span class="row__stat-value row__stat-value--truncate">{channel}</span>
      </div>
      <div class="row__stat">
        <span class="row__stat-label">播放量</span>
        <span class="row__stat-value">{viewCountText}</span>
      </div>
      <div class="row__stat">
        <span class="row__stat-label">封面评级</span>
        <span class="row__stat-value">{coverGrade}</span>
      </div>
    </div>
  </details>
</article>

<style>
  .row-card {
    position: relative;
    border: 1px solid var(--border);
    border-radius: var(--radius-lg);
    background:
      linear-gradient(135deg, color-mix(in srgb, var(--surface-card) 92%, transparent), color-mix(in srgb, var(--surface-container-low) 86%, transparent));
    transition:
      transform 180ms cubic-bezier(0.32, 0.72, 0, 1),
      background-color 200ms,
      border-color 200ms,
      box-shadow 200ms;
    overflow: hidden;
  }

  .row-card::before {
    content: '';
    position: absolute;
    inset: 0 auto 0 0;
    width: 3px;
    background: linear-gradient(180deg, var(--accent), color-mix(in srgb, var(--accent) 12%, transparent));
    opacity: 0;
    transition: opacity 200ms;
  }

  .row-card:hover {
    transform: translateY(-1px);
    background: color-mix(in srgb, var(--surface-card-hover) 90%, transparent);
    border-color: color-mix(in srgb, var(--accent) 24%, var(--border));
    box-shadow: 0 14px 34px color-mix(in srgb, var(--shadow, #000) 12%, transparent);
  }

  .row-card:hover::before {
    opacity: 1;
  }

  .row {
    display: flex;
    align-items: flex-start;
    gap: 0.95rem;
    padding: 0.85rem;
    text-decoration: none;
    color: inherit;
  }

  .row__thumb {
    position: relative;
    width: 6rem;
    height: 3.5rem;
    flex-shrink: 0;
    margin-top: 0.05rem;
    border-radius: var(--radius-md);
    overflow: hidden;
    background: var(--surface-dim);
  }

  .row__img {
    width: 100%;
    height: 100%;
    object-fit: cover;
  }

  .row__placeholder {
    width: 100%;
    height: 100%;
    background: linear-gradient(
      135deg,
      color-mix(in srgb, var(--surface-card-hover) 88%, var(--surface)),
      color-mix(in srgb, var(--surface-dim) 94%, var(--surface))
    );
  }

  .row__dur {
    position: absolute;
    bottom: 0.2rem;
    right: 0.2rem;
    padding: 0.08rem 0.3rem;
    border-radius: 3px;
    border: 1px solid color-mix(in srgb, var(--text-primary) 10%, transparent);
    background: color-mix(in srgb, var(--surface-dim) 82%, transparent);
    font-family: var(--font-mono);
    font-size: 0.55rem;
    color: var(--text-primary);
  }

  .row__grade {
    flex-shrink: 0;
    padding-top: 0.05rem;
  }

  .row__main {
    display: flex;
    flex: 1;
    min-width: 0;
    flex-direction: column;
    gap: 0.35rem;
  }

  .row__meta-line {
    display: flex;
    flex-wrap: wrap;
    gap: 0.4rem;
    min-height: 1.45rem;
  }

  .row__fresh {
    display: inline-flex;
    align-items: center;
    min-height: 1.45rem;
    padding: 0 0.5rem;
    border: 1px solid color-mix(in srgb, var(--text-muted) 18%, var(--border));
    border-radius: 999px;
    background: color-mix(in srgb, var(--surface-container-low) 88%, transparent);
    font-family: var(--font-mono);
    font-size: 0.62rem;
    letter-spacing: 0.03em;
    color: var(--text-muted);
  }

  .row__fresh--latest {
    border-color: color-mix(in srgb, var(--accent) 30%, var(--border));
    background: color-mix(in srgb, var(--accent) 12%, var(--surface-card));
    color: color-mix(in srgb, var(--accent) 86%, var(--text-primary));
    font-family: inherit;
    font-weight: 700;
    letter-spacing: 0;
  }

  .row__tags {
    display: flex;
    flex-wrap: wrap;
    gap: 0.45rem;
  }

  .row__tag {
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

  .row__tag[data-tone='accent'] {
    border-color: color-mix(in srgb, var(--accent) 22%, var(--border));
    background: color-mix(in srgb, var(--accent) 10%, var(--surface-card));
    color: color-mix(in srgb, var(--accent) 82%, var(--text-primary));
  }

  .row__tag[data-tone='success'] {
    border-color: color-mix(in srgb, var(--success) 20%, var(--border));
    background: color-mix(in srgb, var(--success) 10%, var(--surface-card));
    color: color-mix(in srgb, var(--success) 80%, var(--text-primary));
  }

  .row__tag[data-tone='warn'] {
    border-color: color-mix(in srgb, var(--warning) 24%, var(--border));
    background: color-mix(in srgb, var(--warning) 12%, var(--surface-card));
    color: color-mix(in srgb, var(--warning) 76%, var(--text-primary));
  }

  .row__redline {
    display: flex;
    align-items: flex-start;
    gap: 0.45rem;
    margin: 0;
    padding: 0.46rem 0.58rem;
    border: 1px solid color-mix(in srgb, var(--danger, #ef4444) 28%, var(--border));
    border-radius: var(--radius-md);
    background: color-mix(in srgb, var(--danger, #ef4444) 10%, var(--surface-card));
    color: color-mix(in srgb, var(--danger, #ef4444) 82%, var(--text-primary));
    font-size: 0.76rem;
    line-height: 1.45;
  }

  .row__redline-label {
    flex-shrink: 0;
    font-weight: 700;
  }

  .row__redline-text {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .row__title {
    margin: 0;
    font-size: 0.98rem;
    font-weight: 600;
    line-height: 1.4;
    color: var(--text-primary);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    transition: color 200ms;
  }

  .row-card:hover .row__title {
    color: var(--accent);
  }

  .row__summary {
    margin: 0;
    font-size: 0.9rem;
    line-height: 1.58;
    color: var(--text-secondary);
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
  }

  .row__details {
    border-top: 1px solid var(--border-subtle);
    background: color-mix(in srgb, var(--surface-card) 88%, transparent);
  }

  .row__details-summary {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.75rem;
    padding: 0.55rem 0.85rem;
    font-size: 0.72rem;
    font-weight: 600;
    letter-spacing: 0.04em;
    color: var(--text-muted);
    cursor: pointer;
    list-style: none;
    user-select: none;
  }

  .row__details-summary::-webkit-details-marker {
    display: none;
  }

  .row__details-summary::after {
    content: '+';
    font-size: 0.9rem;
    line-height: 1;
    color: var(--text-dim);
  }

  .row__details[open] .row__details-summary::after {
    content: '−';
  }

  .row__stats {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 0.75rem;
    padding: 0 0.85rem 0.85rem;
  }

  .row__stat {
    display: flex;
    min-width: 0;
    flex-direction: column;
    gap: 0.12rem;
  }

  .row__stat-label {
    font-size: 0.6rem;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    color: var(--text-dim);
  }

  .row__stat-value {
    font-size: 0.78rem;
    font-weight: 500;
    color: var(--text-muted);
  }

  .row__stat-value--truncate {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  @media (max-width: 767px) {
    .row {
      gap: 0.8rem;
    }

    .row__stats {
      grid-template-columns: 1fr;
    }
  }
</style>
