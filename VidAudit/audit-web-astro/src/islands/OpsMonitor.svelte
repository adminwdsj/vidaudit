<script lang="ts">
  import { onMount } from 'svelte';
  import {
    bulkRerunCurrentList,
    fetchSessionState,
    getApiToken,
    getTaskLogs,
    getTaskRequests,
    listTasks,
    retryTaskPipeline,
    streamTaskEvents,
  } from '../lib/api';
  import type { TaskRecord, TaskRequestRecord, TaskRequestsPayload, TaskSseMessage } from '../lib/report-types';

  type StreamState = 'idle' | 'connecting' | 'live' | 'reconnecting';
  type NoticeTone = 'neutral' | 'success' | 'danger' | 'attention';

  const TASK_LIMIT = 80;
  const LOG_LIMIT = 120;

  let tasks = $state.raw<TaskRecord[]>([]);
  let tasksLoading = $state(false);
  let tasksError = $state('');
  let hasLoadedTasks = $state(false);
  let lastTasksLoadedAt = $state('');

  let selectedTaskId = $state('');
  let retryingTaskId = $state('');
  let bulkRunning = $state(false);

  let requestsPayload = $state.raw<TaskRequestsPayload | null>(null);
  let requestsLoading = $state(false);
  let requestsError = $state('');
  let hasLoadedRequests = $state(false);
  let lastRequestsLoadedAt = $state('');
  let selectedRequestId = $state('');

  let taskLogs = $state.raw<string[]>([]);
  let logsLoading = $state(false);
  let logsError = $state('');
  let logsTruncated = $state(false);
  let hasLoadedLogs = $state(false);
  let lastLogsLoadedAt = $state('');

  let streamState = $state<StreamState>('idle');
  let streamError = $state('');
  let hasApiToken = $state(false);
  let hasSessionAuth = $state(false);
  let isAuthenticated = $state(false);

  let noticeMessage = $state('');
  let noticeTone = $state<NoticeTone>('neutral');

  let streamConnection: ReturnType<typeof streamTaskEvents> | null = null;
  let tasksRequestSerial = 0;
  let requestsRequestSerial = 0;
  let logsRequestSerial = 0;
  let syncedRequestsKey = '';
  let syncedLogsTaskId = '';
  let initialTaskId = '';

  let sortedTasks = $derived.by(() => [...tasks].sort(compareTasks));
  let selectedTask = $derived.by(() => sortedTasks.find((task) => task.task_id === selectedTaskId) ?? null);
  let selectedTaskLatestText = $derived(selectedTask ? getTaskLatestText(selectedTask) : '');
  let requests = $derived.by(() => [...(requestsPayload?.requests ?? [])].sort(compareRequests));
  let selectedRequest = $derived.by(() => requests.find((request) => request.request_id === selectedRequestId) ?? requests[0] ?? null);
  let selectedTaskRequestSummary = $derived.by(() => {
    if (!selectedTask) return undefined;
    if (requestsPayload?.task_id === selectedTask.task_id) {
      return requestsPayload.summary ?? selectedTask.request_summary;
    }
    return selectedTask.request_summary;
  });
  let requestListEmpty = $derived(hasLoadedRequests && !requestsLoading && requests.length === 0);
  let logsEmpty = $derived(hasLoadedLogs && !logsLoading && taskLogs.length === 0);
  let taskListEmpty = $derived(hasLoadedTasks && !tasksLoading && sortedTasks.length === 0);
  let streamStatusLabel = $derived(getStreamStatusLabel(streamState));
  let counts = $derived.by(() => {
    const summary = {
      total: sortedTasks.length,
      queued: 0,
      running: 0,
      failed: 0,
      completed: 0,
    };

    for (const task of sortedTasks) {
      switch (task.status) {
        case 'queued':
          summary.queued += 1;
          break;
        case 'running':
          summary.running += 1;
          break;
        case 'failed':
          summary.failed += 1;
          break;
        case 'completed':
          summary.completed += 1;
          break;
        default:
          break;
      }
    }

    return summary;
  });
  let statCards = $derived.by(() => [
    { key: 'total', label: '最近任务数量', value: String(counts.total) },
    { key: 'running', label: '进行中', value: String(counts.running) },
    { key: 'queued', label: '排队中', value: String(counts.queued) },
    { key: 'failed', label: '失败', value: String(counts.failed) },
    { key: 'completed', label: '已完成', value: String(counts.completed) },
  ]);
  let taskMetaRows = $derived.by(() => {
    if (!selectedTask) return [];

    return [
      { label: '任务 ID', value: selectedTask.task_id, mono: true },
      { label: '视频 ID', value: selectedTask.vid, mono: true },
      { label: '任务类型', value: selectedTask.type },
      { label: '来源类型', value: selectedTask.source_type },
      { label: '创建时间', value: formatDateTime(selectedTask.created_at) },
      { label: '更新时间', value: formatDateTime(selectedTask.updated_at) },
      { label: '最近请求时间', value: formatDateTime(selectedTask.last_request_at) },
    ];
  });
  let requestMetaRows = $derived.by(() => {
    if (!selectedRequest) return [];

    return [
      { label: '请求 ID', value: selectedRequest.request_id, mono: true },
      { label: '所属阶段', value: selectedRequest.stage },
      { label: '状态', value: selectedRequest.status },
      { label: '调用类型', value: selectedRequest.kind },
      { label: '模型', value: selectedRequest.model },
      { label: '耗时', value: formatElapsed(selectedRequest.elapsed_sec) },
      { label: '第几次尝试', value: formatPlainValue(selectedRequest.attempt) },
      { label: '开始时间', value: formatDateTime(selectedRequest.started_at) },
      { label: '更新时间', value: formatDateTime(selectedRequest.updated_at) },
      { label: '结束时间', value: formatDateTime(selectedRequest.finished_at) },
      { label: '接口分组', value: selectedRequest.endpoint },
      { label: '接口基地址', value: selectedRequest.base_url, mono: true },
      { label: '候选序号', value: formatPlainValue(selectedRequest.candidate_index) },
      { label: '请求地址', value: selectedRequest.url, mono: true },
      { label: '图片地址', value: selectedRequest.image_url, mono: true },
      { label: '任务类型', value: selectedRequest.task_type },
      { label: '内容类型', value: selectedRequest.content_kind },
      { label: '来源类型', value: selectedRequest.source_type },
      { label: '封面模式', value: selectedRequest.cover_mode },
    ];
  });
  let topNotice = $derived.by(() => {
    if (tasksError) {
      return { tone: 'danger' as NoticeTone, message: tasksError };
    }
    if (requestsError) {
      return { tone: 'danger' as NoticeTone, message: requestsError };
    }
    if (logsError) {
      return { tone: 'danger' as NoticeTone, message: logsError };
    }
    if (streamError) {
      return {
        tone: streamState === 'reconnecting' ? ('attention' as NoticeTone) : ('danger' as NoticeTone),
        message: streamError,
      };
    }
    if (noticeMessage) {
      return { tone: noticeTone, message: noticeMessage };
    }
    if (hasSessionAuth && !isAuthenticated) {
      return {
        tone: 'attention' as NoticeTone,
        message: '当前还没登录。这个面板读取任务、请求和日志都要先通过登录，点上方登录入口即可。',
      };
    }
    if (!hasSessionAuth && !hasApiToken) {
      return {
        tone: 'attention' as NoticeTone,
        message: '当前未检测到访问令牌。如果服务还在走旧鉴权，请先去系统设置里填写访问令牌。',
      };
    }
    return {
      tone: 'neutral' as NoticeTone,
      message: '这个面板会自动拉最近任务，并在任务变化后联动刷新请求明细；日志会在切换任务或手动刷新时更新。',
    };
  });

  onMount(() => {
    initialTaskId = new URLSearchParams(window.location.search).get('task_id')?.trim() || '';
    void refreshAuthState();
    void refreshTasks();
    startTaskStream();

    return () => {
      streamConnection?.close();
      streamConnection = null;
      streamState = 'idle';
    };
  });

  function clearSelectedTaskData() {
    requestsRequestSerial += 1;
    logsRequestSerial += 1;
    requestsPayload = null;
    requestsLoading = false;
    requestsError = '';
    hasLoadedRequests = false;
    lastRequestsLoadedAt = '';
    selectedRequestId = '';
    taskLogs = [];
    logsLoading = false;
    logsError = '';
    logsTruncated = false;
    hasLoadedLogs = false;
    lastLogsLoadedAt = '';
    syncedRequestsKey = '';
    syncedLogsTaskId = '';
  }

  function syncSelectedTaskData(task: TaskRecord | null, options?: { forceRequests?: boolean; forceLogs?: boolean }) {
    if (!task) {
      clearSelectedTaskData();
      return;
    }

    const refreshKey = [task.task_id, task.last_request_at ?? '', getRequestSummarySignature(task.request_summary)].join('::');

    if (options?.forceRequests || refreshKey !== syncedRequestsKey) {
      syncedRequestsKey = refreshKey;
      void refreshRequests(task.task_id);
    }

    if (options?.forceLogs || task.task_id !== syncedLogsTaskId) {
      syncedLogsTaskId = task.task_id;
      void refreshLogs(task.task_id);
    }
  }

  async function refreshAuthState() {
    hasApiToken = Boolean(getApiToken());
    try {
      const session = await fetchSessionState();
      hasSessionAuth = Boolean(session.session_enabled);
      isAuthenticated = Boolean(session.authenticated);
    } catch {
      hasSessionAuth = false;
      isAuthenticated = hasApiToken;
    }
  }

  function setNotice(tone: NoticeTone, message: string) {
    noticeTone = tone;
    noticeMessage = message;
  }

  function clearTransientNotice() {
    if (noticeTone !== 'danger') {
      noticeMessage = '';
      noticeTone = 'neutral';
    }
  }

  function handleSelectTask(taskId: string) {
    if (!taskId || taskId === selectedTaskId) return;
    selectedTaskId = taskId;
    clearSelectedTaskData();
    clearTransientNotice();
    syncSelectedTaskData(tasks.find((task) => task.task_id === taskId) ?? null, {
      forceRequests: true,
      forceLogs: true,
    });
  }

  function handleSelectRequest(requestId: string) {
    selectedRequestId = requestId;
  }

  async function handleRefreshTasks() {
    await refreshTasks(true);
  }

  async function handleRefreshRequests() {
    const task = selectedTask;
    if (!task) return;
    syncedRequestsKey = [task.task_id, task.last_request_at ?? '', getRequestSummarySignature(task.request_summary)].join('::');
    await refreshRequests(task.task_id, true);
  }

  async function handleRefreshLogs() {
    const task = selectedTask;
    if (!task) return;
    syncedLogsTaskId = task.task_id;
    await refreshLogs(task.task_id, true);
  }

  async function handleRetryPipeline() {
    const taskId = selectedTask?.task_id;
    if (!taskId || retryingTaskId === taskId) return;

    await refreshAuthState();
    retryingTaskId = taskId;

    try {
      const response = await retryTaskPipeline(taskId);
      if (response.task) {
        upsertTask(normalizeTask(response.task));
      }
      setNotice('success', '已触发完整管线重跑，左侧状态会跟着刷新。');
    } catch (error) {
      console.error('[OpsMonitor] retry pipeline failed', error);
      setNotice('danger', getFriendlyError(error, '完整管线重跑失败，请稍后再试。', '重跑完整管线'));
    } finally {
      if (retryingTaskId === taskId) {
        retryingTaskId = '';
      }
    }
  }

  async function handleBulkRerun() {
    if (bulkRunning) return;

    await refreshAuthState();
    bulkRunning = true;

    try {
      const response = await bulkRerunCurrentList();
      if (Array.isArray(response.tasks) && response.tasks.length > 0) {
        applyTaskSnapshot(response.tasks);
      }
      setNotice(
        'success',
        `批量重跑已经提交：新建 ${response.created ?? 0} 个，跳过 ${response.skipped ?? 0} 个，总计 ${response.total ?? 0} 个。`,
      );
    } catch (error) {
      console.error('[OpsMonitor] bulk rerun failed', error);
      setNotice('danger', getFriendlyError(error, '批量重跑失败，请稍后再试。', '批量重跑当前列表'));
    } finally {
      bulkRunning = false;
    }
  }

  function startTaskStream() {
    if (streamConnection) return;

    void refreshAuthState();
    streamState = 'connecting';
    streamError = '';

    streamConnection = streamTaskEvents({
      onOpen: () => {
        streamState = 'live';
        streamError = '';
      },
      onError: () => {
        void refreshAuthState();
        streamState = 'reconnecting';
        streamError = hasSessionAuth
          ? '实时连接断开了，系统会自动重连；如果一直 401，说明登录可能过期了。'
          : hasApiToken
            ? '实时连接断开了，系统会自动重连；如果一直连不上，请检查服务状态和旧 token。'
            : '实时连接没有通过鉴权，请先登录；如果服务还没切到登录，也可以去系统设置填写旧 token。';
      },
      onMessage: (message) => {
        applyTaskMessage(message);
      },
    });
  }

  async function refreshTasks(showSuccessNotice = false) {
    await refreshAuthState();

    const serial = ++tasksRequestSerial;
    tasksLoading = true;
    tasksError = '';

    try {
      const response = await listTasks(TASK_LIMIT);
      if (serial !== tasksRequestSerial) return;

      applyTaskSnapshot(response.tasks ?? []);
      hasLoadedTasks = true;
      lastTasksLoadedAt = new Date().toISOString();

      if (showSuccessNotice) {
        setNotice('success', '任务列表已刷新。');
      }
    } catch (error) {
      console.error('[OpsMonitor] refresh tasks failed', error);
      if (serial !== tasksRequestSerial) return;
      tasksError = getFriendlyError(error, '最近任务加载失败，请稍后再试。', '最近任务列表');
      hasLoadedTasks = true;
    } finally {
      if (serial === tasksRequestSerial) {
        tasksLoading = false;
      }
    }
  }

  async function refreshRequests(taskId: string, showSuccessNotice = false) {
    await refreshAuthState();

    const serial = ++requestsRequestSerial;
    requestsLoading = true;
    requestsError = '';
    if (requestsPayload?.task_id !== taskId) {
      requestsPayload = null;
      selectedRequestId = '';
      hasLoadedRequests = false;
    }

    try {
      const payload = await getTaskRequests(taskId);
      if (serial !== requestsRequestSerial) return;

      const normalized = normalizeRequestsPayload(payload, taskId);
      requestsPayload = normalized;
      hasLoadedRequests = true;
      lastRequestsLoadedAt = new Date().toISOString();

      if (!selectedRequestId || !normalized.requests.some((request) => request.request_id === selectedRequestId)) {
        selectedRequestId = normalized.requests[0]?.request_id ?? '';
      }

      if (showSuccessNotice) {
        setNotice('success', '请求明细已刷新。');
      }
    } catch (error) {
      console.error('[OpsMonitor] refresh requests failed', error);
      if (serial !== requestsRequestSerial) return;
      requestsError = getFriendlyError(error, '请求明细加载失败，请稍后再试。', '任务请求列表');
      requestsPayload = { task_id: taskId, requests: [] };
      selectedRequestId = '';
      hasLoadedRequests = true;
    } finally {
      if (serial === requestsRequestSerial) {
        requestsLoading = false;
      }
    }
  }

  async function refreshLogs(taskId: string, showSuccessNotice = false) {
    await refreshAuthState();

    const serial = ++logsRequestSerial;
    logsLoading = true;
    logsError = '';
    if (selectedTask?.task_id === taskId) {
      hasLoadedLogs = false;
    }

    try {
      const response = await getTaskLogs(taskId, LOG_LIMIT);
      if (serial !== logsRequestSerial) return;

      taskLogs = Array.isArray(response.logs) ? response.logs.map((line) => String(line ?? '')) : [];
      logsTruncated = Boolean(response.truncated);
      hasLoadedLogs = true;
      lastLogsLoadedAt = new Date().toISOString();

      if (showSuccessNotice) {
        setNotice('success', '日志已刷新。');
      }
    } catch (error) {
      console.error('[OpsMonitor] refresh logs failed', error);
      if (serial !== logsRequestSerial) return;
      logsError = getFriendlyError(error, '任务日志加载失败，请稍后再试。', '任务日志');
      taskLogs = [];
      logsTruncated = false;
      hasLoadedLogs = true;
    } finally {
      if (serial === logsRequestSerial) {
        logsLoading = false;
      }
    }
  }

  function applyTaskMessage(message: TaskSseMessage) {
    if ('tasks' in message) {
      applyTaskSnapshot(message.tasks ?? []);
      return;
    }

    const current = tasks.find((task) => task.task_id === message.task_id);
    const nextTask = normalizeTask({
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
      can_retry_pipeline: message.can_retry_pipeline ?? current?.can_retry_pipeline,
      error_code: message.error_code ?? current?.error_code,
      failed_stage: message.failed_stage ?? current?.failed_stage,
      artifact_incomplete: message.artifact_incomplete ?? current?.artifact_incomplete,
      artifact_summary: message.artifact_summary ?? current?.artifact_summary,
      request_summary: message.request_summary ?? current?.request_summary,
      last_request_at: message.last_request_at ?? current?.last_request_at,
      has_request_details: message.has_request_details ?? current?.has_request_details,
      updated_at: Number.isFinite(message.ts) ? new Date(message.ts).toISOString() : current?.updated_at,
    });

    upsertTask(nextTask);
  }

  function applyTaskSnapshot(snapshot: TaskRecord[]) {
    let merged = tasks.slice();

    for (const task of snapshot) {
      merged = mergeTaskIntoList(merged, normalizeTask(task));
    }

    replaceTasks(merged);
  }

  function upsertTask(nextTask: TaskRecord) {
    replaceTasks(mergeTaskIntoList(tasks, nextTask));
  }

  function mergeTaskIntoList(list: TaskRecord[], nextTask: TaskRecord) {
    const index = list.findIndex((task) => task.task_id === nextTask.task_id);
    if (index === -1) {
      return [...list, nextTask];
    }

    const nextList = list.slice();
    nextList[index] = nextTask;
    return nextList;
  }

  function replaceTasks(nextTasks: TaskRecord[]) {
    const ordered = [...nextTasks].sort(compareTasks);
    tasks = ordered;

    if (ordered.length === 0) {
      selectedTaskId = '';
      clearSelectedTaskData();
      return;
    }

    if (initialTaskId && ordered.some((task) => task.task_id === initialTaskId)) {
      selectedTaskId = initialTaskId;
      initialTaskId = '';
    } else if (!selectedTaskId || !ordered.some((task) => task.task_id === selectedTaskId)) {
      selectedTaskId = ordered[0].task_id;
    }

    syncSelectedTaskData(ordered.find((task) => task.task_id === selectedTaskId) ?? null);
  }

  function normalizeTask(task: Partial<TaskRecord> & Pick<TaskRecord, 'task_id'>): TaskRecord {
    const fallbackLine =
      typeof task.last_line === 'string' && task.last_line
        ? task.last_line
        : typeof task.line === 'string'
          ? task.line
          : '';

    return {
      ...task,
      task_id: task.task_id,
      vid: toStringOrFallback(task.vid, '—'),
      type: toStringOrFallback(task.type, 'unknown'),
      title: toStringOrFallback(task.title, '未命名任务'),
      status: toStringOrFallback(task.status, 'queued'),
      progress: clampProgress(task.progress),
      stage: toStringOrFallback(task.stage, '等待开始'),
      error: toStringOrFallback(task.error),
      line: toStringOrFallback(task.line, fallbackLine),
      last_line: fallbackLine,
      can_retry_sync: Boolean(task.can_retry_sync),
      can_retry_pipeline: Boolean(task.can_retry_pipeline),
      error_code: toStringOrFallback(task.error_code),
      failed_stage: toStringOrFallback(task.failed_stage),
      artifact_incomplete: Boolean(task.artifact_incomplete),
      artifact_summary: task.artifact_summary,
      content_kind: toOptionalString(task.content_kind),
      task_kind: toOptionalString(task.task_kind),
      visibility: toOptionalString(task.visibility),
      created_at: toOptionalString(task.created_at),
      started_at: typeof task.started_at === 'string' || task.started_at === null ? task.started_at : undefined,
      finished_at: typeof task.finished_at === 'string' || task.finished_at === null ? task.finished_at : undefined,
      source_type: toOptionalString(task.source_type),
      source_url: toOptionalString(task.source_url),
      updated_at: toOptionalString(task.updated_at),
      request_summary: normalizeRequestSummary(task.request_summary),
      last_request_at: toOptionalString(task.last_request_at),
      has_request_details: Boolean(task.has_request_details),
    } as TaskRecord;
  }

  function normalizeRequestsPayload(payload: TaskRequestsPayload, taskId: string): TaskRequestsPayload {
    const requests = Array.isArray(payload.requests)
      ? payload.requests.map((request, index) => normalizeRequestRecord(request, taskId, index))
      : [];

    return {
      task_id: taskId,
      vid: toOptionalString(payload.vid),
      title: toOptionalString(payload.title),
      type: toOptionalString(payload.type),
      updated_at: toOptionalString(payload.updated_at),
      summary: normalizeRequestSummary(payload.summary),
      requests,
    };
  }

  function normalizeRequestRecord(request: TaskRequestRecord, taskId: string, index: number): TaskRequestRecord {
    return {
      ...request,
      request_id: toStringOrFallback(request.request_id, `${taskId}-${index + 1}`),
      task_id: toOptionalString(request.task_id) ?? taskId,
      vid: toOptionalString(request.vid),
      stage: toOptionalString(request.stage),
      kind: toOptionalString(request.kind),
      status: toOptionalString(request.status),
      started_at: toOptionalString(request.started_at),
      updated_at: toOptionalString(request.updated_at),
      finished_at: toOptionalString(request.finished_at),
      elapsed_sec: toOptionalNumber(request.elapsed_sec),
      attempt: toOptionalNumber(request.attempt),
      model: toOptionalString(request.model),
      endpoint: toOptionalString(request.endpoint),
      base_url: toOptionalString(request.base_url),
      candidate_index: toOptionalNumber(request.candidate_index),
      url: toOptionalString(request.url),
      stream: Boolean(request.stream),
      system_prompt: toOptionalString(request.system_prompt),
      user_prompt: toOptionalString(request.user_prompt),
      response_text: toOptionalString(request.response_text),
      error: toOptionalString(request.error),
      usage: request.usage && typeof request.usage === 'object' ? request.usage : undefined,
      image_url: toOptionalString(request.image_url),
      task_type: toOptionalString(request.task_type),
      content_kind: toOptionalString(request.content_kind),
      source_type: toOptionalString(request.source_type),
      cover_mode: toOptionalString(request.cover_mode),
    };
  }

  function normalizeRequestSummary(summary: TaskRecord['request_summary']) {
    if (!summary) return undefined;

    return {
      total: toOptionalNumber(summary.total),
      running: toOptionalNumber(summary.running),
      completed: toOptionalNumber(summary.completed),
      failed: toOptionalNumber(summary.failed),
    };
  }

  function clampProgress(value: number | null | undefined) {
    const safe = typeof value === 'number' && Number.isFinite(value) ? value : 0;
    return Math.max(0, Math.min(100, Math.round(safe)));
  }

  function compareTasks(a: TaskRecord, b: TaskRecord) {
    return getTaskSortTime(b) - getTaskSortTime(a);
  }

  function compareRequests(a: TaskRequestRecord, b: TaskRequestRecord) {
    return getRequestSortTime(b) - getRequestSortTime(a);
  }

  function getTaskSortTime(task: TaskRecord) {
    const source = task.updated_at || task.last_request_at || task.finished_at || task.started_at || task.created_at || '';
    const time = Date.parse(source);
    return Number.isFinite(time) ? time : 0;
  }

  function getRequestSortTime(request: TaskRequestRecord) {
    const source = request.started_at || request.updated_at || request.finished_at || '';
    const time = Date.parse(source);
    return Number.isFinite(time) ? time : 0;
  }

  function getStatusLabel(status: string | null | undefined) {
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

  function getStatusTone(status: string | null | undefined) {
    switch (status) {
      case 'completed':
        return 'success';
      case 'failed':
        return 'danger';
      case 'running':
        return 'accent';
      case 'queued':
        return 'neutral';
      default:
        return 'neutral';
    }
  }

  function getStreamStatusLabel(state: StreamState) {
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

  function getStreamTone(state: StreamState) {
    switch (state) {
      case 'live':
        return 'success';
      case 'reconnecting':
        return 'attention';
      case 'connecting':
        return 'neutral';
      default:
        return 'neutral';
    }
  }

  function getTaskLatestText(task: TaskRecord) {
    if (task.error) return task.error;
    if (task.last_line) return task.last_line;
    if (task.line) return task.line;
    return '还没有新的进度输出。';
  }

  function getRequestSummarySignature(summary: TaskRecord['request_summary']) {
    if (!summary) return '';
    return [summary.total ?? '', summary.running ?? '', summary.completed ?? '', summary.failed ?? ''].join('/');
  }

  function getRequestSummaryText(summary: TaskRecord['request_summary']) {
    if (!summary) return '暂无请求摘要。';

    const parts = [
      ['总数', summary.total],
      ['进行中', summary.running],
      ['完成', summary.completed],
      ['失败', summary.failed],
    ]
      .filter(([, value]) => typeof value === 'number' && Number.isFinite(value))
      .map(([label, value]) => `${label} ${value}`);

    return parts.length > 0 ? parts.join(' / ') : '暂无请求摘要。';
  }

  function formatDateTime(value: string | null | undefined) {
    if (!value) return '—';
    const time = Date.parse(value);
    if (!Number.isFinite(time)) return value;
    return new Date(time).toLocaleString('zh-CN', {
      hour12: false,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
    });
  }

  function formatCompactDateTime(value: string | null | undefined) {
    if (!value) return '—';
    const time = Date.parse(value);
    if (!Number.isFinite(time)) return value;
    return new Date(time).toLocaleString('zh-CN', {
      hour12: false,
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    });
  }

  function formatElapsed(value: number | null | undefined) {
    if (typeof value !== 'number' || !Number.isFinite(value)) return '—';
    if (value >= 60) {
      const minutes = Math.floor(value / 60);
      const seconds = value % 60;
      return `${minutes}m ${seconds.toFixed(seconds >= 10 ? 0 : 1)}s`;
    }
    if (value >= 1) return `${value.toFixed(value >= 10 ? 0 : 1)}s`;
    return `${Math.round(value * 1000)}ms`;
  }

  function formatPlainValue(value: unknown) {
    if (value === null || value === undefined || value === '') return '—';
    if (typeof value === 'number') return Number.isFinite(value) ? String(value) : '—';
    if (typeof value === 'boolean') return value ? 'true' : 'false';
    return String(value);
  }

  function formatJson(value: unknown) {
    if (value === null || value === undefined || value === '') return '暂无内容。';
    if (typeof value === 'string') return value;
    try {
      return JSON.stringify(value, null, 2) || '暂无内容。';
    } catch {
      return String(value);
    }
  }

  function getFriendlyError(error: unknown, fallback: string, target: string) {
    if (isUnauthorizedError(error)) {
      return hasSessionAuth
        ? `${target}返回了 401。当前登录可能过期了，请先去登录页重新登录。`
        : hasApiToken
          ? `${target}返回了 401。当前旧 token 可能失效了，请先去系统设置里更新访问令牌。`
          : `${target}返回了 401。请先去登录页登录；如果服务还没切到登录，也可以去系统设置填写旧 token。`;
    }
    return toErrorMessage(error, fallback);
  }

  function isUnauthorizedError(error: unknown): boolean {
    return typeof error === 'object' && error !== null && 'status' in error && (error as { status?: number }).status === 401;
  }

  function toErrorMessage(error: unknown, fallback: string) {
    if (error instanceof Error && error.message) return error.message;
    if (typeof error === 'string' && error.trim()) return error;
    return fallback;
  }

  function toStringOrFallback(value: unknown, fallback = '') {
    return typeof value === 'string' && value.trim() ? value : fallback;
  }

  function toOptionalString(value: unknown) {
    return typeof value === 'string' && value.trim() ? value : undefined;
  }

  function toOptionalNumber(value: unknown) {
    return typeof value === 'number' && Number.isFinite(value) ? value : undefined;
  }

  function cx(...values: Array<string | false | null | undefined>) {
    return values.filter(Boolean).join(' ');
  }
</script>

<section class="ops-monitor">
  <header class="ops-toolbar panel">
    <div class="toolbar-row">
      <div class="toolbar-copy">
        <p class="eyebrow">VidAudit / 运行监控</p>
        <h1>后台任务运行监控</h1>
        <p>左边看最近任务，右边直接看详情、日志和请求明细。</p>
      </div>

      <div class="toolbar-actions">
        <div class={cx('connection-pill', `tone-${getStreamTone(streamState)}`)}>
          <span class="connection-pill__dot"></span>
          <span>{streamStatusLabel}</span>
        </div>

        <button class="button secondary" type="button" onclick={handleRefreshTasks} disabled={tasksLoading}>
          {tasksLoading ? '刷新中…' : '刷新列表'}
        </button>

        <button class="button primary" type="button" onclick={handleBulkRerun} disabled={bulkRunning}>
          {bulkRunning ? '批量重跑中…' : '批量重跑当前列表'}
        </button>
      </div>
    </div>

    <div class="stats-grid">
      {#each statCards as item (item.key)}
        <article class="stat-card">
          <span class="stat-card__label">{item.label}</span>
          <strong class="stat-card__value">{item.value}</strong>
        </article>
      {/each}
    </div>

    <div class={cx('notice', `tone-${topNotice.tone}`)}>
      <strong>提示</strong>
      <span>{topNotice.message}</span>
    </div>
  </header>

  <div class="ops-layout">
    <section class="panel task-panel">
      <div class="section-head">
        <div>
          <p class="section-kicker">任务列表</p>
          <h2>按更新时间倒序</h2>
        </div>
        <p class="section-meta">{lastTasksLoadedAt ? `最近刷新 ${formatCompactDateTime(lastTasksLoadedAt)}` : '等待首次加载'}</p>
      </div>

      {#if tasksLoading && !hasLoadedTasks}
        <div class="empty-state">正在拉最近任务…</div>
      {:else if taskListEmpty}
        <div class="empty-state">{tasksError || '当前还没有可展示的任务。'}</div>
      {:else}
        <div class="task-list">
          {#each sortedTasks as task (task.task_id)}
            <button
              class={cx('task-item', selectedTaskId === task.task_id && 'is-selected')}
              type="button"
              aria-pressed={selectedTaskId === task.task_id}
              onclick={() => handleSelectTask(task.task_id)}
            >
              <div class="task-item__top">
                <div class="task-item__title-wrap">
                  <p class="task-item__title">{task.title}</p>
                  <p class="task-item__vid mono">{task.vid}</p>
                </div>
                <span class={cx('status-chip', `tone-${getStatusTone(task.status)}`)}>{getStatusLabel(task.status)}</span>
              </div>

              <div class="task-item__meta-row mono">
                <span>{formatCompactDateTime(task.updated_at || task.last_request_at || task.created_at)}</span>
                <span>{task.stage || '—'}</span>
                <span>{task.progress}%</span>
              </div>

              <div class="progress-track" aria-hidden="true">
                <span class="progress-fill" style:width={`${task.progress}%`}></span>
              </div>

              <p class="task-item__latest">{getTaskLatestText(task)}</p>
              <p class="task-item__summary">{getRequestSummaryText(task.request_summary)}</p>
            </button>
          {/each}
        </div>
      {/if}
    </section>

    <div class="detail-column">
      <section class="panel detail-panel">
        <div class="section-head section-head--with-actions">
          <div>
            <p class="section-kicker">任务详情</p>
            <h2>{selectedTask?.title || '未选中任务'}</h2>
          </div>

          <div class="inline-actions">
            <button class="button secondary" type="button" onclick={handleRefreshRequests} disabled={!selectedTask || requestsLoading}>
              {requestsLoading ? '刷新请求明细…' : '刷新请求明细'}
            </button>

            {#if selectedTask?.can_retry_pipeline}
              <button
                class="button primary"
                type="button"
                onclick={handleRetryPipeline}
                disabled={retryingTaskId === selectedTask.task_id}
              >
                {retryingTaskId === selectedTask.task_id ? '重跑中…' : '重跑完整管线'}
              </button>
            {/if}
          </div>
        </div>

        {#if !selectedTask}
          <div class="empty-state">左边选一个任务，这里就会显示基本信息和请求摘要。</div>
        {:else}
          <div class="meta-grid task-meta-grid">
            {#each taskMetaRows as item (item.label)}
              <div class="meta-card">
                <span class="meta-card__label">{item.label}</span>
                <span class={cx('meta-card__value', item.mono && 'mono')}>{item.value}</span>
              </div>
            {/each}
          </div>

          <div class="summary-card">
            <div>
              <p class="section-kicker">请求摘要</p>
              <p class="summary-card__value">{getRequestSummaryText(selectedTaskRequestSummary)}</p>
            </div>
            <p class="summary-card__detail">{selectedTaskLatestText}</p>
          </div>
        {/if}
      </section>

      <section class="panel logs-panel">
        <div class="section-head section-head--with-actions">
          <div>
            <p class="section-kicker">最近日志</p>
            <h2>最近 {LOG_LIMIT} 条</h2>
          </div>
          <div class="inline-actions">
            <p class="section-meta">{lastLogsLoadedAt ? `最近刷新 ${formatCompactDateTime(lastLogsLoadedAt)}` : ''}</p>
            <button class="button secondary" type="button" onclick={handleRefreshLogs} disabled={!selectedTask || logsLoading}>
              {logsLoading ? '刷新中…' : '刷新日志'}
            </button>
          </div>
        </div>

        {#if !selectedTask}
          <div class="empty-state">先在左边选一个任务，再看这条任务的日志。</div>
        {:else if logsLoading && !hasLoadedLogs}
          <div class="empty-state">正在拉这条任务的日志…</div>
        {:else if logsEmpty}
          <div class="empty-state">{logsError || '这条任务暂时还没有日志。'}</div>
        {:else}
          <div class="logs-list">
            {#each taskLogs as line, index (`${index}-${line}`)}
              <div class="log-row">
                <span class="log-index mono">{index + 1}</span>
                <pre class="log-line">{line}</pre>
              </div>
            {/each}
          </div>

          {#if logsTruncated}
            <p class="section-footnote">日志只保留最近 {LOG_LIMIT} 条，想看更早的需要调后端 limit。</p>
          {/if}
        {/if}
      </section>

      <div class="request-region">
        <section class="panel request-list-panel">
          <div class="section-head">
            <div>
              <p class="section-kicker">请求列表</p>
              <h2>按开始时间倒序</h2>
            </div>
            <p class="section-meta">{lastRequestsLoadedAt ? `最近刷新 ${formatCompactDateTime(lastRequestsLoadedAt)}` : '等待刷新'}</p>
          </div>

          {#if !selectedTask}
            <div class="empty-state">先选任务，下面才有请求列表。</div>
          {:else if requestsLoading && !hasLoadedRequests}
            <div class="empty-state">正在拉请求明细…</div>
          {:else if requestListEmpty}
            <div class="empty-state">{requestsError || '这条任务还没有请求记录。'}</div>
          {:else}
            <div class="request-list">
              {#each requests as request (request.request_id)}
                <button
                  class={cx('request-item', selectedRequest?.request_id === request.request_id && 'is-selected')}
                  type="button"
                  aria-pressed={selectedRequest?.request_id === request.request_id}
                  onclick={() => handleSelectRequest(request.request_id)}
                >
                  <div class="request-item__top">
                    <strong class="request-item__stage">{request.stage || 'unknown'}</strong>
                    <span class={cx('status-chip', `tone-${getStatusTone(request.status)}`)}>{getStatusLabel(request.status)}</span>
                  </div>

                  <div class="request-item__meta mono">
                    <span>{request.kind || '—'}</span>
                    <span>{request.model || '—'}</span>
                  </div>

                  <div class="request-item__meta mono">
                    <span>{formatElapsed(request.elapsed_sec)}</span>
                    <span>第 {formatPlainValue(request.attempt)} 次</span>
                  </div>

                  <p class="request-item__time mono">{formatCompactDateTime(request.started_at)}</p>
                </button>
              {/each}
            </div>
          {/if}
        </section>

        <section class="panel request-detail-panel">
          <div class="section-head">
            <div>
              <p class="section-kicker">请求详情</p>
              <h2>{selectedRequest?.request_id || '未选中请求'}</h2>
            </div>
          </div>

          {#if !selectedTask}
            <div class="empty-state">先选任务，再点下面某条请求看完整内容。</div>
          {:else if requests.length === 0}
            <div class="empty-state">当前任务还没有请求明细。</div>
          {:else if !selectedRequest}
            <div class="empty-state">点左侧某条请求，这里会展开完整的提示词、模型回复和报错信息。</div>
          {:else}
            <div class="meta-grid request-meta-grid">
              {#each requestMetaRows as item (item.label)}
                <div class="meta-card">
                  <span class="meta-card__label">{item.label}</span>
                  <span class={cx('meta-card__value', item.mono && 'mono')}>{item.value}</span>
                </div>
              {/each}
            </div>

            <div class="detail-stack">
              <section class="text-panel">
                <div class="text-panel__head">系统提示词</div>
                <pre class="text-panel__body">{selectedRequest.system_prompt || '暂无内容。'}</pre>
              </section>

              <section class="text-panel">
                <div class="text-panel__head">用户提示词</div>
                <pre class="text-panel__body">{selectedRequest.user_prompt || '暂无内容。'}</pre>
              </section>

              <section class="text-panel">
                <div class="text-panel__head">模型回复</div>
                <pre class="text-panel__body">{selectedRequest.response_text || '暂无内容。'}</pre>
              </section>

              <section class="text-panel">
                <div class="text-panel__head">报错信息</div>
                <pre class="text-panel__body">{selectedRequest.error || '暂无内容。'}</pre>
              </section>

              <section class="text-panel">
                <div class="text-panel__head">用量统计</div>
                <pre class="text-panel__body">{formatJson(selectedRequest.usage)}</pre>
              </section>
            </div>
          {/if}
        </section>
      </div>
    </div>
  </div>
</section>

<style>
  .ops-monitor {
    --panel: var(--surface-container-lowest);
    --panel-2: var(--surface-container-low);
    --panel-3: var(--surface-container);
    --line: var(--panel-border);
    --line-strong: var(--panel-border-strong);
    --text-primary: var(--text-primary);
    --text-secondary: var(--text-secondary);
    --text-muted: var(--text-muted);
    --accent: var(--accent);
    --accent-soft: var(--highlight-bg);
    --accent-line: var(--highlight-border);
    --danger: var(--danger);
    --success: color-mix(in srgb, var(--accent) 45%, #7fdf96 55%);
    display: grid;
    gap: 14px;
    color: var(--text-primary);
    width: 100%;
    max-width: 100%;
  }

  .panel {
    border: 1px solid var(--line);
    background: color-mix(in srgb, var(--panel) 96%, transparent);
    min-width: 0;
  }

  .ops-toolbar {
    padding: 16px;
    display: grid;
    gap: 14px;
  }

  .toolbar-row {
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 16px;
  }

  .toolbar-copy {
    display: grid;
    gap: 6px;
  }

  .eyebrow,
  .section-kicker,
  .meta-card__label,
  .stat-card__label,
  .text-panel__head,
  .notice strong {
    margin: 0;
    font-size: 11px;
    line-height: 1.3;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    color: var(--text-muted);
  }

  h1,
  h2,
  p {
    margin: 0;
  }

  h1 {
    font-size: 26px;
    line-height: 1.05;
    letter-spacing: -0.04em;
  }

  h2 {
    font-size: 16px;
    line-height: 1.2;
    letter-spacing: -0.02em;
  }

  .toolbar-copy p:last-child,
  .summary-card__detail,
  .section-meta,
  .section-footnote,
  .empty-state,
  .task-item__latest,
  .task-item__summary,
  .log-line,
  .request-item__time {
    color: var(--text-secondary);
    line-height: 1.55;
  }

  .toolbar-actions,
  .inline-actions {
    display: flex;
    align-items: center;
    justify-content: flex-end;
    gap: 10px;
    flex-wrap: wrap;
  }

  .connection-pill,
  .status-chip {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    border: 1px solid var(--line);
    background: color-mix(in srgb, var(--panel-2) 92%, transparent);
    padding: 7px 10px;
    font-size: 12px;
    line-height: 1;
    color: var(--text-primary);
    white-space: nowrap;
  }

  .connection-pill__dot {
    width: 8px;
    height: 8px;
    background: currentColor;
    flex-shrink: 0;
  }

  .tone-neutral {
    color: var(--text-secondary);
  }

  .tone-accent {
    color: var(--accent);
  }

  .tone-success {
    color: var(--success);
  }

  .tone-danger {
    color: var(--danger);
  }

  .tone-attention {
    color: color-mix(in srgb, var(--accent) 42%, #ffcf70 58%);
  }

  .button {
    appearance: none;
    border: 1px solid var(--line);
    background: color-mix(in srgb, var(--panel-2) 92%, transparent);
    color: var(--text-primary);
    padding: 9px 12px;
    font: inherit;
    line-height: 1;
    cursor: pointer;
  }

  .button:hover:enabled {
    border-color: var(--line-strong);
    background: color-mix(in srgb, var(--panel-3) 92%, transparent);
  }

  .button:disabled {
    cursor: not-allowed;
    opacity: 0.5;
  }

  .button.primary {
    border-color: color-mix(in srgb, var(--accent) 30%, var(--line));
    background: color-mix(in srgb, var(--accent-soft) 78%, var(--panel));
  }

  .button.secondary {
    background: color-mix(in srgb, var(--panel) 98%, transparent);
  }

  .stats-grid {
    display: grid;
    grid-template-columns: repeat(5, minmax(0, 1fr));
    gap: 10px;
  }

  .stat-card {
    border: 1px solid var(--line);
    background: color-mix(in srgb, var(--panel-2) 92%, transparent);
    padding: 12px;
    display: grid;
    gap: 6px;
  }

  .stat-card__value {
    font-size: 24px;
    line-height: 1;
    letter-spacing: -0.04em;
  }

  .notice {
    border: 1px solid var(--line);
    padding: 11px 12px;
    display: grid;
    gap: 4px;
    background: color-mix(in srgb, var(--panel-2) 90%, transparent);
  }

  .notice.tone-danger {
    border-color: color-mix(in srgb, var(--danger) 35%, var(--line));
    background: color-mix(in srgb, var(--danger) 8%, var(--panel));
  }

  .notice.tone-success {
    border-color: color-mix(in srgb, var(--success) 35%, var(--line));
    background: color-mix(in srgb, var(--success) 8%, var(--panel));
  }

  .notice.tone-attention {
    border-color: color-mix(in srgb, #ffcf70 35%, var(--line));
    background: color-mix(in srgb, #ffcf70 8%, var(--panel));
  }

  .ops-layout {
    display: grid;
    grid-template-columns: minmax(320px, 380px) minmax(0, 1fr);
    gap: 14px;
    min-height: 0;
    align-items: start;
  }

  .task-panel,
  .detail-column,
  .request-region {
    min-height: 0;
  }

  .task-panel,
  .detail-panel,
  .logs-panel,
  .request-list-panel,
  .request-detail-panel {
    padding: 14px;
    display: grid;
    gap: 12px;
    align-content: start;
  }

  .detail-column {
    display: grid;
    gap: 14px;
    min-width: 0;
    align-content: start;
  }

  .request-region {
    display: grid;
    grid-template-columns: minmax(280px, 360px) minmax(0, 1fr);
    gap: 14px;
    align-items: start;
  }

  .section-head {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 12px;
  }

  .section-head--with-actions {
    align-items: center;
  }

  .task-list,
  .request-list,
  .logs-list,
  .detail-stack {
    min-height: 0;
  }

  .task-list {
    display: grid;
    gap: 10px;
    max-height: 72vh;
    overflow: auto;
    padding-right: 2px;
  }

  .task-item,
  .request-item {
    width: 100%;
    appearance: none;
    border: 1px solid var(--line);
    background: color-mix(in srgb, var(--panel) 98%, transparent);
    color: inherit;
    text-align: left;
    cursor: pointer;
  }

  .task-item {
    padding: 12px;
    display: grid;
    gap: 10px;
  }

  .request-item {
    padding: 11px;
    display: grid;
    gap: 8px;
  }

  .task-item:hover,
  .request-item:hover {
    border-color: var(--line-strong);
    background: color-mix(in srgb, var(--panel-2) 88%, transparent);
  }

  .task-item.is-selected,
  .request-item.is-selected {
    border-color: color-mix(in srgb, var(--accent) 34%, var(--line));
    background: color-mix(in srgb, var(--accent-soft) 82%, var(--panel));
    box-shadow: inset 2px 0 0 var(--accent);
  }

  .task-item__top,
  .request-item__top {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 10px;
  }

  .task-item__title-wrap {
    display: grid;
    gap: 4px;
    min-width: 0;
  }

  .task-item__title,
  .request-item__stage {
    font-weight: 700;
    color: var(--text-primary);
  }

  .task-item__title {
    line-height: 1.35;
    display: -webkit-box;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
    overflow: hidden;
  }

  .task-item__vid,
  .task-item__meta-row,
  .request-item__meta,
  .meta-card__value.mono,
  .section-meta,
  .mono {
    font-size: 12px;
    color: var(--text-muted);
    word-break: break-all;
  }

  .task-item__meta-row,
  .request-item__meta {
    display: flex;
    flex-wrap: wrap;
    gap: 8px 12px;
  }

  .progress-track {
    position: relative;
    width: 100%;
    height: 6px;
    background: color-mix(in srgb, var(--panel-3) 90%, transparent);
    overflow: hidden;
  }

  .progress-fill {
    position: absolute;
    inset: 0 auto 0 0;
    background: color-mix(in srgb, var(--accent) 66%, var(--success));
  }

  .task-item__latest,
  .task-item__summary {
    font-size: 13px;
    display: -webkit-box;
    -webkit-box-orient: vertical;
    overflow: hidden;
  }

  .task-item__latest {
    -webkit-line-clamp: 3;
  }

  .task-item__summary {
    -webkit-line-clamp: 2;
    color: var(--text-muted);
  }

  .meta-grid {
    display: grid;
    gap: 10px;
  }

  .task-meta-grid {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }

  .request-meta-grid {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }

  .meta-card {
    border: 1px solid var(--line);
    background: color-mix(in srgb, var(--panel-2) 90%, transparent);
    padding: 10px;
    display: grid;
    gap: 6px;
    min-width: 0;
  }

  .meta-card__value {
    color: var(--text-primary);
    line-height: 1.5;
    word-break: break-word;
  }

  .summary-card {
    border: 1px solid var(--line);
    background: color-mix(in srgb, var(--panel) 98%, transparent);
    padding: 12px;
    display: grid;
    gap: 8px;
  }

  .summary-card__value {
    font-size: 15px;
    line-height: 1.5;
    color: var(--text-primary);
  }

  .logs-list {
    display: grid;
    gap: 8px;
    max-height: 24rem;
    overflow: auto;
    padding-right: 2px;
  }

  .log-row {
    display: grid;
    grid-template-columns: 42px minmax(0, 1fr);
    gap: 8px;
    border: 1px solid var(--line);
    background: color-mix(in srgb, var(--panel) 98%, transparent);
    padding: 8px 10px;
  }

  .log-index {
    color: var(--text-muted);
    line-height: 1.5;
  }

  .log-line,
  .text-panel__body {
    margin: 0;
    font: inherit;
    white-space: pre-wrap;
    word-break: break-word;
  }

  .request-list {
    display: grid;
    gap: 10px;
    max-height: 36rem;
    overflow: auto;
    padding-right: 2px;
  }

  .detail-stack {
    display: grid;
    gap: 12px;
  }

  .text-panel {
    border: 1px solid var(--line);
    background: color-mix(in srgb, var(--panel) 98%, transparent);
    display: grid;
    gap: 0;
  }

  .text-panel__head {
    padding: 9px 10px;
    border-bottom: 1px solid var(--line);
    background: color-mix(in srgb, var(--panel-2) 92%, transparent);
  }

  .text-panel__body {
    padding: 11px 10px;
    min-height: 3rem;
    max-height: 16rem;
    overflow: auto;
    color: var(--text-primary);
    line-height: 1.6;
  }

  .empty-state {
    border: 1px dashed var(--line);
    background: color-mix(in srgb, var(--panel-2) 88%, transparent);
    padding: 16px;
  }

  @media (max-width: 1360px) {
    .stats-grid,
    .task-meta-grid,
    .request-meta-grid {
      grid-template-columns: repeat(2, minmax(0, 1fr));
    }

    .request-region {
      grid-template-columns: 1fr;
    }
  }

  @media (max-width: 1080px) {
    .ops-layout,
    .stats-grid,
    .task-meta-grid,
    .request-meta-grid {
      grid-template-columns: 1fr;
    }

    .toolbar-row,
    .section-head,
    .section-head--with-actions {
      flex-direction: column;
      align-items: stretch;
    }

    .toolbar-actions,
    .inline-actions {
      justify-content: flex-start;
    }
  }
</style>
