import { listTasks, streamTaskEvents } from './api';
import { parseLooseDate } from './format';
import type { ReportListItem, TaskRecord, TaskSseMessage } from './report-types';

const TASK_LIMIT = 40;
const CACHE_LIMIT = 60;
const TASK_CACHE_KEY = 'audit-task-feed-v1';

type TaskStreamState = 'idle' | 'connecting' | 'live' | 'reconnecting';
type TaskStatusTone = 'neutral' | 'accent' | 'success' | 'danger';

function canUseStorage() {
  return typeof window !== 'undefined' && typeof localStorage !== 'undefined';
}

function readCachedTasks(): TaskRecord[] {
  if (!canUseStorage()) return [];

  try {
    const raw = localStorage.getItem(TASK_CACHE_KEY);
    if (!raw) return [];

    const parsed = JSON.parse(raw) as unknown;
    if (!Array.isArray(parsed)) return [];

    return parsed
      .filter((task): task is Partial<TaskRecord> & Pick<TaskRecord, 'task_id'> => {
        return Boolean(task) && typeof task === 'object' && 'task_id' in task;
      })
      .map((task) => normalizeTask(task))
      .sort(compareTasks)
      .slice(0, CACHE_LIMIT);
  } catch {
    return [];
  }
}

function persistTasks(nextTasks: TaskRecord[]) {
  if (!canUseStorage()) return;

  try {
    localStorage.setItem(TASK_CACHE_KEY, JSON.stringify(nextTasks.slice(0, CACHE_LIMIT)));
  } catch {
    // ignore storage failures
  }
}

function sortAndTrim(nextTasks: TaskRecord[]) {
  return [...nextTasks].sort(compareTasks).slice(0, CACHE_LIMIT);
}

function toErrorMessage(nextError: unknown, fallback: string) {
  if (nextError instanceof Error && nextError.message) return nextError.message;
  if (typeof nextError === 'string' && nextError.trim()) return nextError;
  return fallback;
}

export function clampTaskProgress(value: number | null | undefined) {
  const safe = typeof value === 'number' && Number.isFinite(value) ? value : 0;
  return Math.max(0, Math.min(100, Math.round(safe)));
}

export function normalizeTask(task: Partial<TaskRecord> & Pick<TaskRecord, 'task_id'>): TaskRecord {
  const fallbackLine =
    typeof task.last_line === 'string' && task.last_line
      ? task.last_line
      : typeof task.line === 'string'
        ? task.line
        : '';

  return {
    ...task,
    task_id: task.task_id,
    vid: typeof task.vid === 'string' && task.vid ? task.vid : '—',
    type: typeof task.type === 'string' && task.type ? task.type : 'unknown',
    title: typeof task.title === 'string' && task.title ? task.title : '未命名任务',
    status: typeof task.status === 'string' && task.status ? task.status : 'queued',
    progress: clampTaskProgress(task.progress),
    stage: typeof task.stage === 'string' && task.stage ? task.stage : '等待开始',
    error: typeof task.error === 'string' ? task.error : '',
    line: typeof task.line === 'string' ? task.line : fallbackLine,
    last_line: fallbackLine,
    can_retry_sync: Boolean(task.can_retry_sync),
    error_code: typeof task.error_code === 'string' ? task.error_code : undefined,
    content_kind: typeof task.content_kind === 'string' ? task.content_kind : undefined,
    task_kind: typeof task.task_kind === 'string' ? task.task_kind : undefined,
    visibility: typeof task.visibility === 'string' ? task.visibility : undefined,
    created_at: typeof task.created_at === 'string' ? task.created_at : undefined,
    started_at: typeof task.started_at === 'string' || task.started_at === null ? task.started_at : undefined,
    finished_at: typeof task.finished_at === 'string' || task.finished_at === null ? task.finished_at : undefined,
    logs: Array.isArray(task.logs) ? task.logs.filter((line): line is string => typeof line === 'string') : undefined,
    source_type: typeof task.source_type === 'string' ? task.source_type : undefined,
    source_url: typeof task.source_url === 'string' ? task.source_url : undefined,
    updated_at: typeof task.updated_at === 'string' ? task.updated_at : undefined,
    artifact_summary:
      task.artifact_summary && typeof task.artifact_summary === 'object' ? task.artifact_summary : undefined,
  } as TaskRecord;
}

export const taskFeed = $state({
  tasks: [] as TaskRecord[],
  loading: false,
  error: '',
  streamState: 'idle' as TaskStreamState,
  streamError: '',
});

taskFeed.tasks = readCachedTasks();

let hasBootstrapped = false;
let streamConnection: ReturnType<typeof streamTaskEvents> | null = null;

function setTasks(nextTasks: TaskRecord[]) {
  taskFeed.tasks = sortAndTrim(nextTasks);
  persistTasks($state.snapshot(taskFeed.tasks));
}

function mergeSnapshot(snapshot: TaskRecord[]) {
  const normalized = snapshot.map((task) => normalizeTask(task));
  const knownIds = new Set(normalized.map((task) => task.task_id));
  const merged = normalized.slice();

  for (const existing of taskFeed.tasks) {
    if (!knownIds.has(existing.task_id)) {
      merged.push(existing);
    }
  }

  setTasks(merged);
}

function upsertTask(nextTask: TaskRecord) {
  const index = taskFeed.tasks.findIndex((task) => task.task_id === nextTask.task_id);

  if (index === -1) {
    setTasks([nextTask, ...taskFeed.tasks]);
    return;
  }

  const nextTasks = taskFeed.tasks.slice();
  nextTasks[index] = nextTask;
  setTasks(nextTasks);
}

