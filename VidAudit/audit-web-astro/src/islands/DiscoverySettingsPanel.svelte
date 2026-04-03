<script lang="ts">
  import { onMount } from 'svelte';
  import {
    fetchDiscoveryCandidates,
    fetchDiscoveryConfig,
    fetchDiscoveryRuns,
    fetchLearningAttempts,
    fetchLearningL1Gold,
    fetchLearningProposals,
    reviewLearningProposal,
    runAutoDiscoveryOnce,
    runLearningShadowCycle,
    saveDiscoveryConfig,
    syncLearningL1Gold,
  } from '../lib/api';

  type Tone = 'neutral' | 'success' | 'danger' | 'attention';

  type DiscoveryConfig = {
    enabled: boolean;
    interval_sec: number;
    daily_limit: number;
    max_results_per_query: number;
    select_top_n: number;
    order: string;
    region_code: string;
    relevance_language: string;
    lookback_days: number;
    enqueue_learning: boolean;
    visibility: string;
    queries: string[];
  };

  const DEFAULT_CONFIG: DiscoveryConfig = {
    enabled: false,
    interval_sec: 1800,
    daily_limit: 20,
    max_results_per_query: 10,
    select_top_n: 5,
    order: 'relevance',
    region_code: '',
    relevance_language: '',
    lookback_days: 30,
    enqueue_learning: true,
    visibility: 'hidden',
    queries: [],
  };

  let config = $state<DiscoveryConfig>(structuredClone(DEFAULT_CONFIG));
  let state = $state<Record<string, unknown>>({});
  let discoveryRuns = $state.raw<Record<string, unknown>[]>([]);
  let discoveryCandidates = $state.raw<Record<string, unknown>[]>([]);
  let learningTasks = $state.raw<Record<string, unknown>[]>([]);
  let l1GoldSamples = $state.raw<Record<string, unknown>[]>([]);
  let learningProposals = $state.raw<Record<string, unknown>[]>([]);

  let loading = $state(true);
  let saving = $state(false);
  let running = $state(false);
  let syncingGold = $state(false);
  let runningShadow = $state(false);
  let reviewingProposalIds = $state.raw<string[]>([]);
  let reviewNotes = $state<Record<string, string>>({});
  let errorMessage = $state('');
  let noticeMessage = $state('');
  let noticeTone = $state<Tone>('neutral');
  let draftKeywords = $state('');

  let keywordCount = $derived(config.queries.length);
  let latestRun = $derived.by(() => discoveryRuns[0] ?? null);
  let selectedCandidates = $derived.by(() => discoveryCandidates.filter((item) => Boolean(item.selected_for_learning)));
  let queuedCandidates = $derived.by(() => discoveryCandidates.filter((item) => typeof item.queued_task_id === 'string' && item.queued_task_id));
  let discoveryLearningTasks = $derived.by(() => learningTasks.filter((item) => String(item.source_type || '') === 'youtube_keyword_discovery'));
  let l1MismatchProposals = $derived.by(() => learningProposals.filter((item) => String(item.proposal_kind || '') === 'l1_gold_mismatch'));
  let learningStatusSummary = $derived.by(() => ({
    queued: discoveryLearningTasks.filter((item) => String(item.status || '') === 'queued').length,
    running: discoveryLearningTasks.filter((item) => String(item.status || '') === 'running').length,
    completed: discoveryLearningTasks.filter((item) => String(item.status || '') === 'completed').length,
    failed: discoveryLearningTasks.filter((item) => String(item.status || '') === 'failed').length,
  }));

  onMount(() => {
    void bootstrap();
  });

  async function bootstrap() {
    loading = true;
    errorMessage = '';
    try {
      await Promise.all([loadConfig(), loadRuns(), loadLearningTasks(), loadL1Gold(), loadLearningProposals()]);
    } catch (error) {
      errorMessage = toErrorMessage(error, 'Discovery 配置加载失败，请稍后再试。');
    } finally {
      loading = false;
    }
  }

  async function loadConfig() {
    const response = await fetchDiscoveryConfig();
    config = normalizeConfig(response.config);
    draftKeywords = config.queries.join('\n');
    state = (response.state ?? {}) as Record<string, unknown>;
  }

  async function loadRuns() {
    const response = await fetchDiscoveryRuns({ limit: 10 });
    discoveryRuns = response.runs ?? [];
    const runId = typeof discoveryRuns[0]?.discovery_run_id === 'string' ? discoveryRuns[0].discovery_run_id : '';
    if (!runId) {
      discoveryCandidates = [];
      return;
    }
    const candidates = await fetchDiscoveryCandidates({ discoveryRunId: runId, limit: 50 });
    discoveryCandidates = candidates.candidates ?? [];
  }

  async function loadLearningTasks() {
    const response = await fetchLearningAttempts({ limit: 20, status: ['queued', 'running', 'completed', 'failed'] });
    learningTasks = response.attempts ?? [];
  }

  async function loadL1Gold() {
    const response = await fetchLearningL1Gold(20);
    l1GoldSamples = response.samples ?? [];
  }

  function toRecord(value: unknown): Record<string, unknown> | null {
    if (!value || typeof value !== 'object' || Array.isArray(value)) return null;
    return value as Record<string, unknown>;
  }

  function parseProposalPayloadJson(value: unknown): Record<string, unknown> | null {
    if (typeof value !== 'string') return null;
    const text = value.trim();
    if (!text) return null;
    try {
      const parsed = JSON.parse(text);
      return toRecord(parsed);
    } catch {
      return null;
    }
  }

  function normalizeLearningProposal(item: unknown): Record<string, unknown> {
    const proposal = toRecord(item) ?? {};
    const parsedPayload = parseProposalPayloadJson(proposal.payload_json);
    const payloadObject = toRecord(proposal.payload);
    return {
      ...proposal,
      payload: parsedPayload ?? payloadObject ?? {},
    };
  }

  function getProposalHistoricalFeedback(item: Record<string, unknown>) {
    const payload = toRecord(item.payload);
    return toRecord(payload?.historical_feedback);
  }

  function toNonNegativeInt(value: unknown) {
    const num = Number(value);
    if (!Number.isFinite(num) || num < 0) return 0;
    return Math.round(num);
  }

  function getHistoricalFeedbackCount(item: Record<string, unknown>, key: 'accepted' | 'rejected') {
    const feedback = getProposalHistoricalFeedback(item);
    return toNonNegativeInt(feedback?.[key]);
  }

  function getL1MismatchDirectionLabel(item: Record<string, unknown>) {
    const payload = toRecord(item.payload);
    const direction = String(payload?.l1_mismatch_direction || '').trim();
    if (!direction) return '—';
    if (direction === 'overrated') return '疑似高估';
    if (direction === 'underrated') return '疑似低估';
    return direction;
  }

  async function loadLearningProposals() {
    const response = await fetchLearningProposals({ limit: 20, proposalKind: 'l1_gold_mismatch' });
    const proposals = Array.isArray(response.proposals) ? response.proposals : [];
    learningProposals = proposals.map((item) => normalizeLearningProposal(item));
  }

  async function handleSave() {
    saving = true;
    errorMessage = '';
    try {
      const payload = {
        ...config,
        queries: parseKeywords(draftKeywords),
      };
      const response = await saveDiscoveryConfig(payload);
      config = normalizeConfig(response.config);
      draftKeywords = config.queries.join('\n');
      setNotice('success', 'Discovery 巡航配置已保存。');
    } catch (error) {
      errorMessage = toErrorMessage(error, '保存 Discovery 配置失败。');
      setNotice('danger', '保存没有成功，请先检查配置。');
    } finally {
      saving = false;
    }
  }

  async function handleRunOnce() {
    running = true;
    errorMessage = '';
    try {
      const response = await runAutoDiscoveryOnce();
      setNotice('success', `已触发一轮 Discovery：${String(response.status || 'completed')}`);
      await Promise.all([loadConfig(), loadRuns(), loadLearningTasks(), loadL1Gold(), loadLearningProposals()]);
    } catch (error) {
      errorMessage = toErrorMessage(error, '手动触发 Discovery 失败。');
      setNotice('danger', '手动运行没有成功，请稍后再试。');
    } finally {
      running = false;
    }
  }

  async function handleSyncL1Gold() {
    syncingGold = true;
    errorMessage = '';
    try {
      const response = await syncLearningL1Gold();
      setNotice('success', `L1 金标已同步：${response.count} 条`);
      await loadL1Gold();
    } catch (error) {
      errorMessage = toErrorMessage(error, '同步 L1 金标失败。');
      setNotice('danger', 'L1 金标同步没有成功，请稍后再试。');
    } finally {
      syncingGold = false;
    }
  }

  async function handleRunL1Shadow() {
    runningShadow = true;
    errorMessage = '';
    try {
      const response = await runLearningShadowCycle(100, '7d');
      setNotice('success', `已触发一轮学习影子分析：产出 ${response.proposal_count} 条提案。`);
      await Promise.all([loadLearningProposals(), loadLearningTasks()]);
    } catch (error) {
      errorMessage = toErrorMessage(error, '触发 learning shadow cycle 失败。');
      setNotice('danger', '学习影子分析没有成功，请稍后再试。');
    } finally {
      runningShadow = false;
    }
  }

  async function handleReviewProposal(proposalId: string, status: 'accepted' | 'rejected') {
    reviewingProposalIds = [...new Set([...reviewingProposalIds, proposalId])];
    errorMessage = '';
    try {
      const note = String(reviewNotes[proposalId] || '').trim();
      await reviewLearningProposal(proposalId, { status, note });
      setNotice('success', `提案已标记为${status === 'accepted' ? '同意' : '驳回'}。`);
      await loadLearningProposals();
    } catch (error) {
      errorMessage = toErrorMessage(error, '更新提案复核结果失败。');
      setNotice('danger', '提案复核没有成功，请稍后再试。');
    } finally {
      reviewingProposalIds = reviewingProposalIds.filter((id) => id !== proposalId);
    }
  }

  function parseKeywords(value: string) {
    return value
      .split(/\r?\n/)
      .map((item) => item.trim())
      .filter(Boolean);
  }

  function normalizeConfig(input: unknown): DiscoveryConfig {
    const obj = input && typeof input === 'object' ? (input as Record<string, unknown>) : {};
    return {
      enabled: Boolean(obj.enabled),
      interval_sec: Number(obj.interval_sec || DEFAULT_CONFIG.interval_sec),
      daily_limit: Number(obj.daily_limit || DEFAULT_CONFIG.daily_limit),
      max_results_per_query: Number(obj.max_results_per_query || DEFAULT_CONFIG.max_results_per_query),
      select_top_n: Number(obj.select_top_n || DEFAULT_CONFIG.select_top_n),
      order: typeof obj.order === 'string' ? obj.order : DEFAULT_CONFIG.order,
      region_code: typeof obj.region_code === 'string' ? obj.region_code : '',
      relevance_language: typeof obj.relevance_language === 'string' ? obj.relevance_language : '',
      lookback_days: Number(obj.lookback_days || DEFAULT_CONFIG.lookback_days),
      enqueue_learning: obj.enqueue_learning !== false,
      visibility: typeof obj.visibility === 'string' ? obj.visibility : DEFAULT_CONFIG.visibility,
      queries: Array.isArray(obj.queries) ? obj.queries.map((item) => String(item).trim()).filter(Boolean) : [],
    };
  }

  function setNotice(tone: Tone, message: string) {
    noticeTone = tone;
    noticeMessage = message;
  }

  function toErrorMessage(error: unknown, fallback: string) {
    if (error instanceof Error && error.message.trim()) return error.message;
    return fallback;
  }

  function formatDateTime(value: unknown) {
    const text = String(value || '').trim();
    if (!text) return '—';
    const parsed = new Date(text);
    if (Number.isNaN(parsed.getTime())) return text;
    return new Intl.DateTimeFormat('zh-CN', {
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      hour12: false,
    }).format(parsed);
  }

  function getTaskStatusLabel(status: unknown) {
    switch (String(status || '')) {
      case 'queued':
        return '排队中';
      case 'running':
        return '进行中';
      case 'completed':
        return '已完成';
      case 'failed':
        return '失败';
      default:
        return String(status || '—');
    }
  }
