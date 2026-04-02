<script lang="ts">
  import type { Attachment } from 'svelte/attachments';
  import type { MarkdownHeading, ReportReaderSection } from '../lib/report-types';

  interface Props {
    headings: MarkdownHeading[];
    sections?: ReportReaderSection[];
  }

  const MAX_DEPTH = 3;
  const ACTIVE_OFFSET = 132;
  const observerOptions: IntersectionObserverInit = {
    root: null,
    rootMargin: '-18% 0% -64% 0%',
    threshold: [0, 0.25, 1],
  };

  const props = $props<Props>();
  const uid = $props.id();

  let headings = $derived(props.headings ?? []);
  let sections = $derived(props.sections ?? []);
  let activeId = $state('');
  let userClickLockUntil = $state(0);

  let visibleHeadings = $derived(
    headings.filter(
      (heading) =>
        heading.depth <= MAX_DEPTH && heading.id.trim().length > 0 && heading.text.trim().length > 0,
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

  function pickActiveHeading(
    elements: HTMLElement[],
    knownIds: Set<string>,
    preferHash = false,
  ): string {
    const currentHash = preferHash ? getCurrentHash() : '';
    if (currentHash && knownIds.has(currentHash)) return currentHash;

    const passedHeadings = elements.filter((el) => el.getBoundingClientRect().top <= ACTIVE_OFFSET);
    if (passedHeadings.length > 0) return passedHeadings[passedHeadings.length - 1].id;
    return elements[0]?.id ?? '';
  }

  function handleLinkClick(id: string) {
    activeId = id;
    userClickLockUntil = Date.now() + 320;
  }

  function observeHeadings(items: MarkdownHeading[]): Attachment<HTMLElement> {
    return (_node) => {
      const elements = items
        .map((heading) => getHeadingElement(heading.id))
        .filter((element): element is HTMLElement => element !== null);
      const knownIds = new Set(items.map((heading) => heading.id));

      if (elements.length === 0) {
        activeId = '';
        return;
      }

      const sync = (preferHash = false) => {
        if (Date.now() < userClickLockUntil) return;
        activeId = pickActiveHeading(elements, knownIds, preferHash);
      };
      sync(true);

      const observer = new IntersectionObserver(() => sync(), observerOptions);
      const handleHashChange = () => sync(true);
      for (const element of elements) observer.observe(element);
      window.addEventListener('hashchange', handleHashChange);

      return () => {
        observer.disconnect();
        window.removeEventListener('hashchange', handleHashChange);
        activeId = '';
      };
    };
  }
</script>

<div class="toc" aria-labelledby={`${uid}-title`}>
  <h3 class="toc__heading" id={`${uid}-title`}>阅读索引</h3>

  {#if sections.length > 0}
    <nav class="toc-sections" aria-label="页面主要区块导航">
      {#each sections as section (section.id)}
        <a href={`#${section.id}`} class={['toc-sections__item', activeId === section.id && 'is-active']} onclick={() => handleLinkClick(section.id)}>
          <span class="toc-sections__label">{section.label}</span>
          {#if section.note}
            <span class="toc-sections__note">{section.note}</span>
          {/if}
        </a>
      {/each}
    </nav>
  {/if}

  {#if visibleHeadings.length > 0}
    <nav class="toc__list" aria-label="报告章节导航" {@attach observeHeadings(visibleHeadings)}>
      <div class="toc__line" aria-hidden="true"></div>
      {#each visibleHeadings as heading (heading.id)}
        <a
          href={`#${heading.id}`}
          class={[
            'toc__item',
            activeId === heading.id && 'is-active',
            heading.depth >= 3 && 'is-sub'
          ]}
          aria-current={activeId === heading.id ? 'location' : undefined}
          onclick={() => handleLinkClick(heading.id)}
        >
          <span class="toc__dot" aria-hidden="true"></span>
          <span class="toc__text">{heading.text}</span>
        </a>
      {/each}
    </nav>
  {:else}
    <p class="toc__empty">暂无可导航章节</p>
  {/if}
</div>

<style>
  .toc {
    border: 1px solid var(--border-subtle);
    border-radius: var(--radius-2xl);
    background: color-mix(in srgb, var(--surface-card) 92%, transparent);
    backdrop-filter: blur(8px);
    padding: 1.25rem;
    box-shadow: var(--panel-shadow);
  }

  .toc__heading {
    margin: 0 0 0.85rem;
    font-size: 0.8rem;
    font-weight: 600;
    color: var(--text-primary);
    display: flex;
    align-items: center;
    gap: 0.4rem;
  }

  .toc-sections {
    display: grid;
    gap: 0.5rem;
    margin-bottom: 1rem;
    padding-bottom: 1rem;
    border-bottom: 1px solid var(--border-subtle);
  }

  .toc-sections__item {
    display: grid;
    gap: 0.18rem;
    padding: 0.7rem 0.8rem;
    border-radius: 14px;
    border: 1px solid var(--border-subtle);
    background: color-mix(in srgb, var(--surface) 88%, transparent);
    color: var(--text-secondary);
    transition: border-color 150ms, background-color 150ms, transform 150ms;
  }

  .toc-sections__item:hover,
  .toc-sections__item.is-active {
    transform: translateY(-1px);
    border-color: color-mix(in srgb, var(--accent) 24%, var(--border));
    background: color-mix(in srgb, var(--accent) 8%, var(--surface-card));
  }

  .toc-sections__label {
    font-size: 0.8rem;
    font-weight: 600;
    color: var(--text-primary);
  }

  .toc-sections__note {
    font-size: 0.72rem;
    line-height: 1.5;
    color: var(--text-muted);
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
    background: var(--border);
  }

  .toc__item {
    display: flex;
    align-items: center;
    gap: 0.65rem;
    padding: 0.4rem 0.6rem 0.4rem 0;
    border-radius: var(--radius-md);
    font-size: 0.8rem;
    line-height: 1.45;
    color: var(--text-muted);
    text-decoration: none;
    transition: color 150ms, background-color 150ms;
    position: relative;
  }

  .toc__item:hover {
    color: var(--text-secondary);
    background: color-mix(in srgb, var(--surface-card-hover) 84%, transparent);
  }

  .toc__item.is-active {
    color: var(--text-primary);
    font-weight: 500;
    background: color-mix(in srgb, var(--surface-card-hover) 92%, var(--surface-card));
  }

  .toc__item.is-sub {
    padding-left: 1.2rem;
    font-size: 0.75rem;
  }

  .toc__dot {
    width: 7px;
    height: 7px;
    border-radius: 999px;
    background: var(--text-dim);
    flex-shrink: 0;
    position: relative;
    z-index: 1;
    transition: background-color 150ms, transform 150ms;
  }

  .toc__item:hover .toc__dot {
    background: var(--text-muted);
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
    color: var(--text-dim);
  }

  .toc-mobile {
    position: fixed;
    right: 1rem;
    bottom: 1rem;
    z-index: 55;
  }

  .toc-mobile__trigger,
  .toc-mobile__close {
    border: 1px solid var(--border);
    background: color-mix(in srgb, var(--surface-card) 92%, transparent);
    color: var(--text-primary);
    border-radius: 999px;
    min-height: 2.75rem;
    padding: 0 0.95rem;
    backdrop-filter: blur(10px);
    box-shadow: var(--panel-shadow);
    transition: border-color 150ms, background-color 150ms, color 150ms;
  }

  .toc-mobile__trigger:hover,
  .toc-mobile__close:hover {
    border-color: color-mix(in srgb, var(--text-secondary) 24%, var(--border));
    background: color-mix(in srgb, var(--surface-card-hover) 84%, transparent);
  }

  .toc-mobile__backdrop {
    position: fixed;
    inset: 0;
    border: 0;
    background: color-mix(in srgb, var(--surface-dim) 40%, transparent);
  }

  .toc-mobile__panel {
    position: fixed;
    inset: auto 0 0;
    padding: 1rem 1rem calc(1rem + env(safe-area-inset-bottom));
    border-top-left-radius: 22px;
    border-top-right-radius: 22px;
    border: 1px solid var(--border-subtle);
    background: color-mix(in srgb, var(--surface) 95%, transparent);
    box-shadow: var(--panel-shadow-strong);
    z-index: 56;
  }

  .toc-mobile__header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 1rem;
    margin-bottom: 0.75rem;
  }

  .toc-mobile__title {
    margin: 0;
    font-size: 0.95rem;
    font-weight: 700;
    color: var(--text-primary);
  }

  .toc__list--mobile {
    max-height: min(60dvh, 420px);
    overflow-y: auto;
    padding-right: 0.2rem;
  }
</style>
