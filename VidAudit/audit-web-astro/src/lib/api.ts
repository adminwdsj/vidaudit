import { API_BASE_PATH, API_TOKEN_STORAGE_KEY, MODEL_SETTINGS_PATH, REPORTS_BASE_PATH } from './runtime-config';
import type {
  CompareVideo,
  ModelSettings,
  ReportMetaData,
  ReportSummaryData,
  TaskRecord,
  TaskSseMessage,
  StageResultKey,
} from './report-types';
import { STAGE_RESULT_KEYS } from './report-types';

export class ApiError extends Error {
  status: number;
  payload: unknown;

  constructor(message: string, status: number, payload: unknown) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.payload = payload;
  }
}

function getStoredToken() {
  if (typeof localStorage === 'undefined') return '';
  try {
    return String(localStorage.getItem(API_TOKEN_STORAGE_KEY) || '').trim();
  } catch {
    return '';
  }
}

export function getApiToken() {
  return getStoredToken();
}

export function setApiToken(token: string) {
  const next = String(token || '').trim();
  if (typeof localStorage === 'undefined') return next;
  try {
    if (next) localStorage.setItem(API_TOKEN_STORAGE_KEY, next);
    else localStorage.removeItem(API_TOKEN_STORAGE_KEY);
  } catch {
    return next;
  }
  return next;
}

function withAuth(init?: RequestInit): RequestInit {
  const headers = new Headers(init?.headers || {});
  const token = getStoredToken();
  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  return {
    ...init,
    headers,
  };
}

function withTokenQuery(url: string): string {
  const token = getStoredToken();
  if (!token) return url;
  const joiner = url.includes('?') ? '&' : '?';
  return `${url}${joiner}token=${encodeURIComponent(token)}`;
}

async function parseJsonResponse<T>(response: Response): Promise<T> {
  const text = await response.text();
  let payload: unknown = {};

  try {
    payload = text ? JSON.parse(text) : {};
  } catch {
    payload = {};
  }

  if (!response.ok) {
    const message =
      payload && typeof payload === 'object' && 'error' in payload && typeof payload.error === 'string'
        ? payload.error
        : `HTTP ${response.status}`;
    throw new ApiError(message, response.status, payload);
  }

  return payload as T;
}

async function requestJson<T>(input: string, init?: RequestInit): Promise<T> {
  const response = await fetch(input, withAuth(init));
  return parseJsonResponse<T>(response);
}

export function fetchManifest() {
  return requestJson<{ generated_at?: string; videos: unknown[] }>(`${REPORTS_BASE_PATH}/manifest.json`, {
    cache: 'no-store',
  });
}

export async function fetchReportMarkdown(vid: string) {
  const response = await fetch(`${REPORTS_BASE_PATH}/${vid}.report.md`, { cache: 'no-store' });
  if (!response.ok) {
    throw new ApiError(`报告正文不存在：${vid}`, response.status, null);
  }
  return response.text();
}

export async function fetchOptionalText(url: string) {
  const response = await fetch(url, { cache: 'no-store' });
  if (!response.ok) return '';
  return response.text();
}

export async function fetchOptionalJson<T>(url: string): Promise<T | null> {
  const response = await fetch(url, { cache: 'no-store' });
  if (!response.ok) return null;
  return parseJsonResponse<T>(response);
}

export function fetchReportMeta(vid: string) {
  return fetchOptionalJson<ReportMetaData>(`${REPORTS_BASE_PATH}/${vid}.meta.json`);
}

export function fetchReportSummary(vid: string) {
  return fetchOptionalJson<ReportSummaryData>(`${REPORTS_BASE_PATH}/${vid}.report_summary.json`);
}

export function fetchPipelineMetrics(vid: string) {
  return fetchOptionalJson<Record<string, unknown>>(`${REPORTS_BASE_PATH}/${vid}.pipeline_metrics.json`);
}

export function fetchTranslationMetrics(vid: string) {
  return fetchOptionalJson<Record<string, unknown>>(`${REPORTS_BASE_PATH}/${vid}.translation_metrics.json`);
}

export function fetchAlert(vid: string) {
  return fetchOptionalJson<Record<string, unknown>>(`${REPORTS_BASE_PATH}/${vid}.alert.json`);
}

