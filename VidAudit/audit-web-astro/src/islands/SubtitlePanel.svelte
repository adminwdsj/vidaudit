<script lang="ts">
  import { onDestroy } from 'svelte';
  import { get } from 'svelte/store';
  import { playerState, seekTo } from '../lib/player-time';
  import type { SubtitleCue } from '../lib/report-types';

  interface Props {
    cues: SubtitleCue[];
    filename?: string;
    sourceCues?: SubtitleCue[];
    sourceFilename?: string;
  }

  const props = $props<Props>();

  let followMode = $state(false);
  let scrollContainer: HTMLDivElement | undefined = $state();
  let activeCueIndex = $state(-1);

  let safeCues = $derived(Array.isArray(props.cues) ? props.cues : []);
  let safeSourceCues = $derived(Array.isArray(props.sourceCues) ? props.sourceCues : []);
  let hasCues = $derived(safeCues.length > 0);
  let hasSourceCues = $derived(safeSourceCues.length > 0);
  let exportFilename = $derived(normalizeSrtFilename(props.filename));
  let sourceExportFilename = $derived(normalizeSrtFilename(props.sourceFilename));
  let unsubscribePlayerState: (() => void) | null = null;

  function normalizeSrtFilename(value: string | undefined): string {
    const base = String(value || 'subtitle')
      .trim()
      .replace(/\.srt$/i, '')
      .replace(/[\\/:*?"<>|]/g, '-')
      .replace(/\s+/g, ' ')
      .slice(0, 120)
      .trim();
    return `${base || 'subtitle'}.srt`;
  }

  function formatSrtTimestamp(value: number): string {
    const totalMs = Math.max(0, Math.round(Number(value || 0) * 1000));
    const hours = Math.floor(totalMs / 3_600_000);
    const minutes = Math.floor((totalMs % 3_600_000) / 60_000);
    const seconds = Math.floor((totalMs % 60_000) / 1000);
    const milliseconds = totalMs % 1000;

    return `${String(hours).padStart(2, '0')}:${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')},${String(milliseconds).padStart(3, '0')}`;
  }

  function wrapSrtLine(line: string, maxChars = 42): string[] {
    const words = String(line || '').trim().split(/\s+/).filter(Boolean);
    if (!words.length) return [];
    const lines: string[] = [];
    let current = '';
    for (const word of words) {
      const next = current ? `${current} ${word}` : word;
      if (current && next.length > maxChars) {
        lines.push(current);
        current = word;
      } else {
        current = next;
      }
    }
    if (current) lines.push(current);
    return lines;
  }

  function escapeSrtText(value: string): string {
    return String(value || '')
      .replace(/\r\n/g, '\n')
      .replace(/\r/g, '\n')
      .split('\n')
      .map((line) => line.trim())
      .filter(Boolean)
      .flatMap((line) => wrapSrtLine(line))
      .join('\n');
  }

  function buildSrtContent(cues: SubtitleCue[]): string {
    return cues
      .map((cue, index) => {
        const start = Math.max(0, Number(cue.startSec || 0));
        const nextStart = cues[index + 1]?.startSec;
        let end = Number(cue.endSec || 0);
        if (!Number.isFinite(end) || end <= start) {
          end = Number.isFinite(Number(nextStart)) && Number(nextStart) > start ? Number(nextStart) : start + 4;
        }
        const text = escapeSrtText(cue.text) || ' ';
        return `${index + 1}\n${formatSrtTimestamp(start)} --> ${formatSrtTimestamp(end)}\n${text}`;
      })
      .join('\n\n') + '\n';
  }

  function downloadTextFile(filename: string, content: string) {
    if (typeof window === 'undefined') return;
    const blob = new Blob([content], { type: 'application/x-subrip;charset=utf-8' });
    const url = window.URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.URL.revokeObjectURL(url);
  }

  function exportSrt(cues: SubtitleCue[], filename: string) {
    if (!cues.length) return;
    downloadTextFile(filename, buildSrtContent(cues));
  }

  function exportCurrentSrt() {
    exportSrt(safeCues, exportFilename);
  }

  function exportSourceSrt() {
    exportSrt(safeSourceCues, sourceExportFilename);
  }

  function findActiveCue(time: number): number {
    let fallbackIndex = -1;

    for (let i = 0; i < safeCues.length; i += 1) {
      const cue = safeCues[i];
      if (time >= cue.startSec) {
        fallbackIndex = i;
      }

      if (time >= cue.startSec && time < cue.endSec) {
        return i;
      }
    }

    return fallbackIndex;
  }

  function syncActiveCue(time: number) {
    const idx = findActiveCue(time);
    if (idx !== activeCueIndex) {
      activeCueIndex = idx;
      if (followMode) {
        scrollToActive(idx);
      }
    }
  }

  function startFollow() {
    stopFollow();
    syncActiveCue(get(playerState).currentTime);
    unsubscribePlayerState = playerState.subscribe((state) => {
      syncActiveCue(state.currentTime);
    });
  }

  function stopFollow() {
    unsubscribePlayerState?.();
    unsubscribePlayerState = null;
    activeCueIndex = -1;
  }

  function getOffsetTopWithinContainer(container: HTMLElement, element: HTMLElement) {
    const containerRect = container.getBoundingClientRect();
    const elementRect = element.getBoundingClientRect();

    return elementRect.top - containerRect.top + container.scrollTop - container.clientTop;
  }

  function scrollToActive(idx: number) {
    if (!scrollContainer || idx < 0) return;

    const el = scrollContainer.querySelector<HTMLElement>(`[data-cue-index="${idx}"]`);
    if (!el) return;

    const targetTop = getOffsetTopWithinContainer(scrollContainer, el)
      - (scrollContainer.clientHeight - el.offsetHeight) / 2;
    const maxTop = Math.max(0, scrollContainer.scrollHeight - scrollContainer.clientHeight);
    const nextTop = Math.min(Math.max(targetTop, 0), maxTop);

    if (Math.abs(scrollContainer.scrollTop - nextTop) < 1) return;

    scrollContainer.scrollTo({
      top: nextTop,
      behavior: 'smooth'
    });
  }

  function toggleFollow() {
    followMode = !followMode;
    if (followMode) {
      startFollow();
    } else {
      stopFollow();
    }
  }

  function attachScrollContainer(node: HTMLDivElement) {
    scrollContainer = node;

    return () => {
      if (scrollContainer === node) {
        scrollContainer = undefined;
      }
    };
  }

  function handleCueClick(index: number, cue: SubtitleCue) {
    activeCueIndex = index;
    seekTo(cue.startSec);
    scrollToActive(index);
  }

  onDestroy(() => {
    stopFollow();
  });
</script>

<div class="subtitle-panel">
  <div class="subtitle-panel__header">
    <div class="subtitle-panel__title-row">
      <span class="subtitle-panel__icon">Aa</span>
      <h3 class="subtitle-panel__title">字幕</h3>
      <span class="subtitle-panel__count">{safeCues.length}</span>
    </div>
    <div class="subtitle-panel__actions">
      <button
        type="button"
        class="subtitle-panel__export-btn"
        onclick={exportCurrentSrt}
        disabled={!hasCues}
        title="导出当前中文字幕为标准 SRT 文件"
      >
        导出中文 SRT
      </button>
      <button
        type="button"
        class="subtitle-panel__export-btn"
        onclick={exportSourceSrt}
        disabled={!hasSourceCues}
        title="导出英文字幕为标准 SRT 文件"
      >
        导出英文 SRT
      </button>
      <button
        type="button"
        class={['subtitle-panel__follow-btn', followMode && 'is-active']}
        onclick={toggleFollow}
      >
        {followMode ? '跟随中' : '跟随播放'}
      </button>
    </div>
  </div>

  {#if hasCues}
    <div class="subtitle-panel__scroll custom-scrollbar" {@attach attachScrollContainer}>
      {#each safeCues as cue, i (cue.index)}
        <button
          type="button"
          class={['subtitle-cue', activeCueIndex === i && 'is-active']}
          data-cue-index={i}
          onclick={() => handleCueClick(i, cue)}
          aria-label={`跳转到 ${cue.timecode}`}
        >
          <span class="subtitle-cue__time">{cue.timecode}</span>
          <p class="subtitle-cue__text">{cue.text}</p>
        </button>
      {/each}
    </div>
  {:else}
    <p class="subtitle-panel__empty">暂无字幕数据</p>
  {/if}
</div>

<style>
  .subtitle-panel {
    display: flex;
    flex-direction: column;
    height: 100%;
    min-height: 0;
    overflow: hidden;
  }

  .subtitle-panel__header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.5rem;
    padding: 0.85rem 1rem;
    border-bottom: 1px solid var(--border-subtle);
    flex-shrink: 0;
  }

  .subtitle-panel__title-row {
    display: flex;
    align-items: center;
    gap: 0.5rem;
  }

  .subtitle-panel__icon {
    width: 1.25rem;
    height: 1.25rem;
    border-radius: 4px;
    background: var(--accent-soft);
    color: var(--accent);
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 0.6rem;
    font-weight: 700;
  }

  .subtitle-panel__title {
    margin: 0;
    font-size: 0.875rem;
    font-weight: 600;
    color: var(--text-primary);
  }

  .subtitle-panel__count {
    font-family: var(--font-mono);
    font-size: 0.7rem;
    color: var(--text-muted);
    padding: 0.1rem 0.4rem;
    border: 1px solid var(--border-subtle);
    border-radius: 4px;
    background: color-mix(in srgb, var(--surface-card) 88%, transparent);
  }

  .subtitle-panel__actions {
    display: flex;
    flex-wrap: wrap;
    justify-content: flex-end;
    gap: 0.4rem;
  }

  .subtitle-panel__follow-btn,
  .subtitle-panel__export-btn {
    padding: 0.3rem 0.65rem;
    border: 1px solid var(--border);
    border-radius: 6px;
    background: var(--surface-card);
    font-size: 0.7rem;
    font-weight: 500;
    color: var(--text-secondary);
    cursor: pointer;
    transition: all 150ms;
  }

  .subtitle-panel__follow-btn:hover,
  .subtitle-panel__export-btn:hover {
    border-color: var(--text-dim);
    color: var(--text-primary);
    background: color-mix(in srgb, var(--surface-card-hover) 78%, transparent);
  }

  .subtitle-panel__follow-btn:disabled,
  .subtitle-panel__export-btn:disabled {
    cursor: not-allowed;
    opacity: 0.45;
  }

  .subtitle-panel__follow-btn.is-active {
    border-color: var(--accent-strong);
    background: var(--accent-soft);
    color: var(--accent);
  }

  .subtitle-panel__export-btn {
    border-color: color-mix(in srgb, var(--accent-strong) 48%, var(--border) 52%);
    color: var(--accent);
  }

  .subtitle-panel__scroll {
    flex: 1;
    overflow-y: auto;
    overscroll-behavior: contain;
    padding: 0.35rem 0.5rem;
  }

  .subtitle-cue {
    display: grid;
    width: 100%;
    border: 0;
    grid-template-columns: 3rem minmax(0, 1fr);
    gap: 0.35rem;
    padding: 0.35rem 0.5rem;
    border-radius: 4px;
    transition: background-color 150ms, transform 150ms;
    background: transparent;
    cursor: pointer;
    text-align: left;
  }

  .subtitle-cue:hover {
    background: color-mix(in srgb, var(--surface-card-hover) 72%, transparent);
  }

  .subtitle-cue.is-active {
    background: var(--accent-soft);
  }

  .subtitle-cue.is-active .subtitle-cue__text {
    color: var(--text-primary);
    font-weight: 500;
  }

  .subtitle-cue__time {
    font-family: var(--font-mono);
    font-size: 0.68rem;
    color: var(--text-muted);
    padding-top: 0.1rem;
    text-align: right;
  }

  .subtitle-cue.is-active .subtitle-cue__time {
    color: var(--accent);
  }

  .subtitle-cue__text {
    margin: 0;
    font-size: 0.82rem;
    line-height: 1.55;
    color: var(--text-secondary);
  }

  .subtitle-panel__empty {
    padding: 1rem;
    font-size: 0.85rem;
    color: var(--text-muted);
    margin: 0;
  }
</style>
