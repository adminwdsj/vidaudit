<script lang="ts">
  import { onDestroy, onMount } from 'svelte';
  import {
    closeMiniPlayer,
    openMiniPlayer,
    playerState,
    registerSeekCallback,
    restoreInlinePlayer,
    setPlayerState,
    unregisterSeekCallback,
  } from '../lib/player-time';

  interface Props {
    vid: string;
    title?: string;
    subtitleCount?: number;
  }

  declare global {
    interface Window {
      YT: any;
      onYouTubeIframeAPIReady: (() => void) | undefined;
    }
  }

  function normalizeVid(value: string) {
    const input = value.trim();
    if (!input) return '';

    try {
      const url = new URL(input);
      const host = url.hostname.replace(/^www\./, '');

      if (host === 'youtu.be') {
        return url.pathname.replace(/^\//, '').split('/')[0] ?? '';
      }

      if (host.endsWith('youtube.com')) {
        const watchId = url.searchParams.get('v');
        if (watchId) return watchId;

        const embedId = url.pathname.match(/^\/embed\/([^/?]+)/)?.[1];
        if (embedId) return embedId;
      }
    } catch {
      return input;
    }

    return input;
  }

  let { vid, title }: Props = $props();

  let normalizedVid = $derived(normalizeVid(vid));
  let hasVideo = $derived(normalizedVid.length > 0);
  let displayTitle = $derived(title?.trim() || '未命名视频');
  let playerStore = $derived($playerState);
  let isMiniPlayerVisible = $derived(
    playerStore.vid === normalizedVid && playerStore.isMiniPlayerOpen && !playerStore.isMiniPlayerDismissed,
  );
  let playerStateLabel = $derived(playerStore.isPlaying ? '播放中' : '已暂停');

  let playerShellEl: HTMLDivElement | undefined = $state();
  let containerEl: HTMLDivElement | undefined = $state();
  let player: any = null;
  let pollTimer: ReturnType<typeof setInterval> | null = null;
  let apiReady = $state(false);
  let hasStartedPlayback = $state(false);
  let isPlayerInViewport = $state(true);
  let suppressMiniPlayer = $state(false);

  function loadYTApi(): Promise<void> {
    if (typeof window === 'undefined') return Promise.resolve();
    if (window.YT && window.YT.Player) {
      apiReady = true;
      return Promise.resolve();
    }

    return new Promise((resolve) => {
      const prev = window.onYouTubeIframeAPIReady;
      window.onYouTubeIframeAPIReady = () => {
        if (prev) prev();
        apiReady = true;
        resolve();
      };

      if (!document.querySelector('script[src*="youtube.com/iframe_api"]')) {
        const script = document.createElement('script');
        script.src = 'https://www.youtube.com/iframe_api';
        document.head.appendChild(script);
      }
    });
  }

  function initPlayer() {
    if (!containerEl || !window.YT || !window.YT.Player || !normalizedVid) return;

    if (player) {
      try {
        player.destroy();
      } catch {}
      player = null;
    }

    player = new window.YT.Player(containerEl, {
      videoId: normalizedVid,
      playerVars: {
        rel: 0,
        modestbranding: 1,
        playsinline: 1,
        cc_load_policy: 0,
        origin: window.location.origin,
      },
      events: {
        onReady: () => {
          const dur = player?.getDuration?.() || 0;
          setPlayerState({ vid: normalizedVid, duration: dur });
          startPolling();
          handleViewportChange();
        },
        onStateChange: (event: any) => {
          const playing = event.data === window.YT.PlayerState.PLAYING;
          setPlayerState({ isPlaying: playing });
          if (playing) {
            hasStartedPlayback = true;
            suppressMiniPlayer = false;
            handleViewportChange();
          }
        },
      },
    });

    registerSeekCallback((sec: number) => {
      if (player?.seekTo) {
        player.seekTo(sec, true);
      }
    });
  }

  function startPolling() {
    stopPolling();
    pollTimer = setInterval(() => {
      if (!player?.getCurrentTime) return;
      const t = player.getCurrentTime();
      const d = player.getDuration();
      setPlayerState({ currentTime: t, duration: d });
    }, 200);
  }

  function stopPolling() {
    if (pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
  }

  function mountPlayerFrame(node: HTMLDivElement) {
    containerEl = node;
    if (apiReady && hasVideo && !player) {
      initPlayer();
    }

    return () => {
      if (containerEl === node) {
        containerEl = undefined;
      }
    };
  }

  function mountPlayerShell(node: HTMLDivElement) {
    playerShellEl = node;
    handleViewportChange();

    return () => {
      if (playerShellEl === node) {
        playerShellEl = undefined;
      }
    };
  }

  function handleViewportChange() {
    if (typeof window === 'undefined' || !playerShellEl) return;

    const rect = playerShellEl.getBoundingClientRect();
    isPlayerInViewport = rect.bottom > 0 && rect.top < window.innerHeight;

    if (isPlayerInViewport && suppressMiniPlayer) {
      suppressMiniPlayer = false;
    }

    if (hasVideo) {
      syncMiniPlayerState();
    }
  }

  function syncMiniPlayerState() {
    if (!normalizedVid) return;
    if (playerStore.vid && playerStore.vid !== normalizedVid) return;

    if (!hasStartedPlayback || isPlayerInViewport) {
      restoreInlinePlayer();
      return;
    }

    if (suppressMiniPlayer || playerStore.isMiniPlayerDismissed) {
      return;
    }

    openMiniPlayer();
  }

  onMount(() => {
    handleViewportChange();

    void loadYTApi().then(() => {
      if (hasVideo && containerEl && !player) {
        initPlayer();
      }
    });
  });

  onDestroy(() => {
    stopPolling();
    unregisterSeekCallback();
    if (player) {
      try {
        player.destroy();
      } catch {}
      player = null;
    }
    setPlayerState({
      currentTime: 0,
      duration: 0,
      isPlaying: false,
      vid: '',
      isMiniPlayerOpen: false,
      isMiniPlayerDismissed: false,
    });
  });

  function handleRestoreInline() {
    suppressMiniPlayer = true;
    restoreInlinePlayer();
    playerShellEl?.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }

  function handleCloseMiniPlayer() {
    if (player?.pauseVideo) {
      player.pauseVideo();
    }
    closeMiniPlayer();
  }
</script>

<svelte:window onscroll={handleViewportChange} onresize={handleViewportChange} />

{#if hasVideo}
  <div class="player-shell" data-video-player-region {@attach mountPlayerShell}>
    <div class={['player-stage', isMiniPlayerVisible && 'is-mini']}>
      <div class="player-frame" {@attach mountPlayerFrame}></div>
      <div class="player-overlay">
        <div class="player-overlay__meta">
          <span class="player-overlay__title">{displayTitle}</span>
          <span class="player-overlay__status">{playerStateLabel}</span>
        </div>
        {#if isMiniPlayerVisible}
          <div class="player-overlay__actions">
            <button type="button" class="player-overlay__btn" onclick={handleRestoreInline}>回到正文</button>
            <button type="button" class="player-overlay__btn player-overlay__btn--ghost" onclick={handleCloseMiniPlayer}>关闭悬浮</button>
          </div>
        {/if}
      </div>
    </div>
  </div>
{:else}
  <div class="empty-state">
    <strong>暂无可播放视频</strong>
    <p>请先传入有效的 vid，之后就能在这里加载播放器。</p>
  </div>
{/if}

<style>
  .player-shell {
    position: relative;
    aspect-ratio: 16 / 9;
  }

  .player-stage {
    position: relative;
    overflow: hidden;
    width: 100%;
    height: 100%;
    border: 1px solid color-mix(in srgb, var(--border-subtle) 88%, transparent);
    border-radius: 0;
    background: color-mix(in srgb, var(--surface-dim) 92%, var(--surface));
    transition: box-shadow 180ms ease, transform 180ms ease;
  }

  .player-stage.is-mini {
    position: fixed;
    right: 24px;
    bottom: 24px;
    z-index: 40;
    width: min(420px, calc(100vw - 32px));
    min-width: min(340px, calc(100vw - 32px));
    height: auto;
    aspect-ratio: 16 / 9;
    border-color: color-mix(in srgb, var(--border) 72%, rgba(255, 248, 241, 0.22));
    box-shadow: 0 14px 30px rgba(8, 8, 10, 0.34);
  }

  .player-frame {
    width: 100%;
    height: 100%;
  }

  .player-frame :global(iframe) {
    display: block;
    width: 100%;
    height: 100%;
    border: 0;
  }

  .player-overlay {
    position: absolute;
    left: 0;
    right: 0;
    bottom: 0;
    display: flex;
    align-items: end;
    justify-content: space-between;
    gap: 0.6rem;
    padding: 0.72rem 0.78rem;
    background: linear-gradient(180deg, transparent 0%, rgba(10, 8, 6, 0.34) 34%, rgba(10, 8, 6, 0.82) 100%);
    pointer-events: none;
  }

  .player-overlay__meta {
    display: grid;
    gap: 0.16rem;
    min-width: 0;
  }

  .player-overlay__title {
    display: block;
    font-size: 0.8rem;
    font-weight: 600;
    line-height: 1.42;
    letter-spacing: 0.01em;
    color: #fff8f1;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .player-overlay__status {
    font-size: 0.68rem;
    letter-spacing: 0.04em;
    text-transform: uppercase;
    color: rgba(255, 248, 241, 0.72);
  }

  .player-overlay__actions {
    display: flex;
    gap: 0.35rem;
    pointer-events: auto;
  }

  .player-overlay__btn {
    border: 1px solid rgba(255, 248, 241, 0.24);
    border-radius: 0;
    background: rgba(18, 14, 11, 0.58);
    color: #fff8f1;
    font-size: 0.7rem;
    line-height: 1.2;
    padding: 0.42rem 0.68rem;
    transition: background-color 150ms ease, border-color 150ms ease, color 150ms ease;
  }

  .player-overlay__btn:hover {
    border-color: rgba(255, 248, 241, 0.34);
    background: rgba(255, 248, 241, 0.18);
  }

  .player-overlay__btn--ghost {
    background: rgba(24, 18, 14, 0.42);
    color: rgba(255, 248, 241, 0.92);
  }

  .empty-state {
    display: grid;
    gap: 0.4rem;
    padding: 1rem 0.9rem;
    border: 1px dashed var(--border-subtle);
    border-radius: 0;
    background: color-mix(in srgb, var(--surface-card) 94%, transparent);
  }

  .empty-state strong {
    font-size: 0.96rem;
    font-weight: 600;
    color: rgba(228, 228, 231, 0.9);
  }

  .empty-state p {
    margin: 0;
    font-size: 0.88rem;
    line-height: 1.6;
    color: rgba(161, 161, 170, 0.85);
  }
</style>
