<script lang="ts">
  import { onMount, onDestroy } from 'svelte';
  import { setPlayerState, registerSeekCallback, unregisterSeekCallback } from '../lib/player-time';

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

  let containerEl: HTMLDivElement | undefined = $state();
  let player: any = null;
  let pollTimer: ReturnType<typeof setInterval> | null = null;
  let apiReady = $state(false);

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
      try { player.destroy(); } catch {}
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
        },
        onStateChange: (e: any) => {
          const playing = e.data === window.YT.PlayerState.PLAYING;
          setPlayerState({ isPlaying: playing });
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

  onMount(async () => {
    await loadYTApi();
    if (hasVideo && containerEl) {
      initPlayer();
    }
  });

  onDestroy(() => {
    stopPolling();
    unregisterSeekCallback();
    if (player) {
      try { player.destroy(); } catch {}
      player = null;
    }
    setPlayerState({ currentTime: 0, duration: 0, isPlaying: false, vid: '' });
  });

  $effect(() => {
    if (apiReady && hasVideo && containerEl && !player) {
      initPlayer();
    }
  });
</script>

{#if hasVideo}
  <div class="player-shell">
    <div class="player-frame" bind:this={containerEl}></div>
  </div>
{:else}
  <div class="empty-state">
    <strong>暂无可播放视频</strong>
    <p>请先传入有效的 vid，之后就能在这里加载播放器。</p>
  </div>
{/if}

<style>
  .player-shell {
    overflow: hidden;
    border-radius: var(--radius-2xl, 20px);
    background: color-mix(in srgb, var(--surface-dim) 92%, var(--surface));
    aspect-ratio: 16 / 9;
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

  .empty-state {
    display: grid;
    gap: 0.4rem;
    padding: 1.2rem 1rem;
    border: 1px dashed var(--border-subtle);
    border-radius: var(--radius-2xl, 20px);
    background: var(--surface-card);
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
