<script lang="ts">
  import { onDestroy } from 'svelte';
  import type { SubtitleCue } from '../lib/report-types';
  import { playerState } from '../lib/player-time';

  interface Props {
    cues: SubtitleCue[];
  }

  let { cues }: Props = $props();

  let followMode = $state(false);
  let scrollContainer: HTMLDivElement | undefined = $state();
  let activeCueIndex = $state(-1);

  let safeCues = $derived(Array.isArray(cues) ? cues : []);
  let hasCues = $derived(safeCues.length > 0);

  let followTimer: ReturnType<typeof setInterval> | null = null;

  function findActiveCue(time: number): number {
    for (let i = safeCues.length - 1; i >= 0; i--) {
      if (time >= safeCues[i].startSec) return i;
    }
    return -1;
  }

  function startFollow() {
    stopFollow();
    followTimer = setInterval(() => {
      const idx = findActiveCue(playerState.currentTime);
      if (idx !== activeCueIndex) {
        activeCueIndex = idx;
        scrollToActive(idx);
      }
    }, 250);
  }

  function stopFollow() {
    if (followTimer) {
      clearInterval(followTimer);
      followTimer = null;
    }
    activeCueIndex = -1;
  }

  function scrollToActive(idx: number) {
    if (!scrollContainer || idx < 0) return;
    const el = scrollContainer.querySelector(`[data-cue-index="${idx}"]`);
    if (el) {
      el.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
  }

  function toggleFollow() {
    followMode = !followMode;
    if (followMode) {
      startFollow();
    } else {
      stopFollow();
    }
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
        <div
          class="subtitle-cue"
          class:is-active={followMode && activeCueIndex === i}
          data-cue-index={i}
        >
          <span class="subtitle-cue__time">{cue.timecode}</span>
          <p class="subtitle-cue__text">{cue.text}</p>
        </div>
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
    border-bottom: 1px solid rgba(126, 140, 160, 0.16);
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
    background: rgba(138, 164, 255, 0.16);
    color: #c7d2fe;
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
    border: 1px solid rgba(126, 140, 160, 0.18);
    border-radius: 4px;
    background: rgba(31, 37, 46, 0.76);
  }

  .subtitle-panel__follow-btn {
    padding: 0.3rem 0.65rem;
    border: 1px solid rgba(126, 140, 160, 0.22);
    border-radius: 6px;
    background: rgba(31, 37, 46, 0.76);
    font-size: 0.7rem;
    font-weight: 500;
    color: var(--text-secondary);
    cursor: pointer;
    transition: all 150ms;
  }

  .subtitle-panel__follow-btn:hover {
    border-color: rgba(147, 163, 184, 0.3);
    color: var(--text-primary);
    background: rgba(46, 54, 66, 0.92);
  }

  .subtitle-panel__follow-btn.is-active {
    border-color: rgba(167, 139, 250, 0.4);
    background: rgba(167, 139, 250, 0.12);
    color: #c4b5fd;
  }

  .subtitle-panel__scroll {
    flex: 1;
    overflow-y: auto;
    padding: 0.35rem 0.5rem;
  }

  .subtitle-cue {
    display: grid;
    grid-template-columns: 3rem minmax(0, 1fr);
    gap: 0.35rem;
    padding: 0.35rem 0.5rem;
    border-radius: 4px;
    transition: background-color 150ms;
    cursor: default;
  }

  .subtitle-cue:hover {
    background: rgba(54, 64, 78, 0.32);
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
    color: rgba(223, 229, 238, 0.92);
  }

  .subtitle-panel__empty {
    padding: 1rem;
    font-size: 0.85rem;
    color: rgba(113, 113, 122, 1);
    margin: 0;
  }
</style>