export function fetchSubtitle(vid: string, language: 'zh' | 'en') {
  return fetchOptionalText(`${REPORTS_BASE_PATH}/${vid}.${language}.txt`);
}

export function fetchStageResult(vid: string, stage: StageResultKey) {
  if (!STAGE_RESULT_KEYS.includes(stage)) {
    return Promise.resolve('');
  }
  return fetchOptionalText(`${REPORTS_BASE_PATH}/${vid}.${stage}.md`);
}

export function listTasks(limit = 30) {
  return requestJson<{ tasks: TaskRecord[] }>(`${API_BASE_PATH}/tasks?limit=${encodeURIComponent(String(limit))}&_=${Date.now()}`, {
    cache: 'no-store',
  });
}

export function getTask(taskId: string) {
  return requestJson<{ task: TaskRecord }>(`${API_BASE_PATH}/tasks/${encodeURIComponent(taskId)}?_=${Date.now()}`, {
    cache: 'no-store',
  });
}

export function getTaskLogs(taskId: string, limit = 100) {
  return requestJson<{ task_id: string; logs: string[]; truncated: boolean }>(
    `${API_BASE_PATH}/tasks/${encodeURIComponent(taskId)}/logs?limit=${encodeURIComponent(String(limit))}&_=${Date.now()}`,
    { cache: 'no-store' },
  );
}

export function submitAnalyze(payload: {
  url: string;
  vid?: string;
  title?: string;
  task_kind?: string;
  visibility?: string;
}) {
  return requestJson<{ ok: true; queued: true; vid: string; task_id: string; status: string; progress: number; stage: string }>(
    `${API_BASE_PATH}/analyze`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    },
  );
}

export function submitAnalyzeText(payload: {
  text: string;
  title?: string;
  source_type?: string;
  task_kind?: string;
  visibility?: string;
  created_by?: string;
}) {
  return requestJson<{ ok: true; queued: true; vid: string; task_id: string; status: string; progress: number; stage: string }>(
    `${API_BASE_PATH}/analyze-text`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    },
  );
}

export function runPipeline(payload: { vid?: string } = {}) {
  return requestJson<{ ok: true; task_id: string; status: string; stage: string; progress: number; run_mode: string; stoppable: boolean }>(
    `${API_BASE_PATH}/pipeline-run`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    },
  );
}

export function retryTaskSync(taskId: string) {
  return requestJson<{ ok: true; task: TaskRecord }>(`${API_BASE_PATH}/tasks/${encodeURIComponent(taskId)}/retry-sync`, {
    method: 'POST',
  });
}

export function retryTaskPipeline(taskId: string) {
  return requestJson<{ ok: true; task: TaskRecord }>(`${API_BASE_PATH}/tasks/${encodeURIComponent(taskId)}/retry-pipeline`, {
    method: 'POST',
  });
}

export function fetchDiscoveryConfig() {
  return requestJson<{ config: Record<string, unknown>; state: Record<string, unknown> }>(`${API_BASE_PATH}/discovery/config?_=${Date.now()}`, {
    cache: 'no-store',
  });
}

