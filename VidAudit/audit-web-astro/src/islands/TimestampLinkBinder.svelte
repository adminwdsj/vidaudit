<script lang="ts">
  import { onMount } from 'svelte';
  import { seekTo } from '../lib/player-time';

  const rawTextUrls = new Map<string, string>();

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

  async function hydrateRawTextWindow(previewWindow: Window, href: string, mimeType: string, cacheKey: string) {
    const existingUrl = rawTextUrls.get(cacheKey);
    if (existingUrl) {
      previewWindow.location.replace(existingUrl);
      return;
    }

    previewWindow.document.title = '正在打开原文…';
    previewWindow.document.body.innerHTML = '<pre style="font-family: ui-monospace, SFMono-Regular, Menlo, monospace; padding: 16px; white-space: pre-wrap;">正在按 UTF-8 加载原文…</pre>';

    try {
      const response = await fetch(href, { cache: 'no-store' });
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }

      const buffer = await response.arrayBuffer();
      const text = new TextDecoder('utf-8').decode(buffer);
      const blobUrl = URL.createObjectURL(new Blob([text], { type: mimeType }));
      rawTextUrls.set(cacheKey, blobUrl);
      previewWindow.location.replace(blobUrl);
    } catch {
      previewWindow.location.replace(href);
    }
  }

  function openRawTextLink(trigger: HTMLAnchorElement) {
    const href = trigger.href;
    if (!href) return false;

    const mimeType = trigger.getAttribute('type') || 'text/plain;charset=utf-8';
    const cacheKey = `${href}::${mimeType}`;
    const previewWindow = window.open('about:blank', '_blank', 'noopener,noreferrer');
    if (!previewWindow) return false;

    void hydrateRawTextWindow(previewWindow, href, mimeType, cacheKey);
    return true;
  }

  function handleDocumentClick(event: MouseEvent) {
    const target = event.target;
    if (!(target instanceof Element)) return;

    const rawTextLink = target.closest<HTMLAnchorElement>('a[data-raw-text-link]');
    if (rawTextLink) {
      const isPlainLeftClick = event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey;
      if (!isPlainLeftClick) return;

      if (openRawTextLink(rawTextLink)) {
        event.preventDefault();
      }
      return;
    }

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
      rawTextUrls.forEach((url) => URL.revokeObjectURL(url));
      rawTextUrls.clear();
    };
  });
</script>
