<script lang="ts">
  import { onDestroy } from 'svelte';
  import { SvelteMap } from 'svelte/reactivity';
  import type { StageResultEntry } from '../lib/report-types';

  interface Props {
    entries: StageResultEntry[];
  }

  let { entries }: Props = $props();

  let expandedKey = $state<StageResultEntry['key'] | null>(null);
  const sourceUrls = new SvelteMap<StageResultEntry['key'], string>();

  let availableEntries = $derived((entries ?? []).filter((entry) => entry.available));
  let expandedEntry = $derived.by(() => availableEntries.find((entry) => entry.key === expandedKey) ?? null);
  let helperText = $derived(
    availableEntries.length > 0
      ? `共 ${availableEntries.length} 个可用阶段结果，点击条目可展开纯文本预览。`
      : '当前没有可用的阶段结果文件。',
  );

  function toggleEntry(key: StageResultEntry['key']) {
    expandedKey = expandedKey === key ? null : key;
  }

  function getSourceUrl(entry: StageResultEntry) {
    const existingUrl = sourceUrls.get(entry.key);
    if (existingUrl) {
      return existingUrl;
    }

    const sourceUrl = URL.createObjectURL(new Blob([entry.markdown], { type: 'text/plain;charset=utf-8' }));
    sourceUrls.set(entry.key, sourceUrl);
    return sourceUrl;
  }

  function openEntrySource(event: MouseEvent, entry: StageResultEntry) {
    event.preventDefault();
    window.open(getSourceUrl(entry), '_blank', 'noopener,noreferrer');
  }

  onDestroy(() => {
    sourceUrls.forEach((sourceUrl) => URL.revokeObjectURL(sourceUrl));
    sourceUrls.clear();
  });
</script>

