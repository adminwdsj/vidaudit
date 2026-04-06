<script lang="ts">
  import { onMount } from 'svelte';
  import { seekTo } from '../lib/player-time';

  function scrollPlayerIntoView() {
    if (typeof window === 'undefined') return;

    const playerRegion = document.querySelector<HTMLElement>('#detail-media-player')
      ?? document.querySelector<HTMLElement>('[data-video-player-region]');

    if (!playerRegion) return;

    const rect = playerRegion.getBoundingClientRect();
    const viewportPadding = 72;
    const alreadyVisible = rect.top >= viewportPadding && rect.bottom <= window.innerHeight - viewportPadding;

    if (alreadyVisible) return;

    const nextTop = window.scrollY + rect.top - viewportPadding;
    window.scrollTo({ top: Math.max(0, nextTop), behavior: 'smooth' });
  }

  function handleDocumentClick(event: MouseEvent) {
    const target = event.target;
    if (!(target instanceof Element)) return;

    const trigger = target.closest<HTMLElement>('[data-seek-seconds]');
    if (!trigger) return;

    const seconds = Number(trigger.dataset.seekSeconds);
    if (!Number.isFinite(seconds) || seconds < 0) return;

    seekTo(seconds);
    scrollPlayerIntoView();
  }

  onMount(() => {
    document.addEventListener('click', handleDocumentClick);

    return () => {
      document.removeEventListener('click', handleDocumentClick);
    };
  });
</script>
