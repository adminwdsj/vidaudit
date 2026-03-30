<script lang="ts">
  import { onMount, onDestroy } from 'svelte';
  import type { TimelineMarker, HeatmapPoint } from '../lib/report-types';
  import { playerState, seekTo } from '../lib/player-time';

  interface Props {
    markers: TimelineMarker[];
    duration?: number;
    heatmapPoints?: HeatmapPoint[];
  }

  let { markers, duration, heatmapPoints }: Props = $props();

  let canvasEl: HTMLCanvasElement | undefined = $state();
  let hoveredTime = $state(-1);
  let selectedIndex = $state(-1);
  let containerWidth = $state(0);

  let safeMarkers = $derived(Array.isArray(markers) ? markers : []);
  let safePoints = $derived(Array.isArray(heatmapPoints) ? heatmapPoints : []);
  let hasRealHeatmap = $derived(safePoints.length > 10);

  let totalDuration = $derived.by(() => {
    const explicit = Number(duration);
    if (Number.isFinite(explicit) && explicit > 0) return explicit;
    if (hasRealHeatmap) {
      const last = safePoints[safePoints.length - 1];
      if (last) return last.end_time;
    }
    let max = 0;
    for (const m of safeMarkers) {
      if (Number.isFinite(m.endSec) && m.endSec > max) max = m.endSec;
    }
    return max > 0 ? max : 1;
  });

  let playheadPercent = $derived(
    totalDuration > 0 ? Math.min(100, ($playerState.currentTime / totalDuration) * 100) : 0
  );

  function clamp01(n: number) {
    if (!Number.isFinite(n)) return 0;
    return Math.max(0, Math.min(1, n));
  }

  function computeP95(values: number[]) {
    if (!values.length) return 0;
    const sorted = values.slice().sort((a, b) => a - b);
    return sorted[Math.floor((sorted.length - 1) * 0.95)] || 0;
  }

  function sampleHeatColor(t: number): string {
    const stops: [number, [number, number, number]][] = [
      [0.0,  [24, 24, 30]],
      [0.15, [40, 50, 65]],
      [0.35, [45, 110, 130]],
      [0.55, [60, 180, 170]],
      [0.75, [140, 220, 200]],
      [1.0,  [240, 250, 255]],
    ];
    const x = clamp01(t);

    for (let i = 1; i < stops.length; i++) {
      if (x <= stops[i][0]) {
        const l = stops[i - 1];
        const r = stops[i];
        const p = (x - l[0]) / (r[0] - l[0] || 1);
        const rr = Math.round(l[1][0] + (r[1][0] - l[1][0]) * p);
        const gg = Math.round(l[1][1] + (r[1][1] - l[1][1]) * p);
        const bb = Math.round(l[1][2] + (r[1][2] - l[1][2]) * p);
        return `rgba(${rr}, ${gg}, ${bb}, 0.95)`;
      }
    }

    return 'rgba(240, 250, 255, 0.95)';
  }

  function drawCanvas() {
    if (!canvasEl || !hasRealHeatmap) return;
    const ctx = canvasEl.getContext('2d');
    if (!ctx) return;

    const rect = canvasEl.parentElement?.getBoundingClientRect();
    if (!rect) return;

    const dpr = window.devicePixelRatio || 1;
    const w = rect.width;
    const h = 38;
    canvasEl.width = w * dpr;
    canvasEl.height = h * dpr;
    canvasEl.style.width = `${w}px`;
    canvasEl.style.height = `${h}px`;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    containerWidth = w;

    ctx.clearRect(0, 0, w, h);

    const values = safePoints.map((p) => Number(p.value) || 0).filter((v) => v > 0);
    const p95 = computeP95(values);
    const scale = p95 > 0 ? p95 : Math.max(...values, 1);

    const minBarH = 3;
    const drawableH = h - 2;

    for (let j = 0; j < safePoints.length; j++) {
      const x0 = (j / safePoints.length) * w;
      const x1 = ((j + 1) / safePoints.length) * w;
      const barW = Math.max(1, x1 - x0);
      const val = Number(safePoints[j].value) || 0;
      const norm = clamp01(val / scale);
      const barH = minBarH + norm * (drawableH - minBarH);
      const y = h - barH;

      ctx.fillStyle = sampleHeatColor(norm);
      ctx.fillRect(x0, y, barW, barH);
    }

    ctx.fillStyle = 'rgba(100, 116, 139, 0.26)';
    ctx.fillRect(0, h - 1, w, 1);

    drawMarkerOverlays(ctx, w, h);
  }

  function drawMarkerOverlays(ctx: CanvasRenderingContext2D, w: number, h: number) {
    if (!safeMarkers.length || totalDuration <= 0) return;

    for (const m of safeMarkers) {
      const x0 = (m.startSec / totalDuration) * w;
      const x1 = (m.endSec / totalDuration) * w;
      const mw = Math.max(2, x1 - x0);

      if (m.kind === 'highlight') {
        ctx.fillStyle = 'rgba(250, 204, 21, 0.22)';
        ctx.fillRect(x0, 0, mw, h);

        ctx.fillStyle = 'rgba(250, 204, 21, 0.85)';
        ctx.fillRect(x0, 0, mw, 3);
        ctx.fillRect(x0, h - 3, mw, 3);

        ctx.fillStyle = 'rgba(250, 204, 21, 0.85)';
        ctx.fillRect(x0, 0, 2, h);
        ctx.fillRect(x0 + mw - 2, 0, 2, h);
      } else if (m.kind === 'warning') {
        ctx.fillStyle = 'rgba(100, 120, 180, 0.15)';
        ctx.fillRect(x0, 0, mw, h);

        ctx.fillStyle = 'rgba(100, 120, 180, 0.85)';
        ctx.fillRect(x0, h - 3, mw, 3);

        ctx.fillStyle = 'rgba(100, 120, 180, 0.65)';
        for (let dy = 0; dy < h; dy += 6) {
          ctx.fillRect(x0, dy, 2, 3);
          ctx.fillRect(x0 + mw - 2, dy, 2, 3);
        }
      } else {
        ctx.fillStyle = 'rgba(161, 161, 170, 0.25)';
        ctx.fillRect(x0, h - 2, mw, 2);
      }
    }
  }

  function formatTime(sec: number) {
    const s = Math.max(0, Math.floor(sec));
    const m = Math.floor(s / 60);
    const r = s % 60;
    return `${String(m).padStart(2, '0')}:${String(r).padStart(2, '0')}`;
  }

  function handleTrackClick(e: MouseEvent) {
    const target = e.currentTarget as HTMLElement;
    const rect = target.getBoundingClientRect();
    const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    seekTo(ratio * totalDuration);
  }

  function handleTrackMove(e: MouseEvent) {
    const target = e.currentTarget as HTMLElement;
    const rect = target.getBoundingClientRect();
    const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    hoveredTime = ratio * totalDuration;
  }

  function handleTrackLeave() {
    hoveredTime = -1;
  }

  function findMarkerAt(time: number): TimelineMarker | null {
    for (const m of safeMarkers) {
      if (time >= m.startSec && time <= m.endSec) return m;
    }
    return null;
  }

  let hoveredMarker = $derived(hoveredTime >= 0 ? findMarkerAt(hoveredTime) : null);
  let hoverPercent = $derived(
    hoveredTime >= 0 && totalDuration > 0 ? (hoveredTime / totalDuration) * 100 : -1
  );

  let resizeObserver: ResizeObserver | null = null;

  onMount(() => {
    if (hasRealHeatmap) {
      drawCanvas();
      resizeObserver = new ResizeObserver(() => drawCanvas());
      if (canvasEl?.parentElement) resizeObserver.observe(canvasEl.parentElement);
    }
  });

  onDestroy(() => {
    resizeObserver?.disconnect();
  });

  $effect(() => {
    if (hasRealHeatmap && canvasEl) drawCanvas();
  });
