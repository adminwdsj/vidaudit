<script lang="ts">
  import { formatCompactCount, formatDurationShort, formatLearningValue, formatRelativeTime } from '../lib/format';
  import { reportHref } from '../lib/paths';
  import {
    buildReportDecisionTags,
    getReportCoverGrade,
    getReportIssueCount,
    getReportKindLabel,
    getReportPlainSummary,
    getReportPrimaryDecision,
    getReportRedlineSummary,
    getReportSecondaryTitle,
    getReportTitle,
    hasReportRedlineRisk,
  } from '../lib/report-list';
  import type { ReportListItem } from '../lib/report-types';
  import GradeBadge from './GradeBadgeSvelte.svelte';

  interface Props {
    item: ReportListItem;
  }

  let { item }: Props = $props();

  let href = $derived(reportHref(item.vid));
  let title = $derived(getReportTitle(item));
  let secondaryTitle = $derived(getReportSecondaryTitle(item));
  let summary = $derived(getReportPlainSummary(item));
  let channel = $derived(String(item.channel || '').trim() || '未知频道');
  let coverGrade = $derived(getReportCoverGrade(item));
  let issueCount = $derived(getReportIssueCount(item));
  let kindLabel = $derived(getReportKindLabel(item));
  let decision = $derived(getReportPrimaryDecision(item));
  let decisionTags = $derived.by(() => buildReportDecisionTags(item).slice(0, 2));
  let hasRedlineRisk = $derived(hasReportRedlineRisk(item));
  let redlineSummary = $derived(getReportRedlineSummary(item));
  let durationText = $derived(formatDurationShort(item.duration));
  let viewCountText = $derived(formatCompactCount(item.view_count));
  let dailyViewsText = $derived(formatCompactCount(item.daily_views));
  let learningText = $derived(formatLearningValue(item.learning_value));
  let audienceText = $derived(String(item.audience || '').trim());
  let generatedTimeText = $derived(formatRelativeTime(item.report_generated_at || item.submitted_at));
  let isVideo = $derived(item.content_kind !== 'text');
  let thumbnailUrl = $derived.by(() => (isVideo && item.vid ? `https://i.ytimg.com/vi/${item.vid}/hqdefault.jpg` : ''));
  let shouldShowDuration = $derived.by(() => isVideo && durationText !== '—');
  let placeholderTitle = $derived.by(() => (isVideo ? '缩略图暂不可用' : '文本样本'));
  let placeholderDesc = $derived.by(() => (isVideo ? '先看评分和结论，也能直接读完整报告。' : '更适合先看结构、台词和信息组织。'));
</script>

