<script lang="ts">
  import type { Attachment } from 'svelte/attachments';
  import type { MarkdownHeading, ReportReaderSection } from '../lib/report-types';

  interface Props {
    headings: MarkdownHeading[];
    sections?: ReportReaderSection[];
    showSectionNotes?: boolean;
    dividerHeadingId?: string;
    dividerLabel?: string;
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
  let showSectionNotes = $derived(props.showSectionNotes ?? true);
  let dividerHeadingId = $derived(props.dividerHeadingId?.trim() ?? '');
  let dividerLabel = $derived(props.dividerLabel?.trim() || '封面报告');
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
        <a
          href={`#${section.id}`}
          class={['toc-sections__item', activeId === section.id && 'is-active']}
          onclick={() => handleLinkClick(section.id)}
        >
          <span class="toc-sections__label">{section.label}</span>
          {#if showSectionNotes && section.note}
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
        {#if dividerHeadingId && heading.id === dividerHeadingId}
          <div class="toc__divider">
            <span class="toc__divider-label">{dividerLabel}</span>
          </div>
        {/if}

        <a
          href={`#${heading.id}`}
          class={[
            'toc__item',
            activeId === heading.id && 'is-active',
            heading.depth >= 3 && 'is-sub',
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
    background: color-mix(in srgb, var(--surface-card) 95%, transparent);
    backdrop-filter: blur(6px);
    padding: 0.85rem 0.78rem;
    box-shadow: var(--panel-shadow);
  }

  .toc__heading {
    margin: 0 0 0.62rem;
    font-size: 0.72rem;
    font-weight: 600;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    color: var(--text-primary);
    display: flex;
    align-items: center;
    gap: 0.3rem;
  }

  .toc-sections {
    display: grid;
    gap: 0.28rem;
    margin-bottom: 0.72rem;
    padding-bottom: 0.72rem;
    border-bottom: 1px solid var(--border-subtle);
  }

  .toc-sections__item {
    display: block;
    padding: 0.42rem 0.48rem;
    border-radius: 0;
    border: 1px solid var(--border-subtle);
    background: color-mix(in srgb, var(--surface) 92%, transparent);
    color: var(--text-secondary);
    text-decoration: none;
    transition: border-color 150ms, background-color 150ms, color 150ms, box-shadow 150ms;
  }

  .toc-sections__item:hover,
  .toc-sections__item.is-active {
    border-color: color-mix(in srgb, var(--accent) 20%, var(--border));
    background: color-mix(in srgb, var(--accent) 6%, var(--surface-card));
    box-shadow: inset 2px 0 0 color-mix(in srgb, var(--accent) 52%, transparent);
  }

  .toc-sections__label {
    display: block;
    font-size: 0.74rem;
    line-height: 1.28;
    font-weight: 600;
    color: var(--text-primary);
  }

  .toc-sections__note {
    display: block;
    margin-top: 0.16rem;
    font-size: 0.66rem;
    line-height: 1.38;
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
    left: 3px;
    top: 0.3rem;
    bottom: 0.3rem;
    width: 1px;
    background: var(--border);
  }

  .toc__divider {
    position: relative;
    margin: 0.55rem 0 0.24rem;
    padding-left: 0.78rem;
  }

  .toc__divider::before {
    content: '';
    position: absolute;
    left: 0.3rem;
    right: 0;
    top: 50%;
    height: 1px;
    background: color-mix(in srgb, var(--accent) 14%, var(--border));
  }

  .toc__divider-label {
    position: relative;
    display: inline-flex;
    align-items: center;
    min-height: 1.1rem;
    padding: 0.05rem 0.38rem;
    border: 1px solid color-mix(in srgb, var(--accent) 16%, var(--border));
    background: color-mix(in srgb, var(--surface-card) 90%, var(--accent) 10%);
    font-size: 0.63rem;
    font-weight: 600;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--text-secondary);
  }

  .toc__item {
    display: flex;
    align-items: flex-start;
    gap: 0.44rem;
    padding: 0.28rem 0.3rem 0.28rem 0;
    border-left: 1px solid transparent;
    border-radius: 0;
    font-size: 0.74rem;
    line-height: 1.3;
    color: var(--text-muted);
    text-decoration: none;
    transition: color 150ms, background-color 150ms, border-color 150ms;
    position: relative;
  }

  .toc__item:hover {
    color: var(--text-secondary);
    border-left-color: color-mix(in srgb, var(--text-secondary) 18%, transparent);
    background: color-mix(in srgb, var(--surface-card-hover) 72%, transparent);
  }

  .toc__item.is-active {
    color: var(--text-primary);
    font-weight: 600;
    border-left-color: var(--accent);
    background: color-mix(in srgb, var(--surface-card-hover) 84%, var(--surface-card));
  }

  .toc__item.is-sub {
    padding-left: 0.72rem;
    font-size: 0.7rem;
  }

  .toc__dot {
    width: 5px;
    height: 5px;
    border-radius: 0;
    background: var(--text-dim);
    flex-shrink: 0;
    position: relative;
    z-index: 1;
    margin-top: 0.28rem;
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
    font-size: 0.78rem;
    color: var(--text-dim);
  }
</style>
