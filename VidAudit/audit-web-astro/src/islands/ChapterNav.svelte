<script lang="ts">
  import type { Attachment } from 'svelte/attachments';
  import type { MarkdownHeading } from '../lib/report-types';

  interface Props {
    headings: MarkdownHeading[];
    mobile?: boolean;
  }

  const MAX_DEPTH = 3;
  const ACTIVE_OFFSET = 132;
  const observerOptions: IntersectionObserverInit = {
    root: null,
    rootMargin: '-18% 0% -64% 0%',
    threshold: [0, 0.25, 1],
  };

  let { headings, mobile = false }: Props = $props();
  const uid = $props.id();

  let activeId = $state('');
  let isMobileOpen = $state(false);

  let visibleHeadings = $derived(
    headings.filter(
      (heading) => heading.depth <= MAX_DEPTH && heading.id.trim().length > 0 && heading.text.trim().length > 0,
    ),
  );

  function getHeadingElement(id: string): HTMLElement | null {
    const element = document.getElementById(id);
    return element instanceof HTMLElement ? element : null;
  }

  function getCurrentHash(): string {
    const rawHash = window.location.hash.replace(/^#/, '');
    try {
      return decodeURIComponent(rawHash);
    } catch {
      return rawHash;
    }
  }

  function pickActiveHeading(elements: HTMLElement[], knownIds: Set<string>): string {
    const currentHash = getCurrentHash();
    if (currentHash && knownIds.has(currentHash)) return currentHash;

    const passedHeadings = elements.filter((el) => el.getBoundingClientRect().top <= ACTIVE_OFFSET);
    if (passedHeadings.length > 0) return passedHeadings[passedHeadings.length - 1].id;
    return elements[0]?.id ?? '';
  }

  function navigateToHeading(event: MouseEvent, id: string) {
    event.preventDefault();
    const element = getHeadingElement(id);
    if (!element) return;

    activeId = id;
    element.scrollIntoView({ behavior: 'smooth', block: 'start' });
    history.replaceState(null, '', `#${encodeURIComponent(id)}`);
    isMobileOpen = false;
  }

  function observeHeadings(items: MarkdownHeading[]): Attachment<HTMLElement> {
    return (_node) => {
      const elements = items.map((h) => getHeadingElement(h.id)).filter((el): el is HTMLElement => el !== null);
      const knownIds = new Set(items.map((h) => h.id));

      if (elements.length === 0) {
        activeId = '';
        return;
      }

      const sync = () => {
        activeId = pickActiveHeading(elements, knownIds);
      };
      sync();

      const observer = new IntersectionObserver(() => sync(), observerOptions);
      for (const el of elements) observer.observe(el);
      window.addEventListener('hashchange', sync);

      return () => {
        observer.disconnect();
        window.removeEventListener('hashchange', sync);
        activeId = '';
      };
    };
  }

  $effect(() => {
    if (!mobile || !isMobileOpen) return;

    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      document.body.style.overflow = previousOverflow;
    };
  });
</script>