<article class="card">
  <a href={href} class="card__link" aria-label={`打开报告：${title}`}>
    <div class="card__media">
      {#if thumbnailUrl}
        <img src={thumbnailUrl} alt={title} class="card__img" loading="lazy" referrerpolicy="no-referrer" />
        <div class="card__media-scrim" aria-hidden="true"></div>
      {:else}
        <div class="card__placeholder" aria-hidden="true">
          <span class="card__placeholder-kicker">{kindLabel}</span>
          <strong class="card__placeholder-title">{placeholderTitle}</strong>
          <span class="card__placeholder-desc">{placeholderDesc}</span>
        </div>
      {/if}

      <div class="card__media-top">
        <span class="card__chip card__chip--kind">{kindLabel}</span>
        {#if generatedTimeText}
          <span class="card__chip card__chip--fresh">{generatedTimeText}</span>
        {/if}
        <span class="card__chip card__chip--vid">{item.vid}</span>
      </div>

      <div class="card__media-bottom">
        {#if shouldShowDuration}
          <span class="card__chip card__chip--duration">{durationText}</span>
        {:else}
          <span class="card__chip card__chip--duration">{kindLabel}报告</span>
        {/if}
        <div class="card__grade">
          <GradeBadge value={item.score} size="md" />
        </div>
      </div>
    </div>

    <div class="card__body">
      <div class="card__headline">
        <div class="card__eyebrow">
          <span class="card__channel">{channel}</span>
          <span class="card__decision">{decision}</span>
        </div>

        <h3 class="card__title">{title}</h3>

        {#if secondaryTitle}
          <p class="card__subtitle">{secondaryTitle}</p>
        {/if}
      </div>

      {#if decisionTags.length > 0}
        <div class="card__tags" aria-label="报告推荐标签">
          {#each decisionTags as tag (tag.label)}
            <span class="card__tag" data-tone={tag.tone}>{tag.label}</span>
          {/each}
        </div>
      {/if}

      {#if hasRedlineRisk}
        <p class="card__redline">
          <span class="card__redline-label">红线风险</span>
          <span class="card__redline-text">{redlineSummary || '疑似踩到中国平台审核红线，建议打开报告查看详情。'}</span>
        </p>
      {/if}

      <p class="card__summary">{summary}</p>

      {#if audienceText}
        <p class="card__audience">
          <span class="card__audience-label">适配受众</span>
          <span class="card__audience-value">{audienceText}</span>
        </p>
      {/if}

      <dl class="card__stats" aria-label="报告关键指标">
        <div class="card__stat">
          <dt class="card__stat-label">播放量</dt>
          <dd class="card__stat-value">{viewCountText}</dd>
        </div>
        <div class="card__stat">
          <dt class="card__stat-label">日均播放</dt>
          <dd class="card__stat-value">{dailyViewsText}</dd>
        </div>
        <div class="card__stat">
          <dt class="card__stat-label">封面评级</dt>
          <dd class="card__stat-value">{coverGrade}</dd>
        </div>
        <div class="card__stat">
          <dt class="card__stat-label">问题数</dt>
          <dd class="card__stat-value">{issueCount}</dd>
        </div>
      </dl>

      <div class="card__footer">
        <span class="card__footer-pill">学习价值 · {learningText}</span>
        <span class="card__footer-link">打开报告</span>
      </div>
    </div>
  </a>
</article>

<style>
  .card {
    height: 100%;
    min-width: 0;
  }

  .card__link {
    position: relative;
    display: grid;
    grid-template-rows: auto 1fr;
    min-height: 100%;
    border: 1px solid var(--panel-border);
    border-radius: var(--radius-xl);
    background: linear-gradient(
      180deg,
      color-mix(in srgb, var(--surface-card) 96%, transparent),
      color-mix(in srgb, var(--surface-container-low) 90%, var(--surface))
    );
    overflow: hidden;
    text-decoration: none;
    color: inherit;
    transition:
      transform 180ms cubic-bezier(0.32, 0.72, 0, 1),
      border-color 180ms cubic-bezier(0.32, 0.72, 0, 1),
      background-color 180ms cubic-bezier(0.32, 0.72, 0, 1),
      box-shadow 180ms cubic-bezier(0.32, 0.72, 0, 1);
  }

  .card:hover .card__link {
    transform: translateY(-2px);
    border-color: var(--panel-border-strong);
    background: linear-gradient(
      180deg,
      color-mix(in srgb, var(--surface-card-hover) 94%, transparent),
      color-mix(in srgb, var(--surface-container) 90%, var(--surface-dim))
    );
    box-shadow: var(--panel-shadow);
  }

  .card__media {
    position: relative;
    aspect-ratio: 16 / 9;
    overflow: hidden;
    background: color-mix(in srgb, var(--surface-container) 88%, var(--surface-dim));
    border-bottom: 1px solid var(--border-subtle);
  }

  .card__img,
  .card__placeholder {
    width: 100%;
    height: 100%;
  }

  .card__img {
    object-fit: cover;
    transition: transform 420ms cubic-bezier(0.2, 0.8, 0.2, 1);
  }

  .card:hover .card__img {
    transform: scale(1.035);
  }

  .card__media-scrim {
    position: absolute;
    inset: 0;
    background: linear-gradient(
      180deg,
      rgba(10, 10, 12, 0.12) 0%,
      rgba(10, 10, 12, 0) 34%,
      rgba(10, 10, 12, 0.38) 100%
    );
    pointer-events: none;
  }

  .card__placeholder {
    display: flex;
    flex-direction: column;
    justify-content: flex-end;
    gap: 0.38rem;
    padding: 1rem;
    background:
      linear-gradient(180deg, rgba(9, 12, 18, 0.04), rgba(9, 12, 18, 0.24)),
      linear-gradient(135deg, color-mix(in srgb, var(--accent) 12%, var(--surface-container)), color-mix(in srgb, var(--surface-container-high) 88%, var(--surface-dim)));
  }

  .card__placeholder-kicker,
  .card__chip,
  .card__stat-label {
    font-family: var(--font-mono);
  }

  .card__placeholder-kicker {
    font-size: 0.68rem;
    letter-spacing: 0.12em;
    text-transform: uppercase;
    color: var(--text-muted);
  }

  .card__placeholder-title {
    font-size: 1.08rem;
    line-height: 1.25;
    letter-spacing: -0.04em;
    color: var(--text-primary);
  }

  .card__placeholder-desc {
    max-width: 26ch;
    font-size: 0.82rem;
    line-height: 1.65;
    color: var(--text-secondary);
  }

  .card__media-top,
  .card__media-bottom {
    position: absolute;
    left: 0;
    right: 0;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.6rem;
    padding: 0.85rem;
    pointer-events: none;
  }

  .card__media-top {
    top: 0;
    align-items: flex-start;
    justify-content: flex-start;
    flex-wrap: wrap;
  }

  .card__media-bottom {
    bottom: 0;
    align-items: flex-end;
  }

  .card__chip {
    display: inline-flex;
    align-items: center;
    min-height: 1.7rem;
    max-width: 100%;
    padding: 0 0.52rem;
    border: 1px solid rgba(255, 255, 255, 0.12);
    background: rgba(15, 17, 20, 0.54);
    backdrop-filter: blur(8px);
    font-size: 0.66rem;
    letter-spacing: 0.08em;
    color: rgba(255, 248, 240, 0.94);
    white-space: nowrap;
  }

  .card__chip--fresh {
    border-color: color-mix(in srgb, var(--success) 32%, rgba(255, 255, 255, 0.14));
    background: color-mix(in srgb, var(--success) 18%, rgba(15, 17, 20, 0.62));
    letter-spacing: 0.04em;
  }

  .card__chip--vid {
    margin-left: auto;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .card__chip--duration {
    color: rgba(255, 248, 240, 0.84);
  }

  .card__grade {
    flex-shrink: 0;
    pointer-events: none;
  }

  .card__body {
    display: grid;
    align-content: start;
    gap: 0.8rem;
    padding: 1rem;
  }

  .card__headline {
    display: grid;
    gap: 0.42rem;
    min-width: 0;
  }

  .card__eyebrow {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 0.6rem;
    min-width: 0;
  }

  .card__channel {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    font-size: 0.73rem;
    color: var(--text-muted);
  }

  .card__decision {
    flex-shrink: 0;
    padding: 0.16rem 0.46rem;
    border: 1px solid color-mix(in srgb, var(--accent) 18%, var(--border));
    background: color-mix(in srgb, var(--accent) 8%, var(--surface-card));
    font-size: 0.7rem;
    font-weight: 600;
    color: var(--text-primary);
  }

  .card__title {
    margin: 0;
    font-size: 1.08rem;
    font-weight: 700;
    line-height: 1.32;
    letter-spacing: -0.05em;
    color: var(--text-primary);
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
    transition: color 180ms cubic-bezier(0.32, 0.72, 0, 1);
  }

  .card:hover .card__title {
    color: color-mix(in srgb, var(--accent) 78%, var(--text-primary));
  }

  .card__subtitle {
    margin: 0;
    font-size: 0.76rem;
    line-height: 1.58;
    color: var(--text-dim);
    display: -webkit-box;
    -webkit-line-clamp: 1;
    -webkit-box-orient: vertical;
    overflow: hidden;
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

  .card__redline {
    display: flex;
    flex-direction: column;
    gap: 0.24rem;
    margin: 0;
    padding: 0.64rem 0.72rem;
    border: 1px solid color-mix(in srgb, var(--danger, #ef4444) 28%, var(--border));
    background: color-mix(in srgb, var(--danger, #ef4444) 9%, var(--surface-card));
    color: color-mix(in srgb, var(--danger, #ef4444) 82%, var(--text-primary));
  }

  .card__redline-label {
    font-size: 0.72rem;
    font-weight: 800;
    letter-spacing: 0.05em;
  }

  .card__redline-text {
    font-size: 0.8rem;
    line-height: 1.55;
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
  }

  .card__summary {
    margin: 0;
    min-height: 0;
    font-size: 0.9rem;
    line-height: 1.78;
    color: var(--text-secondary);
    display: -webkit-box;
    -webkit-line-clamp: 3;
    -webkit-box-orient: vertical;
    overflow: hidden;
  }

  .card__audience {
    display: flex;
    flex-direction: column;
    gap: 0.18rem;
    margin: 0;
    padding: 0.72rem 0.8rem;
    border: 1px solid var(--border-subtle);
    background: color-mix(in srgb, var(--surface-container-low) 88%, transparent);
  }

  .card__audience-label {
    font-size: 0.65rem;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--text-dim);
  }

  .card__audience-value {
    font-size: 0.84rem;
    line-height: 1.6;
    color: var(--text-primary);
  }

  .card__stats {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 0.7rem;
    margin: 0;
    padding: 0;
  }

  .card__stat {
    min-width: 0;
    padding: 0.72rem 0.76rem;
    border: 1px solid var(--border-subtle);
    background: color-mix(in srgb, var(--surface-container-low) 90%, transparent);
  }

  .card__stat-label {
    font-size: 0.62rem;
    letter-spacing: 0.1em;
    text-transform: uppercase;
    color: var(--text-dim);
  }

  .card__stat-value {
    margin: 0.18rem 0 0;
    font-size: 0.92rem;
    font-weight: 600;
    color: var(--text-primary);
  }

  .card__footer {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.7rem;
    padding-top: 0.2rem;
    border-top: 1px solid var(--border-subtle);
  }

  .card__footer-pill {
    display: inline-flex;
    align-items: center;
    min-height: 1.8rem;
    padding: 0 0.62rem;
    border: 1px solid var(--border-subtle);
    background: color-mix(in srgb, var(--surface-container-low) 94%, transparent);
    font-size: 0.72rem;
    color: var(--text-secondary);
  }

  .card__footer-link {
    display: inline-flex;
    align-items: center;
    gap: 0.36rem;
    font-size: 0.76rem;
    font-weight: 600;
    color: var(--text-primary);
  }

  .card__footer-link::after {
    content: '↗';
    font-size: 0.86rem;
    color: var(--text-muted);
    transition: transform 180ms cubic-bezier(0.32, 0.72, 0, 1), color 180ms cubic-bezier(0.32, 0.72, 0, 1);
  }

  .card:hover .card__footer-link::after {
    transform: translate(1px, -1px);
    color: var(--text-primary);
  }

  @media (max-width: 767px) {
    .card__media-top,
    .card__media-bottom {
      padding: 0.72rem;
    }

    .card__body {
      padding: 0.9rem;
    }

    .card__eyebrow,
    .card__footer {
      flex-direction: column;
      align-items: flex-start;
    }
  }
</style>
