<script lang="ts">
  import { onDestroy } from 'svelte';
  import type { SubtitleCue } from '../lib/report-types';
  import { playerState, seekTo } from '../lib/player-time';

  interface Props {
    cues: SubtitleCue[];
  }

  const props = $props<Props>();

  let followMode = $state(false);
  let scrollContainer: HTMLDivElement | undefined = $state();
  let activeCueIndex = $state(-1);

  let safeCues = $derived.by(() => Array.isArray(props.cues) ? props.cues : []);
  let hasCues = $derived.by(() => safeCues.length > 0);

  let currentPlayerVersion = $derived(playerState.version);
  let currentPlayerTime = $derived(playerState.currentTime);
  let followTimer: ReturnType<typeof setInterval> | null = null;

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
    syncActiveCue(playerState.currentTime);
    followTimer = setInterval(() => {
      syncActiveCue(playerState.currentTime);
    }, 120);
  }

  function stopFollow() {
    if (followTimer) {
      clearInterval(followTimer);
      followTimer = null;
    }
    activeCueIndex = -1;
  }

  function getOffsetTopWithinContainer(container: HTMLElement, element: HTMLElement) {
    let top = element.offsetTop;
    let current = element.offsetParent;

    while (current && current instanceof HTMLElement && current !== container) {
      top += current.offsetTop;
      current = current.offsetParent;
    }

    return top;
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

  function handleCueClick(index: number, cue: SubtitleCue) {
    activeCueIndex = index;
    seekTo(cue.startSec);
    scrollToActive(index);
  }

  $effect(() => {
    currentPlayerVersion;
    if (!followMode) return;
    syncActiveCue(currentPlayerTime);
  });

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
    <button
      type="button"
      class="subtitle-panel__follow-btn"
      class:is-active={followMode}
      onclick={toggleFollow}
    >
      {followMode ? '跟随中' : '跟随播放'}
    </button>
  </div>

  {#if hasCues}
    <div class="subtitle-panel__scroll custom-scrollbar" bind:this={scrollContainer}>
      {#each safeCues as cue, i (cue.index)}
        <button
          type="button"
          class="subtitle-cue"
          class:is-active={activeCueIndex === i}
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
    border-bottom: 1px solid var(--border-subtle, rgba(39, 39, 42, 0.5));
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
    background: var(--accent-soft, rgba(167, 139, 250, 0.15));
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
    color: var(--text-primary, #fafafa);
  }

  .subtitle-panel__count {
    font-family: var(--font-mono, monospace);
    font-size: 0.7rem;
    color: var(--text-muted);
    padding: 0.1rem 0.4rem;
    border: 1px solid var(--border-subtle, rgba(39, 39, 42, 0.5));
    border-radius: 4px;
    background: var(--surface-card, rgba(24, 24, 27, 0.5));
  }

  .subtitle-panel__follow-btn {
    padding: 0.3rem 0.65rem;
    border: 1px solid var(--border, rgba(39, 39, 42, 0.8));
    border-radius: 6px;
    background: var(--surface-card, rgba(24, 24, 27, 0.5));
    font-size: 0.7rem;
    font-weight: 500;
    color: rgba(161, 161, 170, 1);
    cursor: pointer;
    transition: all 150ms;
  }

  .subtitle-panel__follow-btn:hover {
    border-color: var(--text-dim);
    color: var(--text-primary);
    background: var(--surface-card-hover, rgba(39, 39, 42, 0.6));
  }

  .subtitle-panel__follow-btn.is-active {
    border-color: var(--accent-strong, rgba(167, 139, 250, 0.4));
    background: var(--accent-soft, rgba(167, 139, 250, 0.12));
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
    background: rgba(39, 39, 42, 0.35);
  }

  .subtitle-cue.is-active {
    background: rgba(167, 139, 250, 0.08);
  }

  .subtitle-cue.is-active .subtitle-cue__text {
    color: var(--text-primary, #fafafa);
    font-weight: 500;
  }

  .subtitle-cue__time {
    font-family: var(--font-mono, monospace);
    font-size: 0.68rem;
    color: rgba(113, 113, 122, 1);
    padding-top: 0.1rem;
    text-align: right;
  }

  .subtitle-cue.is-active .subtitle-cue__time {
    color: #a78bfa;
  }

  .subtitle-cue__text {
    margin: 0;
    font-size: 0.82rem;
    line-height: 1.55;
    color: rgba(212, 212, 216, 0.9);
  }

  .subtitle-panel__empty {
    padding: 1rem;
    font-size: 0.85rem;
    color: rgba(113, 113, 122, 1);
    margin: 0;
  }
</style>
