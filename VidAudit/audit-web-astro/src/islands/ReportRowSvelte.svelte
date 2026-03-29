<script lang="ts">
  import { formatCompactCount, formatDurationShort, formatLearningValue } from '../lib/format';
  import { reportHref } from '../lib/paths';
  import { getReportCoverGrade, getReportIssueCount, getReportKindLabel, getReportSecondaryTitle, getReportTitle } from '../lib/report-list';
  import type { ReportListItem } from '../lib/report-types';
  import GradeBadge from './GradeBadgeSvelte.svelte';

  interface Props {
    item: ReportListItem;
    index?: number;
  }

  let { item, index = 0 }: Props = $props();

  let href = $derived(reportHref(item.vid));
  let title = $derived(getReportTitle(item));
  let secondaryTitle = $derived(getReportSecondaryTitle(item));
  let summary = $derived(item.oneliner || '暂无一句话结论。');
  let channel = $derived(item.channel || '未知频道');
  let coverGrade = $derived(getReportCoverGrade(item));
  let viewCountText = $derived(formatCompactCount(item.view_count));
  let durationText = $derived(formatDurationShort(item.duration));
  let isVideo = $derived(item.content_kind !== 'text');
  let thumbnailUrl = $derived(
    isVideo && item.vid ? `https://i.ytimg.com/vi/${item.vid}/default.jpg` : ''
  );
</script>

<a href={href} class="row">
  <div class="row__thumb">
    {#if thumbnailUrl}
      <img src={thumbnailUrl} alt={title} class="row__img" loading="lazy" referrerpolicy="no-referrer" />
    {:else}
      <div class="row__placeholder"></div>
    {/if}
    <span class="row__dur">{durationText}</span>
  </div>

  <GradeBadge value={item.score} size="sm" />

  <div class="row__main">
    <h3 class="row__title">{title}</h3>
    <p class="row__summary">{summary}</p>
  </div>

  <div class="row__stats">
    <div class="row__stat">
      <span class="row__stat-label">频道</span>
      <span class="row__stat-value">{channel}</span>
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
</a>

<style>
  .row {
    display: flex;
    align-items: center;
    gap: 1rem;
    padding: 0.75rem;
    border: 1px solid var(--border, #27272a);
    border-radius: var(--radius-lg, 12px);
    background: rgba(31, 37, 46, 0.76);
    transition: background-color 200ms, border-color 200ms;
    text-decoration: none;
    color: inherit;
  }

  .row:hover {
    background: rgba(40, 47, 58, 0.92);
    border-color: rgba(147, 163, 184, 0.28);
  }

  .row__thumb {
    position: relative;
    width: 6rem;
    height: 3.5rem;
    flex-shrink: 0;
    border-radius: var(--radius-md, 8px);
    overflow: hidden;
    background: rgba(24, 24, 27, 1);
  }

  .row__img {
    width: 100%;
    height: 100%;
    object-fit: cover;
  }

  .row__placeholder {
    width: 100%;
    height: 100%;
    background: linear-gradient(135deg, rgba(39,39,42,1), rgba(24,24,27,1));
  }

  .row__dur {
    position: absolute;
    bottom: 0.2rem;
    right: 0.2rem;
    padding: 0.08rem 0.3rem;
    border-radius: 3px;
    background: rgba(0, 0, 0, 0.8);
    font-family: var(--font-mono, monospace);
    font-size: 0.55rem;
    color: #fff;
  }

  .row__main {
    flex: 1;
    min-width: 0;
  }

  .row__title {
    margin: 0;
    font-size: 0.95rem;
    font-weight: 500;
    color: var(--text-primary, #fafafa);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    transition: color 200ms;
  }

  .row:hover .row__title {
    color: var(--accent, #3b82f6);
  }

  .row__summary {
    margin: 0.2rem 0 0;
    font-size: 0.82rem;
    color: var(--text-dim, #52525b);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .row__stats {
    display: none;
    align-items: center;
    gap: 2rem;
    flex-shrink: 0;
  }

  .row__stat {
    display: flex;
    flex-direction: column;
    align-items: flex-end;
    gap: 0.1rem;
    min-width: 5rem;
  }

  .row__stat-label {
    font-size: 0.6rem;
    text-transform: uppercase;
    color: var(--text-dim, #52525b);
  }

  .row__stat-value {
    font-size: 0.85rem;
    font-weight: 500;
    color: var(--text-secondary, #a1a1aa);
  }

  @media (min-width: 768px) {
    .row__stats {
      display: flex;
    }
  }
</style>
