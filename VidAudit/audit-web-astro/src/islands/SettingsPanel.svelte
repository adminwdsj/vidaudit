<script lang="ts">
  import { onMount } from 'svelte';
  import { fetchModelSettings, getApiToken, saveModelSettings, setApiToken, validateSettings } from '../lib/api';
  import type { ModelEndpoint, ModelSettings, ModelStageConfig } from '../lib/report-types';

  type Tone = 'neutral' | 'success' | 'danger' | 'attention';
  type FallbackConfig = NonNullable<ModelStageConfig['fallbacks']>[number];

  const ENDPOINT_OPTIONS_ID = 'settings-endpoint-options';

  let draft = $state<ModelSettings>(createEmptySettings());
  let initialLoading = $state(true);
  let reloading = $state(false);
  let validating = $state(false);
  let saving = $state(false);

  let loadError = $state('');
  let actionError = $state('');
  let noticeMessage = $state('');
  let noticeTone = $state<Tone>('neutral');
  let validationResult = $state<Record<string, unknown> | null>(null);

  let baselineJson = $state('');
  let lastLoadedAt = $state('');
  let lastValidatedAt = $state('');
  let lastSavedAt = $state('');
  let apiToken = $state('');

  let stageEntries = $derived.by(() => Object.entries(draft.current ?? {}));
  let endpointCount = $derived(draft.endpoints.length);
  let stageCount = $derived(stageEntries.length);
  let fallbackCount = $derived.by(() =>
    stageEntries.reduce((total, [, stageConfig]) => total + (stageConfig.fallbacks?.length ?? 0), 0),
  );
  let presetCount = $derived(Array.isArray(draft.presets) ? draft.presets.length : 0);
  let previewJson = $derived.by(() => JSON.stringify($state.snapshot(draft), null, 2));
  let validationPreview = $derived.by(() =>
    validationResult ? JSON.stringify(validationResult, null, 2) : '',
  );
  let hasUnsavedChanges = $derived(previewJson !== baselineJson);
  let isWorking = $derived(initialLoading || reloading || validating || saving);
  let hasAnyContent = $derived(endpointCount > 0 || stageCount > 0);
  let showEmptyState = $derived(!initialLoading && !loadError && !hasAnyContent);
  let endpointNameOptions = $derived.by(() =>
    draft.endpoints
      .map((endpoint) => endpoint.name.trim())
      .filter((endpointName, index, list) => endpointName.length > 0 && list.indexOf(endpointName) === index),
  );
  let statusItems = $derived.by(() => {
    const items: Array<{ key: string; label: string; tone: Tone }> = [];

    if (initialLoading || reloading) {
      items.push({
        key: 'loading',
        label: initialLoading ? '首次加载中' : '正在重新加载',
        tone: 'neutral',
      });
    }

    if (validating) {
      items.push({ key: 'validating', label: '正在校验草稿', tone: 'neutral' });
    }

    if (saving) {
      items.push({ key: 'saving', label: '正在保存设置', tone: 'neutral' });
    }

    if (loadError || actionError) {
      items.push({ key: 'error', label: '存在错误信息', tone: 'danger' });
    }

    items.push({
      key: 'draft',
      label: hasUnsavedChanges ? '草稿已修改' : '与最近一次同步一致',
      tone: hasUnsavedChanges ? 'attention' : 'success',
    });

    if (lastSavedAt) {
      items.push({ key: 'saved', label: `最近保存 ${formatTime(lastSavedAt)}`, tone: 'success' });
    }

    if (lastValidatedAt) {
      items.push({ key: 'validated', label: `最近校验 ${formatTime(lastValidatedAt)}`, tone: 'neutral' });
    }

    return items;
  });

  onMount(() => {
    apiToken = getApiToken();
    void loadSettings('initial');
  });

  async function loadSettings(mode: 'initial' | 'manual' = 'manual') {
    if (mode === 'initial') {
      initialLoading = true;
    } else {
      reloading = true;
    }

    loadError = '';
    actionError = '';
    clearTransientFeedback();

    try {
      const response = await fetchModelSettings();
      const nextDraft = sanitizeSettings(response);
      const nextBaseline = JSON.stringify(nextDraft, null, 2);

      draft = nextDraft;
      baselineJson = nextBaseline;
      lastLoadedAt = new Date().toISOString();
      lastValidatedAt = '';

      if (mode === 'manual') {
        setNotice('neutral', '已从远端重新加载设置，草稿已同步。');
      }
    } catch (error) {
      const message = toErrorMessage(error, '设置加载失败，请稍后再试。');

      if (mode === 'initial') {
        loadError = message;
      } else {
        actionError = message;
        setNotice('danger', '重新加载失败，当前仍保留本地草稿。');
      }
    } finally {
      initialLoading = false;
      reloading = false;
    }
  }

  async function handleValidate() {
    if (initialLoading || reloading || validating || saving) return;

    validating = true;
    actionError = '';
    setNotice('neutral', '正在把当前草稿送去校验。');

    try {
      const payload = preparePayload();
      const response = await validateSettings(payload);
      validationResult = response.model_validation ?? {};
      lastValidatedAt = new Date().toISOString();
      setNotice('success', '草稿校验完成，结果已显示在右侧。');
    } catch (error) {
      actionError = toErrorMessage(error, '校验失败，请稍后重试。');
      setNotice('danger', '校验没有成功，请先检查错误信息。');
    } finally {
      validating = false;
    }
  }

  async function handleSave() {
    if (initialLoading || reloading || validating || saving) return;

    saving = true;
    actionError = '';
    setNotice('neutral', '正在保存当前草稿。');

    try {
      const payload = preparePayload();
      const response = await saveModelSettings(payload);
      const now = new Date().toISOString();

      validationResult = response.model_validation ?? {};
      baselineJson = JSON.stringify(payload, null, 2);
      lastSavedAt = now;
      lastValidatedAt = now;
      setNotice('success', '设置已经保存，当前草稿已成为最新版本。');
    } catch (error) {
      actionError = toErrorMessage(error, '保存失败，请稍后再试。');
      setNotice('danger', '保存没有成功，草稿仍保留在当前页面。');
    } finally {
      saving = false;
    }
  }

  function handleDraftInput() {
    actionError = '';
    validationResult = null;
    lastValidatedAt = '';

    if (noticeTone === 'success' || noticeTone === 'danger') {
      noticeMessage = '';
      noticeTone = 'neutral';
    }
  }

  function handleTokenInput() {
    apiToken = setApiToken(apiToken);
    if (!apiToken) {
      setNotice('attention', '当前未填写访问令牌，受保护接口会返回未授权。');
      return;
    }
    setNotice('success', '访问令牌已保存在当前浏览器，本页和任务流会自动带上它。');
  }

  function addEndpoint() {
    draft.endpoints.push({
      name: `endpoint_${draft.endpoints.length + 1}`,
      base_url: '',
      api_key: '',
    });
    handleDraftInput();
  }

  function removeEndpoint(index: number) {
    draft.endpoints.splice(index, 1);
    handleDraftInput();
  }

  function addFallback(stageKey: string) {
    const stageConfig = draft.current[stageKey];
    if (!stageConfig) return;

    if (!stageConfig.fallbacks) {
      stageConfig.fallbacks = [];
    }

    stageConfig.fallbacks.push(createEmptyFallback());
    handleDraftInput();
  }

  function removeFallback(stageKey: string, index: number) {
    const stageConfig = draft.current[stageKey];
    if (!stageConfig?.fallbacks) return;

    stageConfig.fallbacks.splice(index, 1);
    handleDraftInput();
  }

  function preparePayload(): Record<string, unknown> {
    return sanitizeSettings($state.snapshot(draft)) as Record<string, unknown>;
  }

  function setNotice(tone: Tone, message: string) {
    noticeTone = tone;
    noticeMessage = message;
  }

  function clearTransientFeedback() {
    validationResult = null;
    noticeMessage = '';
    noticeTone = 'neutral';
  }

  function createEmptySettings(): ModelSettings {
    return {
      endpoints: [],
      current: {},
    };
  }

  function createEmptyFallback(): FallbackConfig {
    return {
      model: '',
      endpoint: '',
    };
  }

  function sanitizeSettings(input: Partial<ModelSettings> | null | undefined): ModelSettings {
    const sanitized: ModelSettings = {
      endpoints: Array.isArray(input?.endpoints) ? input.endpoints.map((endpoint) => sanitizeEndpoint(endpoint)) : [],
      current: {},
    };

    for (const [stageKey, stageConfig] of Object.entries(input?.current ?? {})) {
      sanitized.current[stageKey] = sanitizeStageConfig(stageConfig as Partial<ModelStageConfig>);
    }

    const presets = cloneJson(input?.presets);
    if (Array.isArray(presets)) {
      sanitized.presets = presets;
    }

    return sanitized;
  }

  function sanitizeEndpoint(endpoint: Partial<ModelEndpoint> | null | undefined): ModelEndpoint {
    return {
      name: typeof endpoint?.name === 'string' ? endpoint.name : '',
      base_url: typeof endpoint?.base_url === 'string' ? endpoint.base_url : '',
      api_key: typeof endpoint?.api_key === 'string' ? endpoint.api_key : '',
    };
  }

  function sanitizeStageConfig(stageConfig: Partial<ModelStageConfig> | null | undefined): ModelStageConfig {
    return {
      model: typeof stageConfig?.model === 'string' ? stageConfig.model : '',
      endpoint: typeof stageConfig?.endpoint === 'string' ? stageConfig.endpoint : '',
      fallbacks: Array.isArray(stageConfig?.fallbacks)
        ? stageConfig.fallbacks.map((fallback) => sanitizeFallback(fallback))
        : [],
    };
  }

  function sanitizeFallback(fallback: Partial<FallbackConfig> | null | undefined): FallbackConfig {
    return {
      model: typeof fallback?.model === 'string' ? fallback.model : '',
      endpoint: typeof fallback?.endpoint === 'string' ? fallback.endpoint : '',
    };
  }

  function cloneJson<T>(value: T): T {
    if (value === undefined) {
      return value;
    }

    return JSON.parse(JSON.stringify(value)) as T;
  }

  function toErrorMessage(error: unknown, fallback: string): string {
    if (error instanceof Error && error.message.trim()) {
      return error.message;
    }

    return fallback;
  }

  function formatTime(value: string): string {
    if (!value) return '—';

    const parsed = new Date(value);
    if (Number.isNaN(parsed.getTime())) {
      return '—';
    }

    return new Intl.DateTimeFormat('zh-CN', {
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      hour12: false,
    }).format(parsed);
  }
