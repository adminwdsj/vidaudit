import { API_BASE_PATH, API_TOKEN_STORAGE_KEY, MODEL_SETTINGS_PATH, REPORTS_BASE_PATH } from './runtime-config';
import type {
  CompareVideo,
  ModelSettings,
  ReportMetaData,
  ReportSummaryData,
  SessionState,
  StageResultKey,
  TaskRecord,
  TaskRequestsPayload,
  TaskSseMessage,
  TaskSummaryPayload,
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
    credentials: 'same-origin',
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

export function listTasks(limit = 30, options: { includeArchived?: boolean; archivedOnly?: boolean } = {}) {
  const params = new URLSearchParams({
    limit: String(limit),
    _: String(Date.now()),
  });
  if (options.includeArchived) params.set('include_archived', '1');
  if (options.archivedOnly) params.set('archived_only', '1');
  return requestJson<{ tasks: TaskRecord[] }>(`${API_BASE_PATH}/tasks?${params.toString()}`, {
    cache: 'no-store',
  });
}

export function getTaskSummary() {
  return requestJson<TaskSummaryPayload>(`${API_BASE_PATH}/tasks/summary?_=${Date.now()}`, {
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

export function getTaskRequests(taskId: string) {
  return requestJson<TaskRequestsPayload>(
    `${API_BASE_PATH}/tasks/${encodeURIComponent(taskId)}/requests?_=${Date.now()}`,
    { cache: 'no-store' },
  );
}

export interface TaskSubmitResponse {
  ok: true;
  queued: boolean;
  reused?: boolean;
  vid: string;
  task_id: string;
  status: string;
  progress: number;
  stage: string;
  source_deleted?: boolean;
}

export function submitAnalyze(payload: {
  url: string;
  vid?: string;
  title?: string;
  task_kind?: string;
  visibility?: string;
}) {
  return requestJson<TaskSubmitResponse>(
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
  return requestJson<TaskSubmitResponse>(
    `${API_BASE_PATH}/analyze-text`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    },
  );
}

export function submitAnalyzeLocalVideo(payload: { file: File; title?: string }) {
  const body = new FormData();
  body.append('file', payload.file);
  if (payload.title) body.append('title', payload.title);

  return requestJson<TaskSubmitResponse>(
    `${API_BASE_PATH}/analyze-local-video`,
    {
      method: 'POST',
      body,
    },
  );
}

export function submitAnalyzeDocument(payload: { file: File; title?: string }) {
  const body = new FormData();
  body.append('file', payload.file);
  if (payload.title) body.append('title', payload.title);

  return requestJson<TaskSubmitResponse>(
    `${API_BASE_PATH}/analyze-document`,
    {
      method: 'POST',
      body,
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

export function cancelTask(taskId: string) {
  return requestJson<{ ok: true; task: TaskRecord }>(`${API_BASE_PATH}/tasks/${encodeURIComponent(taskId)}/cancel`, {
    method: 'POST',
  });
}

export function deleteTask(taskId: string) {
  return requestJson<{ ok: true; task: TaskRecord }>(`${API_BASE_PATH}/tasks/${encodeURIComponent(taskId)}`, {
    method: 'DELETE',
  });
}

export function archiveTasks(payload: { task_ids?: string[]; bucket?: 'history'; reason?: string } = {}) {
  return requestJson<{ ok: true; archived: number; skipped: number; tasks: TaskRecord[]; summary?: TaskSummaryPayload }>(
    `${API_BASE_PATH}/tasks/archive`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    },
  );
}

export function bulkRerunCurrentList() {
  return requestJson<{
    ok: true;
    created: number;
    skipped: number;
    total: number;
    tasks: TaskRecord[];
  }>(`${API_BASE_PATH}/tasks/bulk-rerun-current-list`, {
    method: 'POST',
  });
}

export function fetchSessionState() {
  return requestJson<SessionState>(`${API_BASE_PATH}/session/me?_=${Date.now()}`, {
    cache: 'no-store',
  });
}

export function loginWithPassword(password: string) {
  return requestJson<SessionState & { ok: true; expires_in?: number }>(`${API_BASE_PATH}/session/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ password }),
  });
}

export function logoutSession() {
  return requestJson<{ ok: true; authenticated: false; session_enabled?: boolean }>(`${API_BASE_PATH}/session/logout`, {
    method: 'POST',
  });
}

export function fetchCompare(vids: string[]) {
  const query = vids.filter(Boolean).join(',');
  return requestJson<{
    videos: CompareVideo[];
    requested_vids?: string[];
    auto_filled_vids?: string[];
    missing_vids?: string[];
    pending_tasks?: Array<Pick<TaskRecord, 'task_id' | 'vid' | 'title' | 'status' | 'progress' | 'stage' | 'line' | 'source_url'>>;
    analysis_started?: boolean;
    available_count?: number;
    requested_count?: number;
  }>(`${API_BASE_PATH}/compare?vids=${encodeURIComponent(query)}&auto_start=1&_=${Date.now()}`, {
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
      const baseDelay = Math.min(10000, 1000 * 2 ** retryCount);
      const jitter = Math.round(Math.random() * 300);
      retryCount += 1;
      retryTimer = window.setTimeout(connect, baseDelay + jitter);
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