<section class="surface-panel stage-results px-4 py-4 md:px-5 md:py-5" aria-label="阶段结果预览">
  <div class="flex flex-wrap items-start justify-between gap-3">
    <div class="min-w-0">
      <div class="ui-kicker">阶段结果</div>
      <h2 class="ui-title mt-2 text-[20px] font-semibold leading-tight text-[var(--text-primary)]">阶段结果预览</h2>
      <p class="mt-2 max-w-[64ch] text-[13px] leading-6 text-[var(--text-secondary)]">{helperText}</p>
    </div>

    {#if availableEntries.length > 0}
      <div class="result-count" aria-label="可用阶段结果数量">{availableEntries.length} 个可用</div>
    {/if}
  </div>

  {#if availableEntries.length === 0}
    <div class="empty-state">
      <h3 class="ui-title text-[16px] font-semibold text-[var(--text-primary)]">还没有可预览的阶段结果</h3>
      <p class="mt-2 text-[13px] leading-6 text-[var(--text-secondary)]">
        当前报告里没有可用状态的阶段结果条目。等产物生成后，这里会自动显示可展开的预览入口。
      </p>
    </div>
  {:else}
    <div class="entry-grid mt-4">
      {#each availableEntries as entry (entry.key)}
        <article class="entry-card" data-expanded={expandedKey === entry.key ? 'true' : undefined}>
          <div class="entry-row">
            <button
              type="button"
              class="entry-trigger"
              aria-expanded={expandedKey === entry.key}
              aria-controls={`stage-preview-${entry.key}`}
              onclick={() => toggleEntry(entry.key)}
            >
              <span class="min-w-0">
                <span class="entry-label">{entry.label}</span>
                <span class="entry-key">{entry.key}</span>
                {#if entry.usedModel}
                  <span class="entry-runtime-model">
                    实际运行模型：{entry.usedModel}{entry.usedEndpoint ? ` @ ${entry.usedEndpoint}` : ''}
                  </span>
                {/if}
              </span>

              <span class="entry-action">{expandedKey === entry.key ? '收起预览' : '展开预览'}</span>
            </button>

            <a
              class="entry-link"
              href={entry.url}
              target="_blank"
              rel="noreferrer"
              onclick={(event) => openEntrySource(event, entry)}
            >
              打开原文
            </a>
          </div>

          {#if expandedKey === entry.key}
            <div id={`stage-preview-${entry.key}`} class="preview-panel">
              <div class="preview-header">
                <span class="ui-label">原文预览</span>
                <span class="preview-tip">仅做纯文本展示，不转成网页格式</span>
              </div>

              {#if entry.usedModel}
                <div class="preview-runtime-meta">
                  <span>实际运行模型：{entry.usedModel}{entry.usedEndpoint ? ` @ ${entry.usedEndpoint}` : ''}</span>
                  {#if typeof entry.candidateIndex === 'number'}
                    <span>候选序号：{entry.candidateIndex}</span>
                  {/if}
                </div>
              {/if}

              {#if entry.markdown.trim()}
                <pre class="preview-text">{entry.markdown}</pre>
              {:else}
                <p class="preview-empty">这条阶段结果暂时没有可预览内容，可以直接点“打开原文”查看。</p>
              {/if}
            </div>
          {/if}
        </article>
      {/each}
    </div>

    {#if expandedEntry}
      <p class="preview-footnote">当前正在预览：{expandedEntry.label}。</p>
    {/if}
  {/if}
</section>

<style>
  .stage-results {
    box-shadow: 0 10px 24px rgba(0, 0, 0, 0.14);
  }

  .result-count {
    flex-shrink: 0;
    border: 1px solid rgba(255, 255, 255, 0.1);
    border-radius: 999px;
    background: rgba(255, 255, 255, 0.03);
    color: var(--text-secondary);
    padding: 0.45rem 0.8rem;
    font-size: 12px;
    line-height: 1.2;
  }

  .empty-state {
    margin-top: 1rem;
    border: 1px dashed rgba(255, 255, 255, 0.12);
    border-radius: 14px;
    background: rgba(255, 255, 255, 0.022);
    padding: 1rem;
  }

  .entry-grid {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    gap: 0.75rem;
    align-items: start;
  }

  .entry-card {
    display: flex;
    min-width: 0;
    flex-direction: column;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 14px;
    background: rgba(255, 255, 255, 0.022);
    box-shadow: 0 6px 18px rgba(0, 0, 0, 0.1);
    transition:
      border-color 180ms ease,
      background-color 180ms ease,
      transform 180ms ease;
  }

  .entry-card[data-expanded='true'] {
    grid-column: 1 / -1;
    border-color: rgba(202, 165, 109, 0.28);
    background: rgba(255, 255, 255, 0.04);
  }

  .entry-row {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 0.75rem;
    align-items: start;
    padding: 0.75rem;
  }

  .entry-trigger {
    display: flex;
    width: 100%;
    align-items: start;
    justify-content: space-between;
    gap: 0.75rem;
    border: 0;
    background: transparent;
    color: inherit;
    padding: 0;
    text-align: left;
    cursor: pointer;
  }

  .entry-trigger:hover .entry-label,
  .entry-trigger:focus-visible .entry-label {
    color: #fff8f0;
  }

  .entry-trigger:focus-visible,
  .entry-link:focus-visible {
    outline: 2px solid rgba(202, 165, 109, 0.5);
    outline-offset: 3px;
    border-radius: 10px;
  }

  .entry-trigger:active,
  .entry-link:active {
    transform: translateY(1px);
  }

  .entry-label {
    display: block;
    color: var(--text-primary);
    font-size: 14px;
    line-height: 1.5;
    font-weight: 600;
    transition: color 180ms ease;
  }

  .entry-key {
    display: block;
    margin-top: 0.3rem;
    color: rgba(255,255,255,0.38);
    font-size: 10px;
    line-height: 1.4;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    word-break: break-all;
  }

  .entry-runtime-model {
    display: block;
    margin-top: 0.45rem;
    color: var(--text-secondary);
    font-size: 12px;
    line-height: 1.5;
    word-break: break-word;
  }

  .entry-action {
    flex-shrink: 0;
    color: var(--text-muted);
    font-size: 12px;
    line-height: 1.4;
    padding-top: 0.1rem;
  }

  .entry-link {
    flex-shrink: 0;
    align-self: center;
    border: 1px solid rgba(255, 255, 255, 0.06);
    border-radius: 999px;
    background: rgba(255, 255, 255, 0.015);
    color: rgba(255,255,255,0.62);
    padding: 0.45rem 0.72rem;
    font-size: 12px;
    line-height: 1.1;
    transition:
      border-color 180ms ease,
      background-color 180ms ease,
      color 180ms ease,
      transform 180ms ease;
  }

  .entry-link:hover {
    border-color: rgba(202, 165, 109, 0.22);
    background: rgba(255, 255, 255, 0.03);
    color: var(--text-primary);
  }

  .preview-panel {
    border-top: 1px solid rgba(255, 255, 255, 0.08);
    padding: 0.85rem 0.75rem 0.75rem;
  }

  .preview-header {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 0.5rem 0.75rem;
    margin-bottom: 0.7rem;
  }

  .preview-tip,
  .preview-empty,
  .preview-footnote {
    color: var(--text-muted);
    font-size: 12px;
    line-height: 1.6;
  }

  .preview-runtime-meta {
    display: flex;
    flex-wrap: wrap;
    gap: 0.5rem 1rem;
    margin-bottom: 0.7rem;
    color: var(--text-secondary);
    font-size: 12px;
    line-height: 1.6;
  }

  .preview-text {
    margin: 0;
    max-height: 360px;
    overflow: auto;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 12px;
    background: rgba(10, 9, 8, 0.22);
    color: var(--text-secondary);
    padding: 0.9rem;
    font-size: 12px;
    line-height: 1.7;
    white-space: pre-wrap;
    word-break: break-word;
    box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.03);
  }

  .preview-empty {
    margin: 0;
    padding: 0.2rem 0;
  }

  .preview-footnote {
    margin: 0.75rem 0 0;
  }

  @media (min-width: 768px) {
    .entry-grid {
      grid-template-columns: repeat(2, minmax(0, 1fr));
    }
  }

  @media (max-width: 900px) {
    .entry-row {
      grid-template-columns: 1fr;
    }

    .entry-link {
      justify-self: start;
    }
  }
</style>