export function saveDiscoveryConfig(payload: Record<string, unknown>) {
  return requestJson<{ ok: true; config: Record<string, unknown> }>(`${API_BASE_PATH}/discovery/config`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
}

export function runAutoDiscoveryOnce() {
  return requestJson<{ ok: true; status?: string; queued_learning_tasks?: Record<string, unknown>[] }>(`${API_BASE_PATH}/discovery/run-once`, {
    method: 'POST',
  });
}

export function runKeywordDiscovery(payload: {
  queries: string[];
  max_results_per_query?: number;
  order?: string;
  region_code?: string;
  relevance_language?: string;
  lookback_days?: number;
  select_top_n?: number;
  enqueue_learning?: boolean;
}) {
  return requestJson<{ ok: true; discovery_run_id: string; discovered_count: number; selected_count: number; candidates: Record<string, unknown>[]; selected: Record<string, unknown>[]; queued_learning_tasks: Record<string, unknown>[] }>(`${API_BASE_PATH}/discovery/keyword-run`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
}

export function fetchDiscoveryRuns(params: { query?: string; limit?: number } = {}) {
  const query = new URLSearchParams();
  if (params.query) query.set('query', params.query);
  if (params.limit) query.set('limit', String(params.limit));
  query.set('_', String(Date.now()));
  return requestJson<{ runs: Record<string, unknown>[] }>(`${API_BASE_PATH}/discovery/runs?${query.toString()}`, { cache: 'no-store' });
}

export function fetchDiscoveryCandidates(params: { discoveryRunId?: string; selectedOnly?: boolean; limit?: number } = {}) {
  const query = new URLSearchParams();
  if (params.discoveryRunId) query.set('discovery_run_id', params.discoveryRunId);
  if (params.selectedOnly) query.set('selected_only', '1');
  if (params.limit) query.set('limit', String(params.limit));
  query.set('_', String(Date.now()));
  return requestJson<{ candidates: Record<string, unknown>[] }>(`${API_BASE_PATH}/discovery/candidates?${query.toString()}`, { cache: 'no-store' });
}

export function importLearningMarketSignals(rows: Record<string, unknown>[]) {
  return requestJson<{ ok: true; received: number; accepted: number; inserted: number; rejected: number; errors: Record<string, unknown>[] }>(`${API_BASE_PATH}/learning/market-signals/import`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ rows }),
  });
}

export function fetchLearningMarketSignals(params: { contentId?: string; window?: string; source?: string; limit?: number } = {}) {
  const query = new URLSearchParams();
  if (params.contentId) query.set('content_id', params.contentId);
  if (params.window) query.set('window', params.window);
  if (params.source) query.set('source', params.source);
  if (params.limit) query.set('limit', String(params.limit));
  query.set('_', String(Date.now()));
  return requestJson<{ rows: Record<string, unknown>[] }>(`${API_BASE_PATH}/learning/market-signals?${query.toString()}`, {
    cache: 'no-store',
  });
}

export function runLearningShadowCycle(limit = 100, marketWindow = '7d') {
  return requestJson<{ ok: true; market_window: string; extracted_count: number; proposal_count: number; proposals: Record<string, unknown>[] }>(`${API_BASE_PATH}/learning/shadow-cycle`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ limit, market_window: marketWindow }),
  });
}