</script>

<section class="settings-panel surface-panel" aria-busy={isWorking}>
  <div class="panel-header">
    <div class="header-copy">
      <div class="ui-kicker">模型设置工作台</div>
      <h1 class="ui-title header-title">设置面板</h1>
      <p class="header-text">
        这里集中管理模型端点、各阶段模型链路与备用回退。左侧直接改草稿，右侧实时看 JSON 预览和最近一次校验输出。
      </p>
    </div>

    <div class="summary-grid">
      <article class="summary-card">
        <div class="summary-label">端点数量</div>
        <div class="summary-value">{endpointCount}</div>
        <div class="summary-detail">可编辑服务端点</div>
      </article>
      <article class="summary-card">
        <div class="summary-label">阶段数量</div>
        <div class="summary-value">{stageCount}</div>
        <div class="summary-detail">当前阶段配置</div>
      </article>
      <article class="summary-card">
        <div class="summary-label">回退链路</div>
        <div class="summary-value">{fallbackCount}</div>
        <div class="summary-detail">备用模型链路</div>
      </article>
      <article class="summary-card">
        <div class="summary-label">预设数量</div>
        <div class="summary-value">{presetCount}</div>
        <div class="summary-detail">原样保留不丢失</div>
      </article>
    </div>
  </div>

  <div class="toolbar">
    <div class="toolbar-actions">
      <button type="button" class="toolbar-button" onclick={() => loadSettings('manual')} disabled={isWorking}>
        {reloading ? '重新加载中…' : '重新加载'}
      </button>
      <button type="button" class="toolbar-button" onclick={handleValidate} disabled={isWorking}>
        {validating ? '校验中…' : '先校验'}
      </button>
      <button
        type="button"
        class="toolbar-button"
        data-variant="primary"
        onclick={handleSave}
        disabled={isWorking}
      >
        {saving ? '保存中…' : '保存设置'}
      </button>
    </div>

    <div class="status-strip" aria-live="polite">
      {#each statusItems as item (item.key)}
        <span class="status-chip" data-tone={item.tone}>{item.label}</span>
      {/each}
    </div>
  </div>

  <div class="banner-stack" aria-live="polite">
    <div class="status-banner" data-tone={apiToken ? 'success' : 'attention'}>
      <div class="token-banner__copy">
        <strong>访问令牌</strong>
        <span>{apiToken ? '已保存在当前浏览器，受保护接口会自动带上它。' : '当前浏览器还没保存访问令牌，任务、设置与 SSE 会返回未授权。'}</span>
      </div>
      <div class="token-banner__field">
        <input
          type="password"
          bind:value={apiToken}
          placeholder="粘贴 AUDIT_BEARER_TOKEN"
          autocomplete="off"
          spellcheck="false"
        />
        <button type="button" class="toolbar-button" onclick={handleTokenInput}>保存令牌</button>
      </div>
    </div>

    {#if lastLoadedAt}
      <div class="status-banner" data-tone="neutral">最近一次从远端拉取：{formatTime(lastLoadedAt)}</div>
    {/if}

    {#if loadError}
      <div class="status-banner" data-tone="danger">加载失败：{loadError}</div>
    {/if}

    {#if actionError}
      <div class="status-banner" data-tone="danger">操作失败：{actionError}</div>
    {/if}

    {#if noticeMessage}
      <div class="status-banner" data-tone={noticeTone}>{noticeMessage}</div>
    {/if}

    {#if showEmptyState}
      <div class="status-banner" data-tone="attention">
        当前配置是空的。你可以先补端点；如果阶段配置为空，通常需要后端先给出基础阶段键名。
      </div>
    {/if}
  </div>

  {#if initialLoading}
    <div class="loading-shell" aria-hidden="true">
      <div class="loading-block loading-block-title"></div>
      <div class="loading-grid">
        <div class="loading-block"></div>
        <div class="loading-block"></div>
        <div class="loading-block"></div>
        <div class="loading-block"></div>
      </div>
      <div class="loading-columns">
        <div class="loading-block loading-panel"></div>
        <div class="loading-block loading-panel"></div>
      </div>
    </div>
  {:else}
    <datalist id={ENDPOINT_OPTIONS_ID}>
      {#each endpointNameOptions as endpointName (`option-${endpointName}`)}
        <option value={endpointName}></option>
      {/each}
    </datalist>

    <div class="workbench-grid">
      <div class="editor-stack">
        <section class="section-panel">
          <div class="section-head">
            <div>
              <div class="ui-kicker">端点列表</div>
              <h2 class="ui-title section-title">模型端点</h2>
              <p class="section-copy">逐条维护名称、基础地址和密钥。阶段配置里的端点字段建议引用这里的名称。</p>
            </div>

            <button type="button" class="ghost-button" onclick={addEndpoint} disabled={isWorking}>新增端点</button>
          </div>

          <div class="section-body">
            {#if draft.endpoints.length > 0}
              {#each draft.endpoints as endpoint, endpointIndex (endpointIndex)}
                <article class="entity-card">
                  <div class="entity-head">
                    <div>
                      <div class="entity-label">端点 {String(endpointIndex + 1).padStart(2, '0')}</div>
                      <div class="entity-title">{endpoint.name.trim() || '未命名端点'}</div>
                    </div>
                    <button
                      type="button"
                      class="ghost-button ghost-button-danger"
                      onclick={() => removeEndpoint(endpointIndex)}
                      disabled={isWorking}
                    >
                      删除端点
                    </button>
                  </div>

                  <div class="field-grid field-grid-endpoint">
                    <label class="field">
                      <span>名称</span>
                      <input
                        bind:value={endpoint.name}
                        oninput={handleDraftInput}
                        placeholder={`endpoint_${endpointIndex + 1}`}
                        autocomplete="off"
                        spellcheck="false"
                      />
                    </label>

                    <label class="field">
                      <span>基础地址</span>
                      <input
                        bind:value={endpoint.base_url}
                        oninput={handleDraftInput}
                        placeholder="https://api.example.com/v1"
                        autocomplete="off"
                        spellcheck="false"
                      />
                    </label>

                    <label class="field">
                      <span>密钥</span>
                      <input
                        bind:value={endpoint.api_key}
                        oninput={handleDraftInput}
                        placeholder="sk-..."
                        autocomplete="off"
                        spellcheck="false"
                      />
                    </label>
                  </div>
                </article>
              {/each}
            {:else}
              <div class="empty-card">还没有端点。先新增一条，后面阶段配置才能方便引用。</div>
            {/if}
          </div>
        </section>

        <section class="section-panel">
          <div class="section-head">
            <div>
              <div class="ui-kicker">阶段配置</div>
              <h2 class="ui-title section-title">当前阶段设置</h2>
              <p class="section-copy">每个阶段都能编辑主模型、主端点和回退列表。回退会按顺序作为备用链路。</p>
            </div>
            <div class="section-meta">共 {stageCount} 个阶段</div>
          </div>

          <div class="section-body">
            {#if stageEntries.length > 0}
              {#each stageEntries as [stageKey, stageConfig] (stageKey)}
                <article class="stage-card">
                  <div class="entity-head">
                    <div>
                      <div class="entity-label">阶段键名</div>
                      <div class="entity-title mono-text">{stageKey}</div>
                    </div>
                    <button
                      type="button"
                      class="ghost-button"
                      onclick={() => addFallback(stageKey)}
                      disabled={isWorking}
                    >
                      新增回退
                    </button>
                  </div>

                  <div class="field-grid field-grid-stage">
                    <label class="field">
                      <span>模型</span>
                      <input
                        bind:value={stageConfig.model}
                        oninput={handleDraftInput}
                        placeholder="gpt-5-mini"
                        autocomplete="off"
                        spellcheck="false"
                      />
                    </label>

                    <label class="field">
                      <span>端点</span>
                      <input
                        bind:value={stageConfig.endpoint}
                        oninput={handleDraftInput}
                        placeholder="填写端点名称"
                        list={ENDPOINT_OPTIONS_ID}
                        autocomplete="off"
                        spellcheck="false"
                      />
                    </label>
                  </div>

                  <div class="subsection">
                    <div class="subsection-head">
                      <div>
                        <div class="subsection-title">回退列表</div>
                        <div class="subsection-note">建议按兜底顺序填写，越靠前优先级越高。</div>
                      </div>
                      <div class="subsection-meta">{stageConfig.fallbacks?.length ?? 0} 条</div>
                    </div>

                    {#if (stageConfig.fallbacks?.length ?? 0) > 0}
                      <div class="fallback-stack">
                        {#each stageConfig.fallbacks ?? [] as fallback, fallbackIndex (`${stageKey}-${fallbackIndex}`)}
                          <div class="fallback-row">
                            <div class="fallback-index">#{String(fallbackIndex + 1).padStart(2, '0')}</div>

                            <label class="field">
                              <span>回退模型</span>
                              <input
                                bind:value={fallback.model}
                                oninput={handleDraftInput}
                                placeholder="备用模型名"
                                autocomplete="off"
                                spellcheck="false"
                              />
                            </label>

                            <label class="field">
                              <span>回退端点</span>
                              <input
                                bind:value={fallback.endpoint}
                                oninput={handleDraftInput}
                                placeholder="备用端点名称"
                                list={ENDPOINT_OPTIONS_ID}
                                autocomplete="off"
                                spellcheck="false"
                              />
                            </label>

                            <button
                              type="button"
                              class="ghost-button ghost-button-danger"
                              onclick={() => removeFallback(stageKey, fallbackIndex)}
                              disabled={isWorking}
                            >
                              删除
                            </button>
                          </div>
                        {/each}
                      </div>
                    {:else}
                      <div class="empty-card empty-card-compact">当前阶段还没有回退配置，可以直接补一条备用链路。</div>
                    {/if}
                  </div>
                </article>
              {/each}
            {:else}
              <div class="empty-card">当前没有可编辑的阶段配置。通常需要远端先返回基础阶段设置，才能在这里继续细化。</div>
            {/if}
          </div>
        </section>
      </div>

      <aside class="rail-stack">
        <section class="section-panel rail-panel rail-panel-sticky">
          <div class="section-head">
            <div>
              <div class="ui-kicker">实时预览</div>
              <h2 class="ui-title section-title">当前 JSON 预览</h2>
              <p class="section-copy">保存和校验都会基于这个草稿发送。未直接编辑的预设也会跟着一起保留。</p>
            </div>
            <div class="section-meta mono-text">{hasUnsavedChanges ? '草稿已变更' : '已同步'}</div>
          </div>

          <div class="section-body section-body-tight">
            <pre class="code-panel">{previewJson}</pre>
          </div>
        </section>

        <section class="section-panel rail-panel">
          <div class="section-head">
            <div>
              <div class="ui-kicker">校验输出</div>
              <h2 class="ui-title section-title">最近一次校验结果</h2>
              <p class="section-copy">点击“先校验”或“保存设置”后，这里会展示接口返回的模型校验结果。</p>
            </div>
            <div class="section-meta">{lastValidatedAt ? formatTime(lastValidatedAt) : '尚未校验'}</div>
          </div>

          <div class="section-body section-body-tight">
            {#if validationPreview}
              <pre class="code-panel">{validationPreview}</pre>
            {:else}
              <div class="empty-card empty-card-compact">还没有校验结果。先点“先校验”，再看这里的返回内容是否符合预期。</div>
            {/if}
          </div>
        </section>
      </aside>
    </div>
  {/if}
</section>

<style>
  .settings-panel {
    display: grid;
    gap: 18px;
    padding: 18px;
    border-color: var(--panel-border-strong);
    background: color-mix(in srgb, var(--surface-container-lowest) 100%, transparent);
    box-shadow: none;
  }

  .panel-header {
    display: grid;
    gap: 16px;
  }

  .header-copy {
    max-width: 78ch;
  }

  .header-title {
    margin: 6px 0 0;
    font-size: clamp(24px, 3vw, 30px);
    line-height: 1.12;
    font-weight: 650;
    color: var(--text-primary);
  }

  .header-text {
    margin: 10px 0 0;
    color: var(--text-secondary);
    font-size: 13px;
    line-height: 1.7;
  }

  .summary-grid {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 10px;
  }

  .summary-card {
    min-height: 92px;
    border: 1px solid var(--panel-border);
    border-radius: 4px;
    background: color-mix(in srgb, var(--surface-container-low) 94%, transparent);
    padding: 12px 14px;
  }

  .summary-label {
    color: var(--text-muted);
    font-size: 11px;
    line-height: 1.4;
    letter-spacing: 0.12em;
    text-transform: uppercase;
  }

  .summary-value {
    margin-top: 8px;
    color: var(--text-primary);
    font-family: 'JetBrains Mono', 'SFMono-Regular', Menlo, Monaco, Consolas, 'Liberation Mono', monospace;
    font-size: 28px;
    line-height: 1;
    font-weight: 600;
  }

  .summary-detail {
    margin-top: 8px;
    color: var(--text-secondary);
    font-size: 12px;
    line-height: 1.5;
  }

  .toolbar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
  }

  .toolbar-actions {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }

  .toolbar-button,
  .ghost-button {
    min-height: 38px;
    border: 1px solid var(--panel-border);
    border-radius: 4px;
    background: var(--panel-bg);
    color: var(--text-secondary);
    padding: 0 14px;
    font-size: 13px;
    font-weight: 600;
    letter-spacing: 0.01em;
    transition:
      transform 160ms ease,
      background-color 160ms ease,
      border-color 160ms ease,
      color 160ms ease;
  }

  .toolbar-button:hover,
  .ghost-button:hover {
    border-color: rgba(255, 255, 255, 0.16);
    background: rgba(255, 255, 255, 0.07);
    color: var(--text-primary);
  }

  .toolbar-button:active,
  .ghost-button:active {
    transform: translateY(1px) scale(0.99);
  }

  .toolbar-button:disabled,
  .ghost-button:disabled {
    cursor: not-allowed;
    opacity: 0.56;
    transform: none;
  }

  .toolbar-button[data-variant='primary'] {
    border-color: var(--highlight-border);
    background: var(--highlight-bg);
    color: var(--text-primary);
  }

  .toolbar-button[data-variant='primary']:hover {
    border-color: var(--highlight-border);
    background: color-mix(in srgb, var(--highlight-bg) 82%, var(--surface-container-high) 18%);
  }

  .ghost-button {
    min-height: 34px;
    padding: 0 12px;
    font-size: 12px;
    background: rgba(255, 255, 255, 0.03);
  }

  .ghost-button-danger {
    border-color: rgba(203, 143, 134, 0.24);
    color: #e0b0a8;
  }

  .ghost-button-danger:hover {
    border-color: rgba(203, 143, 134, 0.36);
    background: rgba(203, 143, 134, 0.1);
    color: #f2c7be;
  }

  .status-strip {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }

  .status-chip {
    display: inline-flex;
    align-items: center;
    min-height: 30px;
    border: 1px solid var(--panel-border);
    border-radius: 2px;
    padding: 0 10px;
    font-size: 11px;
    line-height: 1;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--text-secondary);
    background: var(--panel-bg);
  }

  .status-chip[data-tone='success'] {
    border-color: rgba(142, 182, 148, 0.24);
    color: #b8d3bc;
    background: rgba(142, 182, 148, 0.08);
  }

  .status-chip[data-tone='danger'] {
    border-color: rgba(203, 143, 134, 0.3);
    color: #efc0b7;
    background: rgba(203, 143, 134, 0.1);
  }

  .status-chip[data-tone='attention'] {
    border-color: rgba(202, 165, 109, 0.28);
    color: #e0c08c;
    background: rgba(202, 165, 109, 0.1);
  }

  .banner-stack {
    display: grid;
    gap: 10px;
  }

  .status-banner {
    border: 1px solid var(--panel-border);
    border-radius: 4px;
    background: var(--panel-bg);
    color: var(--text-secondary);
    padding: 12px 14px;
    font-size: 13px;
    line-height: 1.65;
  }

  .status-banner[data-tone='success'] {
    border-color: rgba(142, 182, 148, 0.22);
    background: rgba(142, 182, 148, 0.08);
    color: #cce1d0;
  }

  .status-banner[data-tone='danger'] {
    border-color: rgba(203, 143, 134, 0.28);
    background: rgba(203, 143, 134, 0.12);
    color: #f0c8c0;
  }

  .status-banner[data-tone='attention'] {
    border-color: rgba(202, 165, 109, 0.22);
    background: rgba(202, 165, 109, 0.1);
    color: #ecd3a6;
  }

  .token-banner__copy {
    display: grid;
    gap: 4px;
    margin-bottom: 10px;
  }

  .token-banner__copy strong {
    font-size: 13px;
    letter-spacing: 0.01em;
  }

  .token-banner__copy span {
    font-size: 12px;
    color: inherit;
    opacity: 0.92;
  }

  .token-banner__field {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 10px;
    align-items: center;
  }

  .token-banner__field input {
    width: 100%;
    min-height: 42px;
    border-radius: 10px;
    border: 1px solid var(--panel-border-strong);
    background: rgba(0, 0, 0, 0.18);
    color: var(--text-primary);
    padding: 0 14px;
    font-size: 13px;
  }

  .token-banner__field input::placeholder {
    color: var(--text-tertiary);
  }

  .loading-shell {
    display: grid;
    gap: 14px;
    border: 1px solid rgba(255, 255, 255, 0.07);
    border-radius: 16px;
    background: rgba(255, 255, 255, 0.025);
    padding: 16px;
  }

  .loading-grid,
  .loading-columns {
    display: grid;
    gap: 12px;
  }

  .loading-grid {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }

  .loading-columns {
    grid-template-columns: minmax(0, 1.35fr) minmax(320px, 0.92fr);
  }

  .loading-block {
    height: 86px;
    border-radius: 14px;
    background:
      linear-gradient(90deg, rgba(255, 255, 255, 0.04), rgba(255, 255, 255, 0.08), rgba(255, 255, 255, 0.04));
    background-size: 180% 100%;
    animation: shimmer 1.4s ease-in-out infinite;
  }

  .loading-block-title {
    width: min(460px, 100%);
    height: 56px;
  }

  .loading-panel {
    min-height: 420px;
  }

  .workbench-grid {
    display: grid;
    grid-template-columns: minmax(0, 1.35fr) minmax(320px, 0.92fr);
    gap: 16px;
    align-items: start;
  }

  .editor-stack,
  .rail-stack {
    display: grid;
    gap: 16px;
  }

  .section-panel {
    border: 1px solid var(--panel-border);
    border-radius: 4px;
    background: color-mix(in srgb, var(--surface-container-low) 94%, transparent);
    overflow: hidden;
  }

  .rail-panel {
    min-width: 0;
  }

  .rail-panel-sticky {
    position: sticky;
    top: 76px;
  }

  .section-head {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-start;
    justify-content: space-between;
    gap: 12px;
    padding: 16px;
    border-bottom: 1px solid rgba(255, 255, 255, 0.07);
  }

  .section-title {
    margin: 4px 0 0;
    font-size: 18px;
    line-height: 1.25;
    font-weight: 650;
    color: var(--text-primary);
  }

  .section-copy {
    margin: 8px 0 0;
    max-width: 62ch;
    font-size: 12px;
    line-height: 1.65;
    color: var(--text-secondary);
  }

  .section-meta,
  .entity-label,
  .fallback-index,
  .mono-text {
    font-family: 'JetBrains Mono', 'SFMono-Regular', Menlo, Monaco, Consolas, 'Liberation Mono', monospace;
  }

  .section-meta {
    display: inline-flex;
    align-items: center;
    min-height: 30px;
    border-radius: 999px;
    border: 1px solid rgba(255, 255, 255, 0.08);
    background: rgba(255, 255, 255, 0.04);
    padding: 0 10px;
    color: var(--text-muted);
    font-size: 11px;
    line-height: 1;
    letter-spacing: 0.06em;
    text-transform: uppercase;
  }

  .section-body {
    display: grid;
    gap: 12px;
    padding: 16px;
  }

  .section-body-tight {
    padding-top: 14px;
  }

  .entity-card,
  .stage-card {
    display: grid;
    gap: 12px;
    border: 1px solid var(--panel-border);
    border-radius: 4px;
    background: color-mix(in srgb, var(--surface-container-lowest) 100%, transparent);
    padding: 14px;
  }

  .entity-head,
  .subsection-head {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-start;
    justify-content: space-between;
    gap: 10px;
  }

  .entity-label {
    color: var(--text-muted);
    font-size: 11px;
    line-height: 1.4;
    letter-spacing: 0.12em;
    text-transform: uppercase;
  }

  .entity-title {
    margin-top: 6px;
    color: var(--text-primary);
    font-size: 16px;
    line-height: 1.3;
    font-weight: 600;
  }

  .field-grid {
    display: grid;
    gap: 10px;
  }

  .field-grid-endpoint {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }

  .field-grid-stage {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .field {
    display: grid;
    gap: 6px;
    min-width: 0;
  }

  .field > span {
    color: var(--text-muted);
    font-size: 12px;
    line-height: 1.4;
  }

  .field input {
    width: 100%;
    min-width: 0;
    min-height: 40px;
    border: 1px solid var(--panel-border);
    border-radius: 4px;
    background: color-mix(in srgb, var(--surface-container-lowest) 100%, transparent);
    color: var(--text-primary);
    padding: 9px 11px;
    font-size: 13px;
    line-height: 1.4;
    transition:
      border-color 160ms ease,
      background-color 160ms ease,
      box-shadow 160ms ease;
  }

  .field input::placeholder {
    color: var(--text-dim);
  }

  .field input:focus {
    outline: none;
    border-color: var(--highlight-border);
    background: color-mix(in srgb, var(--surface-container-lowest) 100%, transparent);
    box-shadow: 0 0 0 1px var(--highlight-border);
  }

  .subsection {
    display: grid;
    gap: 10px;
    border-top: 1px solid rgba(255, 255, 255, 0.07);
    padding-top: 12px;
  }

  .subsection-title {
    color: var(--text-primary);
    font-size: 13px;
    line-height: 1.4;
    font-weight: 600;
  }

  .subsection-note {
    margin-top: 4px;
    color: var(--text-muted);
    font-size: 12px;
    line-height: 1.55;
  }

  .subsection-meta {
    color: var(--text-muted);
    font-size: 12px;
    line-height: 1.4;
  }

  .fallback-stack {
    display: grid;
    gap: 10px;
  }

  .fallback-row {
    display: grid;
    grid-template-columns: auto minmax(0, 1fr) minmax(0, 1fr) auto;
    gap: 10px;
    align-items: end;
    border: 1px solid var(--panel-border);
    border-radius: 4px;
    background: color-mix(in srgb, var(--surface-container-lowest) 100%, transparent);
    padding: 10px;
  }

  .fallback-index {
    align-self: center;
    color: var(--text-muted);
    font-size: 11px;
    line-height: 1;
    letter-spacing: 0.08em;
  }

  .empty-card {
    border: 1px dashed var(--panel-border);
    border-radius: 4px;
    background: color-mix(in srgb, var(--surface-container-lowest) 100%, transparent);
    color: var(--text-secondary);
    padding: 16px;
    font-size: 13px;
    line-height: 1.7;
  }

  .empty-card-compact {
    padding: 14px;
  }

  .code-panel {
    margin: 0;
    overflow: auto;
    min-height: 280px;
    max-height: 680px;
    border: 1px solid var(--panel-border);
    border-radius: 4px;
    background: color-mix(in srgb, var(--surface-container-lowest) 100%, transparent);
    color: var(--text-primary);
    padding: 14px;
    font-size: 12px;
    line-height: 1.7;
    white-space: pre-wrap;
    word-break: break-word;
  }

  @keyframes shimmer {
    0% {
      background-position: 200% 0;
    }
    100% {
      background-position: -20% 0;
    }
  }

  @media (max-width: 1200px) {
    .workbench-grid,
    .loading-columns {
      grid-template-columns: minmax(0, 1fr);
    }

    .rail-panel-sticky {
      position: static;
    }
  }

  @media (max-width: 900px) {
    .summary-grid,
    .loading-grid,
    .field-grid-endpoint,
    .field-grid-stage {
      grid-template-columns: repeat(2, minmax(0, 1fr));
    }

    .fallback-row {
      grid-template-columns: minmax(0, 1fr);
      align-items: stretch;
    }

    .fallback-index {
      justify-self: start;
    }
  }

  @media (max-width: 640px) {
    .settings-panel {
      padding: 14px;
    }

    .summary-grid,
    .loading-grid,
    .field-grid-endpoint,
    .field-grid-stage {
      grid-template-columns: minmax(0, 1fr);
    }

    .section-head,
    .toolbar {
      align-items: stretch;
    }

    .toolbar-actions {
      width: 100%;
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
    }

    .toolbar-button {
      width: 100%;
      justify-content: center;
    }
  }
</style>
