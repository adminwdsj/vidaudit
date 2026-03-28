<script lang="ts">
  interface DetailFloatCardItem {
    href: string;
    label: string;
    hint: string;
  }

  interface Props {
    title?: string;
    items: DetailFloatCardItem[];
  }

  let { title, items }: Props = $props();

  const uid = $props.id();

  let isOpen = $state(true);
  let resolvedTitle = $derived(title?.trim() ? title : '快速跳转');
  let itemCount = $derived(items.length);
  let countText = $derived(String(itemCount).padStart(2, '0'));
  let summaryText = $derived(itemCount > 0 ? `${itemCount} 个跳转入口` : '暂无跳转入口');
</script>

<div class="detail-float">
  {#if isOpen}
    <aside class="detail-float__card" id={`${uid}-panel`} aria-labelledby={`${uid}-title`}>
      <div class="detail-float__header">
        <div class="detail-float__header-copy">
          <div class="detail-float__meta">
            <span class="detail-float__eyebrow">快速跳转工具</span>
            <span class="detail-float__count" aria-label={`共 ${itemCount} 项`}>{countText}</span>
          </div>
          <h2 class="detail-float__title" id={`${uid}-title`}>{resolvedTitle}</h2>
          <p class="detail-float__summary">{summaryText}</p>
        </div>

        <button
          type="button"
          class="detail-float__close"
          aria-controls={`${uid}-panel`}
          aria-expanded={isOpen}
          onclick={() => {
            isOpen = false;
          }}
        >
          关闭
        </button>
      </div>

      {#if itemCount > 0}
        <nav class="detail-float__nav" aria-label={resolvedTitle}>
          <ul class="detail-float__list">
            {#each items as item (`${item.href}-${item.label}`)}
              <li class="detail-float__item">
                <a class="detail-float__link" href={item.href} title={`${item.label}｜${item.hint}`}>
                  <span class="detail-float__label">{item.label}</span>
                  <span class="detail-float__hint">{item.hint}</span>
                </a>
              </li>
            {/each}
          </ul>
        </nav>
      {:else}
        <p class="detail-float__empty">暂无可跳转项</p>
      {/if}
    </aside>
  {:else}
    <button
      type="button"
      class="detail-float__trigger"
      aria-controls={`${uid}-panel`}
      aria-expanded={isOpen}
      onclick={() => {
        isOpen = true;
      }}
    >
      <span class="detail-float__trigger-text">{resolvedTitle}</span>
      <span class="detail-float__trigger-count" aria-hidden="true">{countText}</span>
    </button>
  {/if}
</div>

<style>
  .detail-float {
    position: fixed;
    right: 16px;
    bottom: calc(16px + env(safe-area-inset-bottom));
    z-index: 24;
    display: flex;
    justify-content: flex-end;
    width: min(320px, calc(100vw - 32px));
    pointer-events: none;
  }

  .detail-float__card,
  .detail-float__trigger,
  .detail-float__close,
  .detail-float__link {
    pointer-events: auto;
  }

  .detail-float__card {
    width: 100%;
    overflow: hidden;
    border: 1px solid var(--panel-border);
    border-radius: 4px;
    background: var(--surface-container-low);
  }

  .detail-float__header {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 0.75rem;
    align-items: start;
    padding: 0.75rem;
    border-bottom: 1px solid var(--panel-border);
  }

  .detail-float__header-copy {
    min-width: 0;
  }

  .detail-float__meta {
    display: flex;
    align-items: center;
    gap: 0.45rem;
    margin-bottom: 0.35rem;
  }

  .detail-float__eyebrow {
    font-family: var(--font-label);
    font-size: 0.62rem;
    line-height: 1;
    letter-spacing: 0.12em;
    color: var(--text-muted);
    white-space: nowrap;
  }

  .detail-float__count,
  .detail-float__trigger-count {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-width: 2rem;
    min-height: 1.25rem;
    padding: 0 0.38rem;
    border: 1px solid var(--highlight-border);
    border-radius: 2px;
    background: var(--highlight-bg);
    font-family: var(--font-mono);
    font-size: 0.64rem;
    line-height: 1;
    letter-spacing: 0.08em;
    color: var(--text-secondary);
  }

  .detail-float__title {
    margin: 0;
    font-family: var(--font-label);
    font-size: 0.84rem;
    line-height: 1.25;
    letter-spacing: 0.01em;
    color: var(--text-primary);
  }

  .detail-float__summary {
    margin: 0.3rem 0 0;
    font-family: var(--font-mono);
    font-size: 0.68rem;
    line-height: 1.4;
    color: var(--text-muted);
  }

  .detail-float__close,
  .detail-float__trigger {
    display: inline-grid;
    grid-auto-flow: column;
    align-items: center;
    justify-content: center;
    gap: 0.55rem;
    min-height: 2rem;
    padding: 0.48rem 0.68rem;
    border: 1px solid var(--panel-border);
    border-radius: 2px;
    background: var(--surface-container-low);
    font-family: var(--font-label);
    font-size: 0.68rem;
    line-height: 1;
    color: var(--text-secondary);
    cursor: pointer;
    user-select: none;
    touch-action: manipulation;
    transition:
      border-color 160ms ease,
      background-color 160ms ease,
      color 160ms ease,
      transform 160ms ease;
  }

  .detail-float__trigger {
    margin-left: auto;
    max-width: 100%;
    padding-inline: 0.72rem;
  }

  .detail-float__close:hover,
  .detail-float__trigger:hover {
    border-color: var(--highlight-border);
    background: var(--highlight-bg);
    color: var(--text-primary);
  }

  .detail-float__close:focus-visible,
  .detail-float__trigger:focus-visible,
  .detail-float__link:focus-visible {
    outline: none;
    border-color: var(--highlight-border);
    box-shadow: inset 0 0 0 1px var(--highlight-border);
  }

  .detail-float__close:active,
  .detail-float__trigger:active,
  .detail-float__link:active {
    transform: translateY(1px);
  }

  .detail-float__trigger-text {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    color: var(--text-primary);
  }

  .detail-float__nav {
    max-height: min(18rem, calc(100dvh - 7rem));
    overflow: auto;
  }

  .detail-float__list {
    display: grid;
    gap: 0.3rem;
    margin: 0;
    padding: 0.35rem;
    list-style: none;
  }

  .detail-float__item {
    min-width: 0;
  }

  .detail-float__link {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    align-items: center;
    gap: 0.75rem;
    min-height: 2.3rem;
    padding: 0.62rem 0.68rem;
    border: 1px solid transparent;
    border-radius: 2px;
    background: transparent;
    color: inherit;
    text-decoration: none;
    transition:
      border-color 160ms ease,
      background-color 160ms ease,
      color 160ms ease,
      transform 160ms ease;
  }

  .detail-float__link:hover {
    border-color: var(--panel-border);
    background: var(--highlight-bg);
  }

  .detail-float__label,
  .detail-float__hint {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .detail-float__label {
    font-family: var(--font-label);
    font-size: 0.72rem;
    line-height: 1.2;
    color: var(--text-primary);
  }

  .detail-float__hint {
    font-family: var(--font-mono);
    font-size: 0.66rem;
    line-height: 1.2;
    color: var(--text-secondary);
  }

  .detail-float__empty {
    margin: 0;
    padding: 0.8rem 0.75rem;
    font-family: var(--font-mono);
    font-size: 0.68rem;
    line-height: 1.5;
    color: var(--text-muted);
  }

  @media (max-width: 767px) {
    .detail-float {
      left: 12px;
      right: 12px;
      bottom: calc(12px + env(safe-area-inset-bottom));
      width: auto;
    }

    .detail-float__card {
      max-width: 100%;
      border-radius: 4px;
    }

    .detail-float__header {
      gap: 0.6rem;
      padding: 0.65rem;
    }

    .detail-float__title {
      font-size: 0.78rem;
    }

    .detail-float__summary {
      font-size: 0.64rem;
    }

    .detail-float__close,
    .detail-float__trigger {
      min-height: 1.9rem;
      padding: 0.42rem 0.62rem;
      font-size: 0.64rem;
    }

    .detail-float__nav {
      max-height: min(13rem, 32dvh);
    }

    .detail-float__link {
      min-height: 2.05rem;
      gap: 0.55rem;
      padding: 0.56rem 0.6rem;
    }

    .detail-float__label {
      font-size: 0.69rem;
    }

    .detail-float__hint {
      max-width: 8rem;
      font-size: 0.62rem;
    }
  }

  @media (prefers-reduced-motion: reduce) {
    .detail-float__close,
    .detail-float__trigger,
    .detail-float__link {
      transition: none;
    }
  }
</style>