function applyTaskMessage(message: TaskSseMessage) {
  if ('tasks' in message) {
    mergeSnapshot(message.tasks ?? []);
    return;
  }

  const current = taskFeed.tasks.find((task) => task.task_id === message.task_id);
  const merged = normalizeTask({
    ...current,
    task_id: message.task_id,
    vid: message.vid || current?.vid,
    type: current?.type || message.type,
    title: message.title || current?.title,
    status: message.status,
    progress: message.progress,
    stage: message.stage,
    error: message.error,
    line: message.line,
    last_line: message.line,
    can_retry_sync: message.can_retry_sync ?? current?.can_retry_sync,
    updated_at: Number.isFinite(message.ts) ? new Date(message.ts).toISOString() : current?.updated_at,
  });

  upsertTask(merged);
}

function connectStream() {
  if (typeof window === 'undefined' || streamConnection) return;

  taskFeed.streamState = 'connecting';
  taskFeed.streamError = '';

  streamConnection = streamTaskEvents({
    onOpen: () => {
      taskFeed.streamState = 'live';
      taskFeed.streamError = '';
    },
    onError: () => {
      taskFeed.streamState = 'reconnecting';
      taskFeed.streamError = '实时连接有点抖，系统会自动重连。';
    },
    onMessage: (message) => {
      applyTaskMessage(message);
    },
  });
}

export async function refreshTaskFeed() {
  if (taskFeed.loading) return;

  taskFeed.loading = true;
  taskFeed.error = '';

  try {
    const response = await listTasks(TASK_LIMIT);
    mergeSnapshot(response.tasks ?? []);
  } catch (nextError) {
    taskFeed.error = toErrorMessage(nextError, '最近任务加载失败，请稍后再试。');
  } finally {
    taskFeed.loading = false;
  }
}

export async function bootstrapTaskFeed() {
  if (hasBootstrapped) return;
  hasBootstrapped = true;
  connectStream();
  await refreshTaskFeed();
}

export function disposeTaskFeed() {
  if (streamConnection) {
    streamConnection.close();
    streamConnection = null;
  }

  taskFeed.streamState = 'idle';
  taskFeed.streamError = '';
  hasBootstrapped = false;
}

export function getTaskById(taskId: string) {
  return taskFeed.tasks.find((task) => task.task_id === taskId) ?? null;
}

export function getTaskSortTime(task: TaskRecord) {
  return parseLooseDate(task.updated_at || task.finished_at || task.started_at || task.created_at || '');
}

export function compareTasks(left: TaskRecord, right: TaskRecord) {
  return getTaskSortTime(right) - getTaskSortTime(left);
}

export function getTaskLatestText(task: TaskRecord) {
  if (task.error) return task.error;
  if (task.last_line) return task.last_line;
  if (task.line) return task.line;
  return '还没有新的进度输出。';
}

export function getTaskStatusLabel(status: string) {
  switch (status) {
    case 'queued':
      return '排队中';
    case 'running':
      return '进行中';
    case 'completed':
      return '已完成';
    case 'failed':
      return '失败';
    default:
      return status || '未知';
  }
}

export function getTaskStatusTone(status: string): TaskStatusTone {
  switch (status) {
    case 'completed':
      return 'success';
    case 'failed':
      return 'danger';
    case 'running':
      return 'accent';
    default:
      return 'neutral';
  }
}

export function getTaskStreamStatusLabel(state: TaskStreamState) {
  switch (state) {
    case 'live':
      return '实时已连接';
    case 'reconnecting':
      return '正在重连';
    case 'connecting':
      return '正在连接';
    default:
      return '未启动';
  }
}

function isTaskReportReady(task: TaskRecord) {
  const artifactSummary = task.artifact_summary as { available?: boolean; report_ready?: boolean } | undefined;
  return Boolean(artifactSummary?.report_ready || artifactSummary?.available || task.status === 'completed');
}

export function getTaskFeedItems(): ReportListItem[] {
  return taskFeed.tasks.map((task) => ({
    vid: task.vid,
    entry_kind: 'task',
    task_id: task.task_id,
    title: task.title,
    title_zh: task.title,
    content_kind: task.content_kind === 'text' || task.type === 'text' ? 'text' : 'video',
    task_kind: task.task_kind,
    visibility: task.visibility,
    source_type: task.source_type,
    created_by: typeof task.created_by === 'string' ? task.created_by : undefined,
    submitted_at: task.created_at || task.updated_at,
    task_status: task.status,
    task_stage: task.stage,
    task_progress: task.progress,
    task_error: task.error,
    task_updated_at: task.updated_at || task.finished_at || task.started_at || task.created_at,
    task_created_at: task.created_at,
    task_finished_at: task.finished_at,
    report_ready: isTaskReportReady(task),
    oneliner: getTaskLatestText(task),
    case_label: 'task_live',
    learning_value: 'medium',
    audit_verdict_label: isTaskReportReady(task) ? '可查看报告' : '处理中',
    content_category: 'uncategorized',
    content_subcategory: 'queue',
    target_age_band: 'unknown',
    classification_source: 'unknown',
  }));
}

export function getRunningTaskCount() {
  return taskFeed.tasks.filter((task) => task.status === 'running').length;
}

export function insertOptimisticTask(task: TaskRecord) {
  upsertTask(normalizeTask(task));
}