{#snippet navList()}
  {#if visibleHeadings.length > 0}
    <nav class="toc__list" aria-label="报告章节导航" {@attach observeHeadings(visibleHeadings)}>
      <div class="toc__line" aria-hidden="true"></div>
      {#each visibleHeadings as heading (heading.id)}
        <a
          href={`#${heading.id}`}
          class="toc__item"
          class:is-active={activeId === heading.id}
          class:is-sub={heading.depth >= 3}
          aria-current={activeId === heading.id ? 'location' : undefined}
          onclick={(event) => navigateToHeading(event, heading.id)}
        >
          <span class="toc__dot" aria-hidden="true"></span>
          <span class="toc__text">{heading.text}</span>
        </a>
      {/each}
    </nav>
  {:else}
    <p class="toc__empty">暂无可导航章节</p>
  {/if}
{/snippet}

{#if mobile}
  <div class="toc-mobile-shell">
    <button
      type="button"
      class="toc-mobile-trigger"
      aria-expanded={isMobileOpen}
      aria-controls={`${uid}-mobile-panel`}
      onclick={() => (isMobileOpen = true)}
    >
      章节目录
    </button>

    {#if isMobileOpen}
      <div class="toc-mobile-overlay">
        <button class="toc-mobile-mask" type="button" aria-label="关闭章节目录" onclick={() => (isMobileOpen = false)}></button>
        <div class="toc toc-mobile-panel" id={`${uid}-mobile-panel`}>
          <div class="toc-mobile-panel__header">
            <h3 class="toc__heading">章节目录</h3>
            <button type="button" class="toc-mobile-close" onclick={() => (isMobileOpen = false)}>关闭</button>
          </div>
          {@render navList()}
        </div>
      </div>
    {/if}
  </div>
{:else}
  <div class="toc" aria-labelledby={`${uid}-title`}>
    <h3 class="toc__heading" id={`${uid}-title`}>目录导航</h3>
    {@render navList()}
  </div>
{/if}

<style>
  .toc {
    border: 1px solid var(--border-subtle, rgba(126,140,160,0.16));
    border-radius: var(--radius-2xl, 20px);
    background: rgba(31, 37, 46, 0.82);
    backdrop-filter: blur(8px);
    padding: 1.25rem;
    box-shadow: 0 12px 28px rgba(10, 14, 20, 0.18);
  }

  .toc__heading {
    margin: 0 0 0.85rem;
    font-size: 0.8rem;
    font-weight: 600;
    color: var(--text-primary, #fafafa);
    display: flex;
    align-items: center;
    gap: 0.4rem;
  }

  .toc__list {
    display: flex;
    flex-direction: column;
    gap: 1px;
    position: relative;
  }

  .toc__line {
    position: absolute;
    left: 5px;
    top: 0.5rem;
    bottom: 0.5rem;
    width: 1px;
    background: var(--border, rgba(39,39,42,1));
  }

  .toc__item {
    display: flex;
    align-items: center;
    gap: 0.65rem;
    padding: 0.4rem 0.6rem 0.4rem 0;
    border-radius: var(--radius-md, 8px);
    font-size: 0.8rem;
    line-height: 1.45;
    color: var(--text-muted, #71717a);
    text-decoration: none;
    transition: color 150ms, background-color 150ms;
    position: relative;
  }

  .toc__item:hover {
    color: var(--text-secondary, #a1a1aa);
    background: rgba(54, 64, 78, 0.38);
  }

  .toc__item.is-active {
    color: var(--text-primary, #fafafa);
    font-weight: 500;
    background: rgba(74, 86, 104, 0.46);
  }

  .toc__item.is-sub {
    padding-left: 1.2rem;
    font-size: 0.75rem;
  }

  .toc__dot {
    width: 7px;
    height: 7px;
    border-radius: 999px;
    background: rgba(126, 140, 160, 0.78);
    flex-shrink: 0;
    position: relative;
    z-index: 1;
    transition: background-color 150ms, transform 150ms;
  }

  .toc__item:hover .toc__dot {
    background: rgba(177, 188, 202, 0.88);
  }

  .toc__item.is-active .toc__dot {
    background: var(--accent);
    transform: scale(1.3);
  }

  .toc__text {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
  }

  .toc__empty {
    margin: 0;
    font-size: 0.8rem;
    color: var(--text-dim, #52525b);
  }

  .toc-mobile-trigger {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-height: 2.75rem;
    padding: 0 1rem;
    border-radius: 999px;
    border: 1px solid var(--panel-border, rgba(126,140,160,0.18));
    background: rgba(31, 37, 46, 0.92);
    color: var(--text-primary);
    box-shadow: 0 10px 24px rgba(10, 14, 20, 0.22);
  }

  .toc-mobile-overlay {
    position: fixed;
    inset: 0;
    z-index: 45;
  }

  .toc-mobile-mask {
    position: absolute;
    inset: 0;
    border: 0;
    background: rgba(8, 12, 18, 0.55);
  }

  .toc-mobile-panel {
    position: absolute;
    right: 1rem;
    left: 1rem;
    bottom: 1rem;
    max-height: min(70dvh, 32rem);
    overflow-y: auto;
  }

  .toc-mobile-panel__header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.75rem;
  }

  .toc-mobile-close {
    min-height: 2rem;
    padding: 0 0.75rem;
    border-radius: var(--radius-md);
    border: 1px solid var(--panel-border, rgba(126,140,160,0.18));
    background: rgba(54, 64, 78, 0.4);
    color: var(--text-secondary);
  }
</style>