</script>

<section class="discovery-panel surface-panel" aria-busy={loading || saving || running || syncingGold || runningShadow}>
  <div class="section-head">
    <div>
      <div class="ui-kicker">Discovery 管理台</div>
      <h2 class="section-title">自动巡航学习</h2>
      <p class="section-copy">管理关键词池、巡航节奏和手动触发，让系统在闲时自动发现 YouTube 样本并低优先级送进 learning 队列。</p>
    </div>
    <div class="action-row">
      <button type="button" class="secondary-button" onclick={() => bootstrap()} disabled={loading || saving || running}>
        {loading ? '刷新中…' : '刷新'}
      </button>
      <button type="button" class="primary-button" onclick={handleRunOnce} disabled={loading || saving || running}>
        {running ? '运行中…' : '立即巡航一次'}
      </button>
    </div>
  </div>

  <div class="summary-grid">
    <article class="summary-card">
      <div class="summary-label">当前状态</div>
      <div class="summary-value">{config.enabled ? '已启用' : '未启用'}</div>
      <div class="summary-detail">{config.enabled ? '后台会按间隔自动巡航' : '只允许手动触发'}</div>
    </article>
    <article class="summary-card">
      <div class="summary-label">关键词数</div>
      <div class="summary-value">{keywordCount}</div>
      <div class="summary-detail">当前启用的发现关键词</div>
    </article>
    <article class="summary-card">
      <div class="summary-label">今日已入队</div>
      <div class="summary-value">{Number(state.queued_today || 0)}</div>
      <div class="summary-detail">超过每日上限后会自动停下</div>
    </article>
    <article class="summary-card">
      <div class="summary-label">最近执行</div>
      <div class="summary-value">{String(state.last_status || '—')}</div>
      <div class="summary-detail">{formatDateTime(state.last_checked_at)}</div>
    </article>
  </div>

  {#if noticeMessage}
    <div class="notice" data-tone={noticeTone}>{noticeMessage}</div>
  {/if}

  {#if errorMessage}
    <div class="notice" data-tone="danger">{errorMessage}</div>
  {/if}

  <div class="panel-grid">
    <section class="card-block">
      <div class="block-head">
        <h3>巡航配置</h3>
        <p>这块控制自动跑不跑、多久跑一次、每天最多塞多少学习任务。</p>
      </div>

      <div class="field-grid field-grid-compact">
        <label class="field-inline checkbox-field">
          <span>启用自动巡航</span>
          <input type="checkbox" bind:checked={config.enabled} />
        </label>

        <label class="field-inline checkbox-field">
          <span>自动入 learning 队列</span>
          <input type="checkbox" bind:checked={config.enqueue_learning} />
        </label>
      </div>

      <div class="field-grid">
        <label class="field-inline">
          <span>轮询间隔（秒）</span>
          <input type="number" bind:value={config.interval_sec} min="60" step="60" />
        </label>
        <label class="field-inline">
          <span>每日上限</span>
          <input type="number" bind:value={config.daily_limit} min="1" step="1" />
        </label>
        <label class="field-inline">
          <span>每词搜索量</span>
          <input type="number" bind:value={config.max_results_per_query} min="1" max="50" step="1" />
        </label>
        <label class="field-inline">
          <span>每轮入池数</span>
          <input type="number" bind:value={config.select_top_n} min="1" step="1" />
        </label>
        <label class="field-inline">
          <span>排序方式</span>
          <select bind:value={config.order}>
            <option value="relevance">relevance</option>
            <option value="date">date</option>
            <option value="viewCount">viewCount</option>
          </select>
        </label>
        <label class="field-inline">
          <span>回看天数</span>
          <input type="number" bind:value={config.lookback_days} min="0" step="1" />
        </label>
        <label class="field-inline">
          <span>区域代码</span>
          <input type="text" bind:value={config.region_code} placeholder="例如 US" />
        </label>
        <label class="field-inline">
          <span>相关语言</span>
          <input type="text" bind:value={config.relevance_language} placeholder="例如 en / zh-CN" />
        </label>
        <label class="field-inline">
          <span>任务可见性</span>
          <select bind:value={config.visibility}>
            <option value="hidden">hidden</option>
            <option value="default">default</option>
          </select>
        </label>
      </div>

      <label class="field-block">
        <span>关键词池（每行一个）</span>
        <textarea bind:value={draftKeywords} rows="8" placeholder="minecraft for kids&#10;roblox for kids"></textarea>
      </label>

      <div class="footer-row">
        <button type="button" class="primary-button" onclick={handleSave} disabled={loading || saving || running}>
          {saving ? '保存中…' : '保存 Discovery 配置'}
        </button>
      </div>
    </section>

    <section class="card-block">
      <div class="block-head">
        <h3>最近巡航结果</h3>
        <p>这里看最近 run 的状态、挑中的样本，以及哪些已经排进 learning 队列。</p>
      </div>

      {#if latestRun}
        <div class="meta-row">
          <span>最近运行：{formatDateTime(latestRun.created_at)}</span>
          <span>状态：{String(latestRun.status || '—')}</span>
          <span>关键词：{String(latestRun.query || '—')}</span>
        </div>
      {:else}
        <div class="empty-state">还没有 discovery run 记录，先点一次“立即巡航一次”。</div>
      {/if}

      <div class="stats-stack">
        <div class="mini-card">
          <strong>已挑中候选</strong>
          <span>{selectedCandidates.length}</span>
        </div>
        <div class="mini-card">
          <strong>已排队 learning</strong>
          <span>{queuedCandidates.length}</span>
        </div>
        <div class="mini-card">
          <strong>learning 排队中</strong>
          <span>{learningStatusSummary.queued}</span>
        </div>
        <div class="mini-card">
          <strong>learning 进行中</strong>
          <span>{learningStatusSummary.running}</span>
        </div>
      </div>

      <div class="list-block">
        <h4>最近 learning 任务</h4>
        {#if discoveryLearningTasks.length === 0}
          <div class="empty-state">还没有 discovery 触发的 learning 任务。</div>
        {:else}
          <ul class="candidate-list">
            {#each discoveryLearningTasks.slice(0, 8) as task, index (String(task.task_id ?? task.vid ?? index))}
              <li>
                <div class="candidate-title">{String(task.title || task.vid || '未命名任务')}</div>
                <div class="candidate-meta task-meta-grid">
                  <span>状态：{getTaskStatusLabel(task.status)}</span>
                  <span>阶段：{String(task.failed_stage || task.stage || '—')}</span>
                  <span>进度：{String(task.progress ?? '—')}%</span>
                  <span>attempt：{String(task.attempt_count ?? 0)}</span>
                </div>
                <div class="candidate-meta">
                  <span>VID：{String(task.vid || '—')}</span>
                  <span>来源：{String(task.source_type || '—')}</span>
                  <span>最后更新：{formatDateTime(task.updated_at || task.finished_at || task.created_at)}</span>
                </div>
              </li>
            {/each}
          </ul>
        {/if}
      </div>

      <div class="list-block">
        <h4>L1 金标样本</h4>
        <div class="list-block__actions">
          <button type="button" class="secondary-button" onclick={handleSyncL1Gold} disabled={loading || saving || running || syncingGold || runningShadow}>
            {syncingGold ? '同步中…' : '同步 L1 金标'}
          </button>
          <button type="button" class="secondary-button" onclick={handleRunL1Shadow} disabled={loading || saving || running || syncingGold || runningShadow}>
            {runningShadow ? '分析中…' : '运行 L1 专项影子学习'}
          </button>
        </div>
        {#if l1GoldSamples.length === 0}
          <div class="empty-state">当前还没有同步进系统的 L1 金标样本。</div>
        {:else}
          <ul class="candidate-list">
            {#each l1GoldSamples.slice(0, 6) as item, index (String(item.id ?? item.title ?? index))}
              <li>
                <div class="candidate-title">{String(item.title || item.id || '未命名样本')}</div>
                <div class="candidate-meta">
                  <span>分档：{String(item.band || '—')}</span>
                  <span>模式：{String(item.mode || '—')}</span>
                </div>
                <div class="candidate-detail">{String(item.excerpt || '—')}</div>
              </li>
            {/each}
          </ul>
        {/if}
      </div>

      <div class="list-block">
        <h4>L1 专项提案</h4>
        {#if l1MismatchProposals.length === 0}
          <div class="empty-state">当前还没有 L1 专项提案，先同步金标后再跑一轮影子学习。</div>
        {:else}
          <ul class="candidate-list">
            {#each l1MismatchProposals.slice(0, 8) as item, index (String(item.proposal_id ?? item.content_id ?? index))}
              <li>
                <div class="candidate-title">{String(item.title || item.content_id || '未命名提案')}</div>
                <div class="candidate-meta task-meta-grid">
                  <span>类型：{String(item.proposal_kind || '—')}</span>
                  <span>置信度：{String(item.confidence || '—')}</span>
                  <span>状态：{String(item.status || 'draft')}</span>
                </div>
                <div class="candidate-detail">{String(item.summary || '—')}</div>
                {#if item.payload && typeof item.payload === 'object' && item.payload.reference_sample && typeof item.payload.reference_sample === 'object'}
                  <div class="candidate-meta">
                    <span>参考金标：{String(item.payload.reference_sample.title || item.payload.reference_sample.id || '—')}</span>
                    <span>分档：{String(item.payload.reference_sample.band || '—')}</span>
                  </div>
                {/if}
                {#if getProposalHistoricalFeedback(item)}
                  <div class="candidate-meta task-meta-grid">
                    <span>历史同意：{getHistoricalFeedbackCount(item, 'accepted')}</span>
                    <span>历史驳回：{getHistoricalFeedbackCount(item, 'rejected')}</span>
                    <span>失配方向：{getL1MismatchDirectionLabel(item)}</span>
                  </div>
                {/if}
                <div class="review-row">
                  <textarea
                    rows="3"
                    placeholder="可选：写一句人工复核备注"
                    bind:value={reviewNotes[String(item.proposal_id || '')]}
                    disabled={reviewingProposalIds.includes(String(item.proposal_id || ''))}
                  ></textarea>
                  <div class="review-actions">
                    <button
                      type="button"
                      class="secondary-button"
                      onclick={() => handleReviewProposal(String(item.proposal_id || ''), 'rejected')}
                      disabled={reviewingProposalIds.includes(String(item.proposal_id || ''))}
                    >
                      驳回
                    </button>
                    <button
                      type="button"
                      class="primary-button"
                      onclick={() => handleReviewProposal(String(item.proposal_id || ''), 'accepted')}
                      disabled={reviewingProposalIds.includes(String(item.proposal_id || ''))}
                    >
                      {reviewingProposalIds.includes(String(item.proposal_id || '')) ? '提交中…' : '同意'}
                    </button>
                  </div>
                </div>
              </li>
            {/each}
          </ul>
        {/if}
      </div>

      <div class="list-block">
        <h4>最近候选</h4>
        {#if discoveryCandidates.length === 0}
          <div class="empty-state">当前还没有候选结果。</div>
        {:else}
          <ul class="candidate-list">
            {#each discoveryCandidates.slice(0, 10) as item, index (String(item.video_id ?? item.queued_task_id ?? item.title ?? index))}
              <li>
                <div class="candidate-title">{String(item.title || item.video_id || '未命名视频')}</div>
                <div class="candidate-meta">
                  <span>分数：{String(item.discovery_score ?? '—')}</span>
                  <span>频道：{String(item.channel_title || '—')}</span>
                  <span>已入队：{item.queued_task_id ? '是' : '否'}</span>
                </div>
              </li>
            {/each}
          </ul>
        {/if}
      </div>
    </section>
  </div>
</section>

<style>
  .discovery-panel {
    display: grid;
    gap: 16px;
    padding: 18px;
  }

  .section-head {
    display: flex;
    justify-content: space-between;
    gap: 16px;
    align-items: flex-start;
  }

  .section-title {
    margin: 6px 0 0;
    font-size: 1.25rem;
    color: var(--text-primary);
  }

  .section-copy {
    margin: 8px 0 0;
    color: var(--text-muted);
    max-width: 70ch;
  }

  .action-row {
    display: flex;
    gap: 10px;
    flex-wrap: wrap;
  }

  .summary-grid {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 12px;
  }

  .summary-card,
  .card-block,
  .mini-card,
  .empty-state,
  .notice {
    border: 1px solid var(--panel-border);
    background: var(--panel-bg);
    padding: 12px 14px;
    border-radius: 0;
  }

  .summary-label,
  .block-head p,
  .candidate-meta,
  .candidate-detail,
  .meta-row,
  .summary-detail {
    color: var(--text-muted);
    font-size: 0.88rem;
  }

  .summary-value {
    margin-top: 6px;
    font-size: 1.25rem;
    font-weight: 700;
    color: var(--text-primary);
  }

  .panel-grid {
    display: grid;
    grid-template-columns: minmax(0, 1.2fr) minmax(0, 1fr);
    gap: 16px;
  }

  .block-head h3,
  .list-block h4 {
    margin: 0;
    color: var(--text-primary);
  }

  .list-block__actions {
    margin-top: 10px;
    display: flex;
    justify-content: flex-end;
  }

  .field-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 12px;
    margin-top: 14px;
  }

  .field-grid-compact {
    margin-top: 12px;
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .field-inline,
  .field-block {
    display: grid;
    gap: 6px;
    color: var(--text-secondary);
    font-size: 0.92rem;
  }

  .checkbox-field {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    border: 1px solid var(--panel-border);
    background: color-mix(in srgb, var(--panel-bg) 92%, transparent);
    padding: 10px 12px;
    border-radius: 0;
  }

  input,
  select,
  textarea {
    width: 100%;
    border: 1px solid var(--panel-border);
    background: var(--surface-container-lowest);
    color: var(--text-primary);
    padding: 10px 12px;
    border-radius: 0;
  }

  .review-row {
    margin-top: 10px;
    display: grid;
    gap: 10px;
  }

  .review-actions {
    display: flex;
    justify-content: flex-end;
    gap: 8px;
    flex-wrap: wrap;
  }

  textarea {
    resize: vertical;
  }

  .footer-row {
    margin-top: 14px;
    display: flex;
    justify-content: flex-end;
  }

  .meta-row,
  .stats-stack,
  .candidate-list,
  .candidate-list li {
    display: grid;
    gap: 10px;
  }

  .stats-stack {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    margin-top: 14px;
  }

  .task-meta-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .mini-card strong,
  .candidate-title {
    color: var(--text-primary);
  }

  .candidate-list {
    list-style: none;
    padding: 0;
    margin: 12px 0 0;
  }

  .candidate-list li {
    padding: 10px 0;
    border-top: 1px solid var(--panel-border);
  }

  @media (max-width: 960px) {
    .summary-grid,
    .panel-grid,
    .field-grid,
    .field-grid-compact,
    .stats-stack {
      grid-template-columns: 1fr;
    }

    .section-head {
      flex-direction: column;
    }
  }
</style>