export function runLearningGovernance(payload: { include_cover_benchmark?: boolean; include_heatmap?: boolean; proposal_id?: string } = {}) {
  return requestJson<{ ok: true; passed: boolean; failed_checks: string[]; checks: Record<string, unknown>[]; evaluation_id?: string }>(`${API_BASE_PATH}/learning/governance/run`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
}

export function fetchLearningProposals(params: { status?: string; proposalKind?: string; limit?: number } = {}) {
  const query = new URLSearchParams();
  if (params.status) query.set('status', params.status);
  if (params.proposalKind) query.set('proposal_kind', params.proposalKind);
  if (params.limit) query.set('limit', String(params.limit));
  query.set('_', String(Date.now()));
  return requestJson<{ proposals: Record<string, unknown>[] }>(`${API_BASE_PATH}/learning/proposals?${query.toString()}`, {
    cache: 'no-store',
  });
}

export function reviewLearningProposal(proposalId: string, payload: { status: 'accepted' | 'rejected' | 'draft'; note?: string }) {
  return requestJson<{ ok: true; proposal: Record<string, unknown> }>(`${API_BASE_PATH}/learning/proposals/${encodeURIComponent(proposalId)}/review`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
}

export function fetchLearningEvaluations(params: { runnerName?: string; limit?: number } = {}) {
  const query = new URLSearchParams();
  if (params.runnerName) query.set('runner_name', params.runnerName);
  if (params.limit) query.set('limit', String(params.limit));
  query.set('_', String(Date.now()));
  return requestJson<{ evaluations: Record<string, unknown>[] }>(`${API_BASE_PATH}/learning/evaluations?${query.toString()}`, {
    cache: 'no-store',
  });
}

export function fetchLearningL1Gold(limit = 50) {
  return requestJson<{ samples: Record<string, unknown>[] }>(`${API_BASE_PATH}/learning/l1-gold?limit=${encodeURIComponent(String(limit))}&_=${Date.now()}`, {
    cache: 'no-store',
  });
}

export function syncLearningL1Gold() {
  return requestJson<{ ok: true; count: number; samples: Record<string, unknown>[] }>(`${API_BASE_PATH}/learning/l1-gold/sync`, {
    method: 'POST',
  });
}

export function fetchLearningFeatures(params: { kind?: string; limit?: number } = {}) {
  const query = new URLSearchParams();
  if (params.kind) query.set('kind', params.kind);
  if (params.limit) query.set('limit', String(params.limit));
  query.set('_', String(Date.now()));
  return requestJson<{ snapshots: Record<string, unknown>[] }>(`${API_BASE_PATH}/learning/features?${query.toString()}`, {
    cache: 'no-store',
  });
}

export function fetchLearningAttempts(params: { status?: string[]; activeOnly?: boolean; limit?: number } = {}) {
  const query = new URLSearchParams();
  for (const status of params.status || []) query.append('status', status);
  if (params.activeOnly) query.set('active_only', '1');
  if (params.limit) query.set('limit', String(params.limit));
  query.set('_', String(Date.now()));
  return requestJson<{ attempts: Record<string, unknown>[] }>(`${API_BASE_PATH}/learning/attempts?${query.toString()}`, {
    cache: 'no-store',
  });
}

export function fetchCompare(vids: string[]) {
  const query = vids.filter(Boolean).join(',');
  return requestJson<{ videos: CompareVideo[] }>(`${API_BASE_PATH}/compare?vids=${encodeURIComponent(query)}&_=${Date.now()}`, {
    cache: 'no-store',
  });
}

export function fetchModelSettings() {
  return requestJson<ModelSettings>(MODEL_SETTINGS_PATH, { cache: 'no-store' });
}

export function validateSettings(payload: Record<string, unknown>) {
  return requestJson<{ ok: true; model_validation: Record<string, unknown> }>(`${API_BASE_PATH}/validate-settings`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
}

export function saveModelSettings(payload: Record<string, unknown>) {
  return requestJson<{ ok: true; model_validation: Record<string, unknown> }>(MODEL_SETTINGS_PATH, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
}

function createManagedEventSource(
  url: string,
  handlers: {
    onOpen?: () => void;
    onError?: (event: Event) => void;
    onMessage: (event: MessageEvent<string>) => void;
  },
) {
  let eventSource: EventSource | null = null;
  let retryTimer: number | undefined;
  let closedByUser = false;
  let retryCount = 0;

  const connect = () => {
    if (closedByUser) return;
    eventSource = new EventSource(withTokenQuery(url));

    eventSource.onopen = () => {
      retryCount = 0;
      handlers.onOpen?.();
    };

    eventSource.onmessage = (event) => {
      handlers.onMessage(event);
    };

    eventSource.onerror = (event) => {
      handlers.onError?.(event);
      eventSource?.close();
      if (closedByUser) return;
      const delay = Math.min(10000, 1000 * 2 ** retryCount);
      retryCount += 1;
      retryTimer = window.setTimeout(connect, delay);
    };
  };

  connect();

  return {
    close() {
      closedByUser = true;
      if (retryTimer) window.clearTimeout(retryTimer);
      eventSource?.close();
    },
  };
}

export function streamTaskEvents(handlers: {
  onMessage: (message: TaskSseMessage) => void;
  onError?: (event: Event) => void;
  onOpen?: () => void;
}) {
  return createManagedEventSource(`${API_BASE_PATH}/tasks/events`, {
    onOpen: handlers.onOpen,
    onError: handlers.onError,
    onMessage: (event) => {
      if (!event.data) return;
      try {
        handlers.onMessage(JSON.parse(event.data) as TaskSseMessage);
      } catch {
        // ignore malformed payloads
      }
    },
  });
}

export function streamPipelineLogs(handlers: {
  onMessage: (line: string) => void;
  onError?: (event: Event) => void;
  onOpen?: () => void;
}) {
  return createManagedEventSource(`${API_BASE_PATH}/pipeline-logs`, {
    onOpen: handlers.onOpen,
    onError: handlers.onError,
    onMessage: (event) => {
      handlers.onMessage(event.data || '');
    },
  });
}