</script>

<div class="hm">
  <div class="hm__header">
    {#if hoveredTime >= 0}
      <span class="hm__time hm__time--hover">{formatTime(hoveredTime)}</span>
      {#if hoveredMarker}
        <span class="hm__hover-tag">{hoveredMarker.label}</span>
      {/if}
    {:else}
      <span class="hm__time">{formatTime($playerState.currentTime)}</span>
    {/if}
    <span class="hm__sep">/</span>
    <span class="hm__dur">{formatTime(totalDuration)}</span>
    {#if $playerState.isPlaying}
      <span class="hm__live">LIVE</span>
    {/if}
  </div>

  <!-- svelte-ignore a11y_click_events_have_key_events -->
  <!-- svelte-ignore a11y_no_static_element_interactions -->
  <div
    class="hm__track"
    onclick={handleTrackClick}
    onmousemove={handleTrackMove}
    onmouseleave={handleTrackLeave}
  >
    {#if hasRealHeatmap}
      <canvas class="hm__canvas" bind:this={canvasEl}></canvas>
    {:else}
      <div class="hm__empty-msg">暂无 YouTube 热力图数据</div>
    {/if}

    {#if totalDuration > 0}
      <div class="hm__playhead" style="left: {playheadPercent}%;"></div>
    {/if}

    {#if hoverPercent >= 0}
      <div class="hm__crosshair" style="left: {hoverPercent}%;"></div>
      <div class="hm__float-tip" style="left: {hoverPercent}%;">
        <span>{formatTime(hoveredTime)}</span>
        {#if hoveredMarker}
          <span class="hm__float-label">{hoveredMarker.label}</span>
        {/if}
      </div>
    {/if}
  </div>
</div>

<style>
  .hm {
    padding: 0.5rem 0.75rem 0.65rem;
    border-top: 1px solid var(--border-subtle);
    background: color-mix(in srgb, var(--surface-dim) 88%, var(--surface));
  }

  .hm__header {
    display: flex;
    align-items: center;
    gap: 0.25rem;
    height: 1.25rem;
    margin-bottom: 0.35rem;
    font-family: var(--font-mono, monospace);
    font-size: 0.68rem;
    color: rgba(161, 161, 170, 1);
    overflow: hidden;
  }

  .hm__time--hover { color: rgba(250, 250, 250, 1); }
  .hm__dur { color: rgba(113, 113, 122, 1); }
  .hm__sep { color: rgba(63, 63, 70, 1); }
  .hm__hover-tag { color: rgba(228, 228, 231, 0.7); font-size: 0.65rem; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 40%; }

  .hm__live {
    margin-left: 0.4rem;
    padding: 0.06rem 0.3rem;
    border-radius: 3px;
    background: rgba(239, 68, 68, 0.2);
    color: rgba(248, 113, 113, 1);
    font-size: 0.52rem;
    font-weight: 700;
    letter-spacing: 0.08em;
  }

  .hm__track {
    position: relative;
    height: 38px;
    background: rgba(9, 9, 11, 1);
    border-radius: 4px;
    overflow: hidden;
    cursor: pointer;
  }

  .hm__canvas {
    display: block;
    width: 100%;
    height: 100%;
  }

  .hm__empty-msg {
    display: flex;
    align-items: center;
    justify-content: center;
    height: 100%;
    font-size: 0.7rem;
    color: rgba(82, 82, 91, 1);
  }

  .hm__playhead {
    position: absolute;
    top: 0;
    bottom: 0;
    width: 2px;
    background: rgba(255, 255, 255, 0.9);
    box-shadow: 0 0 8px rgba(255, 255, 255, 0.5);
    z-index: 3;
    pointer-events: none;
    transition: left 180ms linear;
  }

  .hm__crosshair {
    position: absolute;
    top: 0;
    bottom: 0;
    width: 1px;
    background: rgba(255, 255, 255, 0.3);
    z-index: 2;
    pointer-events: none;
  }

  .hm__float-tip {
    position: absolute;
    bottom: calc(100% + 4px);
    transform: translateX(-50%);
    display: flex;
    align-items: center;
    gap: 0.3rem;
    padding: 0.2rem 0.45rem;
    border-radius: 4px;
    background: rgba(9, 9, 11, 0.92);
    border: 1px solid rgba(63, 63, 70, 0.6);
    box-shadow: 0 3px 10px rgba(0, 0, 0, 0.5);
    white-space: nowrap;
    pointer-events: none;
    z-index: 10;
    font-family: var(--font-mono, monospace);
    font-size: 0.65rem;
    color: rgba(250, 250, 250, 1);
  }

  .hm__float-label {
    color: rgba(228, 228, 231, 0.7);
    font-family: var(--font-sans, sans-serif);
    max-width: 120px;
    overflow: hidden;
    text-overflow: ellipsis;
  }
</style>
