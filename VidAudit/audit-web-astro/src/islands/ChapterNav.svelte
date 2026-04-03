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
    border-radius: 0;
    background: color-mix(in srgb, var(--surface-card) 94%, transparent);
    backdrop-filter: blur(6px);
    padding: 1rem 0.95rem;
    box-shadow: var(--panel-shadow);
  }

  .toc__heading {
    margin: 0 0 0.75rem;
    font-size: 0.76rem;
    font-weight: 600;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    color: var(--text-primary);
    display: flex;
    align-items: center;
    gap: 0.35rem;
  }

  .toc-sections {
    display: grid;
    gap: 0.35rem;
    margin-bottom: 0.85rem;
    padding-bottom: 0.85rem;
    border-bottom: 1px solid var(--border-subtle);
  }

  .toc-sections__item {
    display: grid;
    gap: 0.12rem;
    padding: 0.56rem 0.62rem;
    border-radius: 0;
    border: 1px solid var(--border-subtle);
    background: color-mix(in srgb, var(--surface) 90%, transparent);
    color: var(--text-secondary);
    transition: border-color 150ms, background-color 150ms, color 150ms, box-shadow 150ms;
  }

  .toc-sections__item:hover,
  .toc-sections__item.is-active {
    border-color: color-mix(in srgb, var(--accent) 24%, var(--border));
    background: color-mix(in srgb, var(--accent) 8%, var(--surface-card));
    box-shadow: inset 1px 0 0 color-mix(in srgb, var(--accent) 54%, transparent);
  }

  .toc-sections__label {
    font-size: 0.78rem;
    font-weight: 600;
    color: var(--text-primary);
  }

  .toc-sections__note {
    font-size: 0.7rem;
    line-height: 1.45;
    color: var(--text-muted);
  }

  .toc__list {
    display: flex;
    flex-direction: column;
    gap: 0;
    position: relative;
  }

  .toc__line {
    position: absolute;
    left: 4px;
    top: 0.35rem;
    bottom: 0.35rem;
    width: 1px;
    background: var(--border);
  }

  .toc__item {
    display: flex;
    align-items: center;
    gap: 0.55rem;
    padding: 0.34rem 0.45rem 0.34rem 0;
    border-left: 1px solid transparent;
    border-radius: 0;
    font-size: 0.78rem;
    line-height: 1.38;
    color: var(--text-muted);
    text-decoration: none;
    transition: color 150ms, background-color 150ms, border-color 150ms;
    position: relative;
  }

  .toc__item:hover {
    color: var(--text-secondary);
    border-left-color: color-mix(in srgb, var(--text-secondary) 20%, transparent);
    background: color-mix(in srgb, var(--surface-card-hover) 76%, transparent);
  }

  .toc__item.is-active {
    color: var(--text-primary);
    font-weight: 600;
    border-left-color: var(--accent);
    background: color-mix(in srgb, var(--surface-card-hover) 88%, var(--surface-card));
  }

  .toc__item.is-sub {
    padding-left: 0.9rem;
    font-size: 0.74rem;
  }

  .toc__dot {
    width: 6px;
    height: 6px;
    border-radius: 0;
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
    transform: scale(1.15);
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

</style>
