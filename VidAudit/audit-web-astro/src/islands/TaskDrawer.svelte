<script lang="ts">
  import { onDestroy } from 'svelte';
  import { archiveTasks, cancelTask, deleteTask, getApiToken, getTaskLogs, getTaskSummary, listTasks, retryTaskPipeline, retryTaskSync, streamTaskEvents, submitAnalyze, submitAnalyzeDocument, submitAnalyzeLocalVideo, submitAnalyzeText } from '../lib/api';
  import type { TaskRecord, TaskSseMessage, TaskSummaryPayload } from '../lib/report-types';
  import {
    getSubmitGuidanceDescription,
    getSubmitGuidanceFootnote,
    getSubmitGuidanceTitle,
    getSubmitGuidanceTone,
    shouldTreatTaskAsWarning,
  } from '../lib/task-guidance';

  type DrawerTab = 'video' | 'local-video' | 'document' | 'text' | 'recent';
  type StreamState = 'idle' | 'connecting' | 'live' | 'reconnecting';
  type NoticeTone = 'neutral' | 'success' | 'danger';
  type TaskBucketFilter = 'workbench' | 'active' | 'needs_attention' | 'done' | 'history' | 'archived' | 'all';
  type TaskFilterOption = {
    key: TaskBucketFilter;
    label: string;
    count: number;
    tone: 'neutral' | 'success' | 'danger' | 'accent';
    hint: string;
  };
  type GuidanceActionVariant = 'primary' | 'secondary';
  type SubmitGuidanceAction =
    | {
        key: 'open-report' | 'compare';
        kind: 'link';
        label: string;
        href: string;
        variant: GuidanceActionVariant;
      }
    | {
        key: 'refresh-logs' | 'retry-sync' | 'retry-pipeline' | 'focus-task';
        kind: 'button';
        label: string;
        variant: GuidanceActionVariant;
      };

  const MIN_TEXT_LENGTH = 20;
  const TASK_LIMIT = 30;
  const LOG_LIMIT = 80;

  let isOpen = $state(false);
  let activeTab = $state<DrawerTab>('video');
  let hasBootstrappedRecent = $state(false);

  let videoUrl = $state('');
  let videoTitle = $state('');
  let videoError = $state('');
  let videoSubmitting = $state(false);

  let localVideoFile = $state<File | null>(null);
  let localVideoTitle = $state('');
  let localVideoError = $state('');
  let localVideoSubmitting = $state(false);

  let documentFile = $state<File | null>(null);
  let documentTitle = $state('');
  let documentError = $state('');
  let documentSubmitting = $state(false);

  let textContent = $state('');
  let textTitle = $state('');
  let textError = $state('');
  let textSubmitting = $state(false);

  let tasks = $state.raw<TaskRecord[]>([]);
  let tasksLoading = $state(false);
  let tasksError = $state('');
  let taskBucketFilter = $state<TaskBucketFilter>('workbench');
  let remoteTaskSummary = $state<TaskSummaryPayload | null>(null);
  let taskSummaryLoading = $state(false);
  let taskSummaryError = $state('');
  let streamState = $state<StreamState>('idle');
  let streamError = $state('');

  let selectedTaskId = $state('');
  let hasSelectedLogs = $state(false);
  let taskLogs = $state.raw<string[]>([]);
  let logsLoading = $state(false);
  let logsError = $state('');
  let logsTruncated = $state(false);

  let retryingTaskIds = $state.raw<string[]>([]);
  let retryingPipelineTaskIds = $state.raw<string[]>([]);
  let cancellingTaskIds = $state.raw<string[]>([]);
  let deletingTaskIds = $state.raw<string[]>([]);
  let archivingTaskIds = $state.raw<string[]>([]);
  let archiveHistorySubmitting = $state(false);
  let recentNotice = $state('');
  let recentNoticeTone = $state<NoticeTone>('neutral');

  let streamConnection: ReturnType<typeof streamTaskEvents> | null = null;

  let trimmedVideoUrl = $derived(videoUrl.trim());
  let trimmedVideoTitle = $derived(videoTitle.trim());
  let videoUrlInvalid = $derived(trimmedVideoUrl.length > 0 && !isValidHttpUrl(trimmedVideoUrl));
  let videoHelperText = $derived(
    videoUrlInvalid ? '链接格式不对，请带上 http 或 https。' : '支持直接提交视频链接，标题可以留空。',
  );
  let canSubmitVideo = $derived(!videoSubmitting && trimmedVideoUrl.length > 0 && !videoUrlInvalid);

  let trimmedLocalVideoTitle = $derived(localVideoTitle.trim());
  let localVideoFileName = $derived(localVideoFile?.name ?? '');
  let localVideoFileSizeMb = $derived(localVideoFile ? localVideoFile.size / 1024 / 1024 : 0);
  let localVideoHelperText = $derived(
    localVideoFile
      ? `已选择 ${localVideoFileName}，约 ${localVideoFileSizeMb.toFixed(1)}MB。提交后会先转文字，再生成报告。`
      : '支持 mp4、mov、webm、mkv 等常见视频格式。',
  );
  let canSubmitLocalVideo = $derived(!localVideoSubmitting && Boolean(localVideoFile));

  let trimmedDocumentTitle = $derived(documentTitle.trim());
  let documentFileName = $derived(documentFile?.name ?? '');
  let documentFileSizeMb = $derived(documentFile ? documentFile.size / 1024 / 1024 : 0);
  let documentHelperText = $derived(
    documentFile
      ? `已选择 ${documentFileName}，约 ${documentFileSizeMb.toFixed(1)}MB。提交后会提取文本并删除原始文档。`
      : '支持 txt、md、csv、json、srt、vtt、docx；PDF 需服务器支持 pdftotext。',
  );
  let canSubmitDocument = $derived(!documentSubmitting && Boolean(documentFile));

  let trimmedTextContent = $derived(textContent.trim());
  let trimmedTextTitle = $derived(textTitle.trim());
  let textLength = $derived(trimmedTextContent.length);
  let textTooShort = $derived(textLength > 0 && textLength < MIN_TEXT_LENGTH);
  let textHelperText = $derived(
    textLength === 0
      ? `建议直接粘贴脚本、文案或字幕，至少 ${MIN_TEXT_LENGTH} 个字。`
      : textTooShort
        ? `内容还太短，至少 ${MIN_TEXT_LENGTH} 个字，当前 ${textLength} 字。`
        : `长度已满足要求，当前 ${textLength} 字。`,
  );
  let canSubmitText = $derived(!textSubmitting && textLength >= MIN_TEXT_LENGTH);

  let sortedTasks = $derived.by(() => [...tasks].sort(compareTasks));
  let hasTasks = $derived(sortedTasks.length > 0);
  let taskSummary = $derived.by(() => summarizeTasks(sortedTasks));
  let taskHealth = $derived.by(() => buildTaskHealthView(remoteTaskSummary, taskSummary, sortedTasks.length));
  let taskFilterOptions = $derived.by(() => buildTaskFilterOptions(taskSummary, sortedTasks.length));
  let visibleTasks = $derived.by(() => filterTasksByBucket(sortedTasks, taskBucketFilter));
  let hiddenHistoryCount = $derived(taskBucketFilter === 'workbench' ? taskSummary.history : 0);
  let archivedTaskCount = $derived(taskSummary.archived);
  let visibleTaskSummaryText = $derived(getVisibleTaskSummaryText(taskBucketFilter, visibleTasks.length, hiddenHistoryCount, archivedTaskCount));
  let recentIsEmpty = $derived(hasBootstrappedRecent && !tasksLoading && !tasksError && sortedTasks.length === 0);
  let filteredRecentIsEmpty = $derived(hasBootstrappedRecent && !tasksLoading && !tasksError && sortedTasks.length > 0 && visibleTasks.length === 0);
  let selectedTask = $derived.by(() => sortedTasks.find((task) => task.task_id === selectedTaskId) ?? null);
  let selectedTaskLatestText = $derived(selectedTask ? getTaskLatestText(selectedTask) : '');
  let streamBadgeText = $derived(getStreamStatusLabel(streamState));
  let hasLegacyToken = $derived(Boolean(getApiToken()));
  let isAuthError = $derived.by(() => tasksError.includes('401') || streamError.includes('401'));
  let authHelperText = $derived.by(() => {
    if (!isAuthError) return '';
    return hasLegacyToken
      ? '当前登录已经失效。你可以先去登录页重新登录；如果你还在用旧 token，也可以去系统设置更新它。'
      : '当前服务启用了访问保护，请先去登录页完成登录。';
  });
  let showLogsPanel = $derived(hasSelectedLogs || logsLoading || Boolean(logsError) || taskLogs.length > 0);
  let guidanceTask = $derived.by(() => selectedTask ?? visibleTasks[0] ?? sortedTasks[0] ?? null);
  let showSubmitGuidance = $derived(activeTab === 'recent' && Boolean(guidanceTask));
  let submitGuidance = $derived.by(() => {
    if (!guidanceTask) return null;

    const actions: SubmitGuidanceAction[] = [];
    const status = guidanceTask.status;
    const hasValidVid = hasValidTaskVid(guidanceTask.vid);
    const warningState = shouldTreatTaskAsWarning(guidanceTask);
    const title = getSubmitGuidanceTitle(guidanceTask);
    const description = getSubmitGuidanceDescription(guidanceTask);
    const footnote = getSubmitGuidanceFootnote(guidanceTask);
    const tone = getSubmitGuidanceTone(guidanceTask);

    if (warningState) {
      if (guidanceTask.can_retry_pipeline) {
        actions.push({
          key: 'retry-pipeline',
          kind: 'button',
          label: '重新分析（完整管线）',
          variant: 'primary',
        });
      }
      if (guidanceTask.can_retry_sync) {
        actions.push({
          key: 'retry-sync',
          kind: 'button',
          label: '重试同步',
          variant: actions.length === 0 ? 'primary' : 'secondary',
        });
      }
      if (selectedTaskId) {
        actions.push({
          key: 'refresh-logs',
          kind: 'button',
          label: '刷新日志',
          variant: actions.length === 0 ? 'primary' : 'secondary',
        });
      }
    } else if (status === 'completed' && hasValidVid) {
      actions.push({
        key: 'open-report',
        kind: 'link',
        label: '打开报告',
        href: `/r/${encodeURIComponent(guidanceTask.vid)}`,
        variant: 'primary',
      });
      actions.push({
        key: 'compare',
        kind: 'link',
        label: '打开对比工作台',
        href: `/compare?vids=${encodeURIComponent(guidanceTask.vid)}`,
        variant: 'secondary',
      });
    } else if (status === 'failed') {
      if (guidanceTask.can_retry_pipeline) {
        actions.push({
          key: 'retry-pipeline',
          kind: 'button',
          label: '重新分析（完整管线）',
          variant: 'primary',
        });
      }
      if (guidanceTask.can_retry_sync) {
        actions.push({
          key: 'retry-sync',
          kind: 'button',
          label: '重试同步',
          variant: actions.length === 0 ? 'primary' : 'secondary',
        });
      }
      if (selectedTaskId) {
        actions.push({
          key: 'refresh-logs',
          kind: 'button',
          label: '刷新日志',
          variant: actions.length === 0 ? 'primary' : 'secondary',
        });
      }
    } else if (status === 'queued' || status === 'running') {
      if (selectedTaskId) {
        actions.push({
          key: 'refresh-logs',
          kind: 'button',
          label: '刷新日志',
          variant: 'primary',
        });
      }
    } else if (hasValidVid) {
      actions.push({
        key: 'compare',
        kind: 'link',
        label: '打开对比工作台',
        href: `/compare?vids=${encodeURIComponent(guidanceTask.vid)}`,
        variant: 'secondary',
      });
    }

    if (actions.length === 0) {
      actions.push({
        key: 'focus-task',
        kind: 'button',
        label: '继续看最近任务',
        variant: 'secondary',
      });
    }

    return {
      task: guidanceTask,
      title,
      description,
      footnote,
      tone,
      actions: actions.slice(0, 3),
    };
  });

  function openDrawer(nextTab?: DrawerTab) {
    if (nextTab) activeTab = nextTab;
    isOpen = true;

    if (!hasBootstrappedRecent) {
      hasBootstrappedRecent = true;
      void bootstrapRecentTasks();
    }

    requestAnimationFrame(() => {
      const panel = document.querySelector<HTMLDivElement>('[data-task-drawer-panel]');
      panel?.focus();
    });
  }

  function closeDrawer() {
    isOpen = false;
  }

  function handleDocumentClick(event: MouseEvent) {
    if (event.defaultPrevented || event.button !== 0) return;
    if (!(event.target instanceof Element)) return;

    const trigger = event.target.closest('[data-task-drawer-trigger]');
    if (!trigger) return;

    event.preventDefault();
    openDrawer(getTriggerTab(trigger));
  }

  function handleWindowKeydown(event: KeyboardEvent) {
    if (!isOpen) return;
    if (event.key === 'Escape') closeDrawer();
  }

  function isUnauthorizedError(error: unknown): boolean {
    return typeof error === 'object' && error !== null && 'status' in error && (error as { status?: number }).status === 401;
  }

  async function bootstrapRecentTasks() {
    await refreshRecentOverview();
    startTaskStream();
  }

  function startTaskStream() {
    if (streamConnection) return;

    streamState = 'connecting';
    streamError = '';

    streamConnection = streamTaskEvents({
      onOpen: () => {
        streamState = 'live';
        streamError = '';
      },
      onError: () => {
        streamState = 'reconnecting';
        streamError = getApiToken() ? '实时连接有点抖，系统会自动重连；如果一直是 401，请重新登录或更新旧 token。' : '401 未授权';
      },
      onMessage: (message) => {
        applyTaskMessage(message);
      },
    });
  }

  async function refreshRecentOverview() {
    if (tasksLoading || taskSummaryLoading) return;
    await Promise.all([refreshTasks(), refreshTaskSummary()]);
  }

  async function refreshTasks() {
    if (tasksLoading) return;

    tasksLoading = true;
    tasksError = '';

    try {
      const response = await listTasks(TASK_LIMIT, { includeArchived: true });
      applyTaskSnapshot(response.tasks ?? []);

      if (!selectedTaskId && response.tasks.length > 0) {
        selectedTaskId = response.tasks[0].task_id;
      }
    } catch (error) {
      tasksError = toErrorMessage(error, '最近任务加载失败，请稍后再试。');
      if (isUnauthorizedError(error)) {
        streamError = '401 未授权';
      }
    } finally {
      tasksLoading = false;
    }
  }

  async function refreshTaskSummary() {
    if (taskSummaryLoading) return;

    taskSummaryLoading = true;
    taskSummaryError = '';

    try {
      remoteTaskSummary = await getTaskSummary();
    } catch (error) {
      taskSummaryError = toErrorMessage(error, '任务健康摘要加载失败。');
      if (isUnauthorizedError(error)) {
        streamError = '401 未授权';
      }
    } finally {
      taskSummaryLoading = false;
    }
  }

  function applyTaskSnapshot(snapshot: TaskRecord[]) {
    const normalized = snapshot.map((task) => normalizeTask(task));
    const knownIds = normalized.map((task) => task.task_id);
    const merged = normalized.slice();

    for (const existing of tasks) {
      if (!knownIds.includes(existing.task_id)) {
        merged.push(existing);
      }
    }

    tasks = merged;
  }

  function applyTaskMessage(message: TaskSseMessage) {
    if ('tasks' in message) {
      applyTaskSnapshot(message.tasks ?? []);
      void refreshTaskSummary();

      if (!selectedTaskId && message.tasks.length > 0) {
        selectedTaskId = message.tasks[0].task_id;
      }

      return;
    }

    const current = tasks.find((task) => task.task_id === message.task_id);
    const previousBucket = current ? getTaskBucket(current) : '';
    const previousStatus = current?.status || '';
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
      can_retry_pipeline: message.can_retry_pipeline ?? current?.can_retry_pipeline,
      error_code: message.error_code ?? current?.error_code,
      failed_stage: message.failed_stage ?? current?.failed_stage,
      artifact_incomplete: message.artifact_incomplete ?? current?.artifact_incomplete,
      artifact_summary: message.artifact_summary ?? current?.artifact_summary,
      error_category: message.error_category ?? current?.error_category,
      error_title: message.error_title ?? current?.error_title,
      error_hint: message.error_hint ?? current?.error_hint,
      error_is_transient: message.error_is_transient ?? current?.error_is_transient,
      is_stale_failure: message.is_stale_failure ?? current?.is_stale_failure,
      archived_at: message.archived_at ?? current?.archived_at,
      archive_reason: message.archive_reason ?? current?.archive_reason,
      display_bucket: message.display_bucket ?? current?.display_bucket,
      updated_at: Number.isFinite(message.ts) ? new Date(message.ts).toISOString() : current?.updated_at,
    });

    upsertTask(merged);

    if (previousStatus !== merged.status || previousBucket !== getTaskBucket(merged)) {
      void refreshTaskSummary();
    }
  }

  function upsertTask(nextTask: TaskRecord) {
    const index = tasks.findIndex((task) => task.task_id === nextTask.task_id);

    if (index === -1) {
      tasks = [nextTask, ...tasks];
      return;
    }

    const nextTasks = tasks.slice();
    nextTasks[index] = nextTask;
    tasks = nextTasks;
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
      vid: typeof task.vid === 'string' && task.vid ? task.vid : '—',
      type: typeof task.type === 'string' && task.type ? task.type : 'unknown',
      title: typeof task.title === 'string' && task.title ? task.title : '未命名任务',
      status: typeof task.status === 'string' && task.status ? task.status : 'queued',
      progress: clampProgress(task.progress),
      stage: typeof task.stage === 'string' && task.stage ? task.stage : '等待开始',
      error: typeof task.error === 'string' ? task.error : '',
      error_code: typeof task.error_code === 'string' ? task.error_code : '',
      failed_stage: typeof task.failed_stage === 'string' ? task.failed_stage : '',
      line: typeof task.line === 'string' ? task.line : fallbackLine,
      last_line: fallbackLine,
      can_retry_sync: Boolean(task.can_retry_sync),
      can_retry_pipeline: Boolean(task.can_retry_pipeline),
      artifact_incomplete: Boolean(task.artifact_incomplete),
      artifact_summary: task.artifact_summary,
      error_category: typeof task.error_category === 'string' ? task.error_category : '',
      error_title: typeof task.error_title === 'string' ? task.error_title : '',
      error_hint: typeof task.error_hint === 'string' ? task.error_hint : '',
      error_is_transient: Boolean(task.error_is_transient),
      is_stale_failure: Boolean(task.is_stale_failure),
      archived_at: typeof task.archived_at === 'string' ? task.archived_at : '',
      archive_reason: typeof task.archive_reason === 'string' ? task.archive_reason : '',
      display_bucket: typeof task.display_bucket === 'string' ? task.display_bucket : inferTaskDisplayBucket(task as TaskRecord),
    } as TaskRecord;
  }

  async function handleVideoSubmit(event: SubmitEvent) {
    event.preventDefault();
    videoError = '';

    if (!trimmedVideoUrl) {
      videoError = '请先填写视频链接。';
      return;
    }

    if (videoUrlInvalid) {
      videoError = '视频链接格式不对，请带上 http 或 https。';
      return;
    }

    videoSubmitting = true;

    try {
      const response = await submitAnalyze({
        url: trimmedVideoUrl,
        title: trimmedVideoTitle || undefined,
      });

      const optimisticTask = normalizeTask({
        task_id: response.task_id,
        vid: response.vid,
        type: 'video',
        title: trimmedVideoTitle || '未命名视频任务',
        status: response.status,
        progress: response.progress,
        stage: response.stage,
        line: '任务已提交，等待队列处理。',
        last_line: '任务已提交，等待队列处理。',
        source_url: trimmedVideoUrl,
        updated_at: new Date().toISOString(),
      });

      upsertTask(optimisticTask);
      selectedTaskId = response.task_id;
      activeTab = 'recent';
      recentNoticeTone = 'success';
      recentNotice = getSubmitNotice('视频任务', response.reused);
      videoUrl = '';
      videoTitle = '';
    } catch (error) {
      videoError = toErrorMessage(error, '视频任务提交失败，请稍后再试。');
    } finally {
      videoSubmitting = false;
    }
  }

  function handleLocalVideoFileChange(event: Event) {
    const input = event.currentTarget as HTMLInputElement;
    localVideoFile = input.files?.[0] ?? null;
    localVideoError = '';
    if (!trimmedLocalVideoTitle && localVideoFile) {
      localVideoTitle = localVideoFile.name.replace(/\.[^.]+$/, '');
    }
  }

  async function handleLocalVideoSubmit(event: SubmitEvent) {
    event.preventDefault();
    localVideoError = '';

    if (!localVideoFile) {
      localVideoError = '请先选择一个本地视频文件。';
      return;
    }

    localVideoSubmitting = true;

    try {
      const response = await submitAnalyzeLocalVideo({
        file: localVideoFile,
        title: trimmedLocalVideoTitle || undefined,
      });

      const optimisticTask = normalizeTask({
        task_id: response.task_id,
        vid: response.vid,
        type: 'text',
        title: trimmedLocalVideoTitle || localVideoFile.name || '本地视频分析任务',
        status: response.status,
        progress: response.progress,
        stage: response.stage,
        line: '本地视频已上传并转写，等待审计流水线处理。',
        last_line: '本地视频已上传并转写，等待审计流水线处理。',
        updated_at: new Date().toISOString(),
      });

      upsertTask(optimisticTask);
      selectedTaskId = response.task_id;
      activeTab = 'recent';
      recentNoticeTone = 'success';
      recentNotice = getSubmitNotice('本地视频任务', response.reused);
      localVideoFile = null;
      localVideoTitle = '';
    } catch (error) {
      localVideoError = toErrorMessage(error, '本地视频提交失败，请稍后再试。');
    } finally {
      localVideoSubmitting = false;
    }
  }

  function handleDocumentFileChange(event: Event) {
    const input = event.currentTarget as HTMLInputElement;
    documentFile = input.files?.[0] ?? null;
    documentError = '';
    if (!trimmedDocumentTitle && documentFile) {
      documentTitle = documentFile.name.replace(/\.[^.]+$/, '');
    }
  }

  async function handleDocumentSubmit(event: SubmitEvent) {
    event.preventDefault();
    documentError = '';

    if (!documentFile) {
      documentError = '请先选择一个文档文件。';
      return;
    }

    documentSubmitting = true;

    try {
      const response = await submitAnalyzeDocument({
        file: documentFile,
        title: trimmedDocumentTitle || undefined,
      });

      const optimisticTask = normalizeTask({
        task_id: response.task_id,
        vid: response.vid,
        type: 'text',
        title: trimmedDocumentTitle || documentFile.name || '文档分析任务',
        status: response.status,
        progress: response.progress,
        stage: response.stage,
        line: response.source_deleted ? '文档已提取文本并删除原始文件，等待审计流水线处理。' : '文档已提取文本，等待审计流水线处理。',
        last_line: response.source_deleted ? '文档已提取文本并删除原始文件，等待审计流水线处理。' : '文档已提取文本，等待审计流水线处理。',
        updated_at: new Date().toISOString(),
      });

      upsertTask(optimisticTask);
      selectedTaskId = response.task_id;
      activeTab = 'recent';
      recentNoticeTone = 'success';
      recentNotice = response.reused
        ? '已复用已有文档分析任务，不会重复分析同一份内容。'
        : '文档任务已提交，原始文档已在提取后删除，可以在最近任务里看实时进度。';
      documentFile = null;
      documentTitle = '';
    } catch (error) {
      documentError = toErrorMessage(error, '文档提交失败，请稍后再试。');
    } finally {
      documentSubmitting = false;
    }
  }

  async function handleTextSubmit(event: SubmitEvent) {
    event.preventDefault();
    textError = '';

    if (!trimmedTextContent) {
      textError = '请先填写要审计的文本内容。';
      return;
    }

    if (textLength < MIN_TEXT_LENGTH) {
      textError = `文本至少需要 ${MIN_TEXT_LENGTH} 个字。`;
      return;
    }

    textSubmitting = true;

    try {
      const response = await submitAnalyzeText({
        text: trimmedTextContent,
        title: trimmedTextTitle || undefined,
      });

      const optimisticTask = normalizeTask({
        task_id: response.task_id,
        vid: response.vid,
        type: 'text',
        title: trimmedTextTitle || '未命名文本任务',
        status: response.status,
        progress: response.progress,
        stage: response.stage,
        line: '文本任务已提交，等待队列处理。',
        last_line: '文本任务已提交，等待队列处理。',
        updated_at: new Date().toISOString(),
      });

      upsertTask(optimisticTask);
      selectedTaskId = response.task_id;
      activeTab = 'recent';
      recentNoticeTone = 'success';
      recentNotice = getSubmitNotice('文本任务', response.reused);
      textContent = '';
      textTitle = '';
    } catch (error) {
      textError = toErrorMessage(error, '文本任务提交失败，请稍后再试。');
    } finally {
      textSubmitting = false;
    }
  }

  async function handleTaskSelect(task: TaskRecord) {
    selectedTaskId = task.task_id;
    hasSelectedLogs = true;
    await loadTaskLogs(task.task_id);
  }

  async function loadTaskLogs(taskId: string) {
    hasSelectedLogs = true;
    logsLoading = true;
    logsError = '';
    taskLogs = [];
    logsTruncated = false;

    try {
      const response = await getTaskLogs(taskId, LOG_LIMIT);
      taskLogs = response.logs ?? [];
      logsTruncated = Boolean(response.truncated);
    } catch (error) {
      logsError = toErrorMessage(error, '任务日志加载失败，请稍后再试。');
    } finally {
      logsLoading = false;
    }
  }

  async function handleRetrySync(event: MouseEvent, task: TaskRecord) {
    event.stopPropagation();
    event.preventDefault();

    if (retryingTaskIds.includes(task.task_id)) return;

    setRetryingState(task.task_id, true);

    try {
      const response = await retryTaskSync(task.task_id);
      upsertTask(normalizeTask(response.task));
      recentNoticeTone = 'success';
      recentNotice = `已重新发起同步：${task.title || task.vid}`;
    } catch (error) {
      recentNoticeTone = 'danger';
      recentNotice = toErrorMessage(error, '重试同步失败，请稍后再试。');
    } finally {
      setRetryingState(task.task_id, false);
    }
  }

  async function handleRetryPipeline(event: MouseEvent, task: TaskRecord) {
    event.stopPropagation();
    event.preventDefault();

    if (retryingPipelineTaskIds.includes(task.task_id)) return;

    setRetryingPipelineState(task.task_id, true);

    try {
      const response = await retryTaskPipeline(task.task_id);
      upsertTask(normalizeTask(response.task));
      recentNoticeTone = 'success';
      recentNotice = `已重新排队完整分析：${task.title || task.vid}`;
    } catch (error) {
      recentNoticeTone = 'danger';
      recentNotice = toErrorMessage(error, '重新分析排队失败，请稍后再试。');
    } finally {
      setRetryingPipelineState(task.task_id, false);
    }
  }

  async function handleCancelTask(event: MouseEvent, task: TaskRecord) {
    event.stopPropagation();
    event.preventDefault();

    if (!canCancelTask(task) || cancellingTaskIds.includes(task.task_id)) return;

    setTaskBusyState('cancel', task.task_id, true);
    try {
      const response = await cancelTask(task.task_id);
      upsertTask(normalizeTask(response.task));
      recentNoticeTone = 'success';
      recentNotice = `已停止任务：${task.title || task.vid}`;
    } catch (error) {
      recentNoticeTone = 'danger';
      recentNotice = toErrorMessage(error, '停止任务失败，请稍后再试。');
    } finally {
      setTaskBusyState('cancel', task.task_id, false);
    }
  }

  async function handleDeleteTask(event: MouseEvent, task: TaskRecord) {
    event.stopPropagation();
    event.preventDefault();

    if (!canDeleteTask(task) || deletingTaskIds.includes(task.task_id)) return;

    const deletingSelected = selectedTaskId === task.task_id;
    setTaskBusyState('delete', task.task_id, true);
    try {
      await deleteTask(task.task_id);
      tasks = tasks.filter((item) => item.task_id !== task.task_id);
      if (deletingSelected) {
        selectedTaskId = tasks[0]?.task_id ?? '';
        taskLogs = [];
        hasSelectedLogs = false;
      }
      recentNoticeTone = 'success';
      recentNotice = `已删除任务记录：${task.title || task.vid}`;
    } catch (error) {
      recentNoticeTone = 'danger';
      recentNotice = toErrorMessage(error, '删除任务失败，请稍后再试。');
    } finally {
      setTaskBusyState('delete', task.task_id, false);
    }
  }

  async function handleArchiveTask(event: MouseEvent, task: TaskRecord) {
    event.stopPropagation();
    event.preventDefault();

    if (!canArchiveTask(task) || archivingTaskIds.includes(task.task_id)) return;

    setTaskBusyState('archive', task.task_id, true);
    try {
      const response = await archiveTasks({ task_ids: [task.task_id], reason: 'manual_single' });
      for (const item of response.tasks ?? []) {
        upsertTask(normalizeTask(item));
      }
      if (response.summary) remoteTaskSummary = response.summary;
      recentNoticeTone = 'success';
      recentNotice = `已归档任务：${task.title || task.vid}`;
    } catch (error) {
      recentNoticeTone = 'danger';
      recentNotice = toErrorMessage(error, '归档任务失败，请稍后再试。');
    } finally {
      setTaskBusyState('archive', task.task_id, false);
    }
  }

  async function handleArchiveHistoryTasks() {
    if (archiveHistorySubmitting || taskSummary.history <= 0) return;

    archiveHistorySubmitting = true;
    try {
      const response = await archiveTasks({ bucket: 'history', reason: 'manual_history_cleanup' });
      for (const item of response.tasks ?? []) {
        upsertTask(normalizeTask(item));
      }
      if (response.summary) remoteTaskSummary = response.summary;
      if (taskBucketFilter === 'history') taskBucketFilter = 'workbench';
      recentNoticeTone = 'success';
      recentNotice = response.archived > 0
        ? `已归档 ${response.archived} 个历史失败，日常视图会更干净。`
        : '当前没有可归档的历史失败。';
    } catch (error) {
      recentNoticeTone = 'danger';
      recentNotice = toErrorMessage(error, '一键归档失败，请稍后再试。');
    } finally {
      archiveHistorySubmitting = false;
    }
  }

  async function handleSubmitGuidanceAction(action: SubmitGuidanceAction, event?: MouseEvent) {
    const task = submitGuidance?.task;
    if (!task) return;

    if (action.kind === 'link') return;

    event?.preventDefault();
    event?.stopPropagation();

    if (action.key === 'refresh-logs' && selectedTaskId) {
      hasSelectedLogs = true;
      await loadTaskLogs(selectedTaskId);
      return;
    }

    if (action.key === 'retry-sync') {
      await handleRetrySync(event ?? new MouseEvent('click'), task);
      return;
    }

    if (action.key === 'retry-pipeline') {
      await handleRetryPipeline(event ?? new MouseEvent('click'), task);
      return;
    }

    if (action.key === 'focus-task') {
      selectedTaskId = task.task_id;
      return;
    }
  }

  function setRetryingState(taskId: string, nextState: boolean) {
    if (nextState) {
      retryingTaskIds = [...new Set([...retryingTaskIds, taskId])];
      return;
    }

    retryingTaskIds = retryingTaskIds.filter((id) => id !== taskId);
  }

  function setRetryingPipelineState(taskId: string, nextState: boolean) {
    if (nextState) {
      retryingPipelineTaskIds = [...new Set([...retryingPipelineTaskIds, taskId])];
      return;
    }

    retryingPipelineTaskIds = retryingPipelineTaskIds.filter((id) => id !== taskId);
  }

  function setTaskBusyState(kind: 'cancel' | 'delete' | 'archive', taskId: string, nextState: boolean) {
    const current = kind === 'cancel' ? cancellingTaskIds : kind === 'delete' ? deletingTaskIds : archivingTaskIds;
    const next = nextState ? [...new Set([...current, taskId])] : current.filter((id) => id !== taskId);
    if (kind === 'cancel') cancellingTaskIds = next;
    else if (kind === 'delete') deletingTaskIds = next;
    else archivingTaskIds = next;
  }

  function getTriggerTab(element: Element): DrawerTab | undefined {
    const raw = element.getAttribute('data-task-drawer-tab') || element.getAttribute('data-task-drawer-trigger') || '';
    return raw === 'video' || raw === 'local-video' || raw === 'text' || raw === 'recent' ? raw : undefined;
  }

  function isValidHttpUrl(value: string) {
    try {
      const parsed = new URL(value);
      return parsed.protocol === 'http:' || parsed.protocol === 'https:';
    } catch {
      return false;
    }
  }

  function toErrorMessage(error: unknown, fallback: string) {
    if (error instanceof Error && error.message) return error.message;
    if (typeof error === 'string' && error.trim()) return error;
    return fallback;
  }

  function clampProgress(value: number | null | undefined) {
    const safe = typeof value === 'number' && Number.isFinite(value) ? value : 0;
    return Math.max(0, Math.min(100, Math.round(safe)));
  }

  function compareTasks(a: TaskRecord, b: TaskRecord) {
    const bucketDelta = getTaskBucketRank(a) - getTaskBucketRank(b);
    if (bucketDelta !== 0) return bucketDelta;
    return getTaskSortTime(b) - getTaskSortTime(a);
  }

  function getTaskSortTime(task: TaskRecord) {
    const source = task.updated_at || task.finished_at || task.started_at || task.created_at || '';
    const time = Date.parse(source);
    return Number.isFinite(time) ? time : 0;
  }

  function inferTaskDisplayBucket(task: TaskRecord | Partial<TaskRecord>) {
    const status = typeof task.status === 'string' ? task.status : '';
    if (typeof task.archived_at === 'string' && task.archived_at.trim()) return 'archived';
    if (status === 'queued' || status === 'running' || status === 'retry_scheduled') return 'active';
    if (status === 'failed') return task.is_stale_failure ? 'history' : 'needs_attention';
    if (status === 'completed' && task.error_code === 'model_gateway_degraded') return isTaskOlderThan(task, 72) ? 'history' : 'needs_attention';
    return 'done';
  }

  function isTaskOlderThan(task: TaskRecord | Partial<TaskRecord>, hours: number) {
    const source = task.updated_at || task.finished_at || task.started_at || task.created_at || '';
    const timestamp = typeof source === 'string' ? Date.parse(source) : Number.NaN;
    if (!Number.isFinite(timestamp)) return false;
    return Date.now() - timestamp >= hours * 60 * 60 * 1000;
  }

  function getTaskBucket(task: TaskRecord) {
    return typeof task.display_bucket === 'string' && task.display_bucket ? task.display_bucket : inferTaskDisplayBucket(task);
  }

  function getTaskBucketRank(task: TaskRecord) {
    switch (getTaskBucket(task)) {
      case 'active':
        return 0;
      case 'needs_attention':
        return 1;
      case 'done':
        return 2;
      case 'history':
        return 3;
      case 'archived':
        return 4;
      default:
        return 5;
    }
  }

  function summarizeTasks(items: TaskRecord[]) {
    return items.reduce(
      (summary, task) => {
        const bucket = getTaskBucket(task);
        if (bucket === 'active') summary.active += 1;
        else if (bucket === 'needs_attention') summary.needsAttention += 1;
        else if (bucket === 'history') summary.history += 1;
        else if (bucket === 'archived') summary.archived += 1;
        else summary.done += 1;
        return summary;
      },
      { active: 0, needsAttention: 0, history: 0, done: 0, archived: 0 },
    );
  }

  function getTaskBucketLabel(task: TaskRecord) {
    switch (getTaskBucket(task)) {
      case 'active':
        return '当前任务';
      case 'needs_attention':
        return '需要处理';
      case 'history':
        return '历史失败';
      case 'archived':
        return '已归档';
      case 'done':
        return '已收口';
      default:
        return '其他';
    }
  }

  function getTaskBucketTone(task: TaskRecord) {
    switch (getTaskBucket(task)) {
      case 'active':
        return 'accent';
      case 'needs_attention':
        return 'danger';
      case 'history':
      case 'archived':
        return 'neutral';
      case 'done':
        return 'success';
      default:
        return 'neutral';
    }
  }

  function buildTaskFilterOptions(summary: ReturnType<typeof summarizeTasks>, total: number): TaskFilterOption[] {
    const workbenchCount = summary.active + summary.needsAttention + summary.done;
    return [
      {
        key: 'workbench',
        label: '日常视图',
        count: workbenchCount,
        tone: summary.needsAttention > 0 ? 'danger' : summary.active > 0 ? 'accent' : 'success',
        hint: summary.history > 0 ? `默认隐藏 ${summary.history} 个历史失败` : '隐藏历史噪音，只看当前可操作任务',
      },
      { key: 'active', label: '进行中', count: summary.active, tone: 'accent', hint: '排队、运行或等待自动重试' },
      { key: 'needs_attention', label: '需处理', count: summary.needsAttention, tone: 'danger', hint: '近期失败或近期降级结果' },
      { key: 'done', label: '已收口', count: summary.done, tone: 'success', hint: '正常完成或已经处理完' },
      { key: 'history', label: '历史', count: summary.history, tone: 'neutral', hint: '旧失败和历史降级，默认不干扰日常视图' },
      { key: 'archived', label: '已归档', count: summary.archived, tone: 'neutral', hint: '已手动收起的旧失败记录，可查但不干扰健康判断' },
      { key: 'all', label: '全部', count: total, tone: 'neutral', hint: '包含历史和已归档在内的完整列表' },
    ];
  }

  function filterTasksByBucket(items: TaskRecord[], filter: TaskBucketFilter) {
    if (filter === 'all') return items;
    if (filter === 'workbench') return items.filter((task) => !['history', 'archived'].includes(getTaskBucket(task)));
    return items.filter((task) => getTaskBucket(task) === filter);
  }

  function getVisibleTaskSummaryText(filter: TaskBucketFilter, visibleCount: number, hiddenHistory: number, archivedCount = 0) {
    if (filter === 'workbench') {
      const hiddenParts = [];
      if (hiddenHistory > 0) hiddenParts.push(`${hiddenHistory} 个历史失败`);
      if (archivedCount > 0) hiddenParts.push(`${archivedCount} 个已归档`);
      return hiddenParts.length > 0
        ? `显示 ${visibleCount} 个日常任务，已收起 ${hiddenParts.join('、')}。`
        : `显示 ${visibleCount} 个日常任务。`;
    }
    if (filter === 'history') return `显示 ${visibleCount} 个历史失败/历史降级。`;
    if (filter === 'archived') return `显示 ${visibleCount} 个已归档任务。`;
    if (filter === 'all') return `显示全部 ${visibleCount} 个任务。`;
    if (filter === 'active') return `显示 ${visibleCount} 个进行中任务。`;
    if (filter === 'needs_attention') return `显示 ${visibleCount} 个需要处理的任务。`;
    return `显示 ${visibleCount} 个已收口任务。`;
  }

  function buildTaskHealthView(summary: TaskSummaryPayload | null, localSummary: ReturnType<typeof summarizeTasks>, localTotal: number) {
    const active = Number(summary?.buckets?.active ?? localSummary.active ?? 0);
    const needsAttention = Number(summary?.buckets?.needs_attention ?? localSummary.needsAttention ?? 0);
    const history = Number(summary?.buckets?.history ?? localSummary.history ?? 0);
    const done = Number(summary?.buckets?.done ?? localSummary.done ?? 0);
    const archived = Number(summary?.buckets?.archived ?? localSummary.archived ?? 0);
    const total = Number(summary?.total ?? localTotal ?? active + needsAttention + history + done + archived);
    const health = String(summary?.health || inferTaskHealth(active, needsAttention));
    const generatedAt = typeof summary?.generated_at === 'string' ? summary.generated_at : '';

    return {
      active,
      needsAttention,
      history,
      done,
      archived,
      total,
      health,
      generatedAt,
      tone: getTaskHealthTone(health),
      title: getTaskHealthTitle(health),
      message: summary?.message || getTaskHealthMessage(active, needsAttention),
      generatedLabel: generatedAt ? formatTime(generatedAt) : '',
      recentFailures: summary?.recent_failures ?? [],
      activeTasks: summary?.active_tasks ?? [],
    };
  }

  function inferTaskHealth(active: number, needsAttention: number) {
    if (active > 0) return 'busy';
    if (needsAttention > 0) return 'attention';
    return 'ok';
  }

  function getTaskHealthTone(health: string) {
    switch (health) {
      case 'ok':
        return 'success';
      case 'busy':
        return 'accent';
      case 'attention':
        return 'danger';
      default:
        return 'neutral';
    }
  }

  function getTaskHealthTitle(health: string) {
    switch (health) {
      case 'ok':
        return '当前稳定';
      case 'busy':
        return '正在处理任务';
      case 'attention':
        return '有近期问题需要处理';
      default:
        return '任务健康状态';
    }
  }

  function getTaskHealthMessage(active: number, needsAttention: number) {
    if (active > 0) return `有 ${active} 个任务正在处理，先观察实时进度即可。`;
    if (needsAttention > 0) return `有 ${needsAttention} 个近期任务需要处理，历史失败已单独后置。`;
    return '当前没有运行中任务，也没有新的失败需要处理。';
  }

  function formatTime(value: string) {
    const timestamp = Date.parse(value);
    if (!Number.isFinite(timestamp)) return value;
    return new Intl.DateTimeFormat('zh-CN', {
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    }).format(new Date(timestamp));
  }

  function getTaskStatusLabel(status: string) {
    switch (status) {
      case 'queued':
        return '排队中';
      case 'running':
        return '进行中';
      case 'retry_scheduled':
        return '等待重试';
      case 'completed':
        return '已完成';
      case 'failed':
        return '失败';
      case 'cancelled':
        return '已停止';
      default:
        return status || '未知';
    }
  }

  function getTaskStatusTone(status: string) {
    switch (status) {
      case 'completed':
        return 'success';
      case 'failed':
        return 'danger';
      case 'cancelled':
        return 'neutral';
      case 'running':
        return 'accent';
      case 'retry_scheduled':
        return 'attention';
      default:
        return 'neutral';
    }
  }

  function getTaskLatestText(task: TaskRecord) {
    if (getTaskBucket(task) === 'archived') {
      return task.archived_at ? `已归档：${formatTime(task.archived_at)}` : '已归档，不再干扰日常任务健康。';
    }
    if (task.status === 'retry_scheduled') {
      const nextAt = typeof task.gateway_retry_next_at === 'string' ? task.gateway_retry_next_at : '';
      const attempt = Number(task.gateway_retry_attempts ?? 0);
      const max = Number(task.gateway_retry_max ?? 0);
      const retryText = max > 0 ? `自动重试 ${attempt}/${max}` : '自动重试已安排';
      return nextAt ? `${retryText}，下次时间：${formatTime(nextAt)}` : retryText;
    }
    if (task.error_title && task.error_hint) return `${task.error_title}：${task.error_hint}`;
    if (task.error_title) return task.error_title;
    if (task.error_hint) return task.error_hint;
    if (task.error) return friendlyTaskError(task.error);
    if (task.last_line) return task.last_line;
    if (task.line) return task.line;
    return '还没有新的进度输出。';
  }

  function friendlyTaskError(message: string) {
    const text = String(message || '').trim();
    const lower = text.toLowerCase();
    if (!text) return '';
    if (lower.includes('http error 524') || lower.includes('remote end closed') || lower.includes('unexpected_eof')) {
      return '模型接口临时不稳定，建议稍后重新分析；这通常不是视频本身的问题。';
    }
    if (lower.includes('yt-dlp') || text.includes('元数据超时') || lower.includes('video unavailable')) {
      return '视频信息获取失败，可能是网络、平台风控或视频不可用；建议换时间重试或确认链接。';
    }
    if (text.includes('缺少字幕') || lower.includes('no_subs') || lower.includes('stt')) {
      return '没有拿到可用字幕或转写；建议补字幕、稍后重试，或确认 ASR 服务可用。';
    }
    return text;
  }

  function hasValidTaskVid(value: string | null | undefined) {
    return typeof value === 'string' && value.trim().length > 0 && value.trim() !== '—';
  }

  function canCancelTask(task: TaskRecord) {
    return ['queued', 'running', 'retry_scheduled'].includes(task.status);
  }

  function canDeleteTask(task: TaskRecord) {
    return Boolean(task.task_id);
  }

  function canArchiveTask(task: TaskRecord) {
    const bucket = getTaskBucket(task);
    return Boolean(task.task_id) && bucket !== 'archived' && (bucket === 'history' || task.status === 'failed' || task.status === 'cancelled');
  }

  function canOpenTaskReport(task: TaskRecord) {
    return task.status === 'completed' && hasValidTaskVid(task.vid) && !shouldTreatTaskAsWarning(task);
  }

  function getTaskReportHref(task: TaskRecord) {
    return `/r/${encodeURIComponent(task.vid)}`;
  }

  function getSubmitNotice(label: string, reused?: boolean) {
    return reused ? `已复用已有任务：${label}。不用重复提交，继续看这条进度。` : `${label}已提交，可以在最近任务里看实时进度。`;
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

  onDestroy(() => {
    if (streamConnection) {
      streamConnection.close();
      streamConnection = null;
    }

    streamState = 'idle';
  });

  $effect(() => {
    if (!isOpen) return;

    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';

    return () => {
      document.body.style.overflow = previousOverflow;
    };
  });
</script>

<svelte:document onclick={handleDocumentClick} />
<svelte:window onkeydown={handleWindowKeydown} />

{#if isOpen}
  <div class="drawer-layer">
    <button class="drawer-mask" type="button" aria-label="关闭任务抽屉" onclick={closeDrawer}></button>

    <div
      class="drawer-panel"
      data-task-drawer-panel
      role="dialog"
      aria-modal="true"
      aria-labelledby="task-drawer-title"
      tabindex="-1"
    >
      <header class="drawer-header">
        <div class="header-copy">
          <div class="eyebrow">全局任务抽屉</div>
          <h2 id="task-drawer-title">任务中心</h2>
          <p>提交任务后，这里会持续显示最新进度和日志。</p>
        </div>

        <button class="icon-button" type="button" aria-label="关闭任务抽屉" onclick={closeDrawer}>关闭</button>
      </header>

      <div class="drawer-tabs" role="tablist" aria-label="切换任务抽屉标签">
        <button
          type="button"
          role="tab"
          class="tab-button"
          aria-selected={activeTab === 'video'}
          data-active={activeTab === 'video' ? 'true' : undefined}
          onclick={() => (activeTab = 'video')}
        >
          视频链接
        </button>
        <button
          type="button"
          role="tab"
          class="tab-button"
          aria-selected={activeTab === 'local-video'}
          data-active={activeTab === 'local-video' ? 'true' : undefined}
          onclick={() => (activeTab = 'local-video')}
        >
          本地视频
        </button>
        <button
          type="button"
          role="tab"
          class="tab-button"
          aria-selected={activeTab === 'document'}
          data-active={activeTab === 'document' ? 'true' : undefined}
          onclick={() => (activeTab = 'document')}
        >
          文档分析
        </button>
        <button
          type="button"
          role="tab"
          class="tab-button"
          aria-selected={activeTab === 'text'}
          data-active={activeTab === 'text' ? 'true' : undefined}
          onclick={() => (activeTab = 'text')}
        >
          文本内容
        </button>
        <button
          type="button"
          role="tab"
          class="tab-button"
          aria-selected={activeTab === 'recent'}
          data-active={activeTab === 'recent' ? 'true' : undefined}
          onclick={() => (activeTab = 'recent')}
        >
          最近任务
        </button>
      </div>

      <div class="drawer-body">
        {#if activeTab === 'video'}
          <section class="panel-block">
            <div class="section-head">
              <div>
                <h3>提交视频链接</h3>
                <p>适合贴入视频地址，后端会直接排队审计。</p>
              </div>
              <span class="section-badge">即时提交</span>
            </div>

            <form class="form-stack task-entry-form" onsubmit={handleVideoSubmit}>
              <label class="field">
                <span class="field-label">视频链接</span>
                <input
                  class="field-input"
                  type="url"
                  bind:value={videoUrl}
                  placeholder="https://example.com/video"
                  autocomplete="off"
                  autocapitalize="off"
                  spellcheck="false"
                />
                <span class:field-error={videoUrlInvalid}>{videoHelperText}</span>
              </label>

              <label class="field">
                <span class="field-label">标题（可选）</span>
                <input
                  class="field-input"
                  type="text"
                  bind:value={videoTitle}
                  placeholder="给任务起个名字，方便后面找"
                  maxlength="120"
                />
                <span class="field-help">不填也能提交，系统会用默认标题占位。</span>
              </label>

              {#if videoError}
                <div class="notice" data-tone="danger">{videoError}</div>
              {/if}

              <div class="submit-row">
                <button class="primary-button" type="submit" disabled={!canSubmitVideo}>
                  {videoSubmitting ? '提交中…' : '提交视频任务'}
                </button>
                <p class="submit-hint">提交成功后会自动切到最近任务页，方便你盯进度。</p>
              </div>
            </form>
          </section>
        {:else if activeTab === 'local-video'}
          <section class="panel-block">
            <div class="section-head">
              <div>
                <h3>上传本地视频</h3>
                <p>适合还没发布的视频文件，系统会先提取音频转文字，再进入审计报告流程。</p>
              </div>
              <span class="section-badge">本地上传</span>
            </div>

            <form class="form-stack task-entry-form" onsubmit={handleLocalVideoSubmit}>
              <label class="field">
                <span class="field-label">视频文件</span>
                <input
                  class="field-input"
                  type="file"
                  accept="video/mp4,video/quicktime,video/webm,video/x-matroska,video/*"
                  onchange={handleLocalVideoFileChange}
                />
                <span class="field-help">{localVideoHelperText}</span>
              </label>

              <label class="field">
                <span class="field-label">标题（可选）</span>
                <input
                  class="field-input"
                  type="text"
                  bind:value={localVideoTitle}
                  placeholder="例如：未发布短视频初版"
                  maxlength="120"
                />
                <span class="field-help">建议填一个标题，后续可以在报告列表里搜索。</span>
              </label>

              {#if localVideoError}
                <div class="notice" data-tone="danger">{localVideoError}</div>
              {/if}

              <div class="submit-row">
                <button class="primary-button" type="submit" disabled={!canSubmitLocalVideo}>
                  {localVideoSubmitting ? '上传并转写中…' : '上传并分析本地视频'}
                </button>
                <p class="submit-hint">大文件会多等一会儿；当前页面不要关闭，提交成功后会自动进入最近任务。</p>
              </div>
            </form>
          </section>
        {:else if activeTab === 'document'}
          <section class="panel-block">
            <div class="section-head">
              <div>
                <h3>上传文档分析</h3>
                <p>适合脚本、方案、字幕、表格导出的文本文件。系统提取文本入队后会删除原始文档。</p>
              </div>
              <span class="section-badge">分析后删除</span>
            </div>

            <form class="form-stack task-entry-form" onsubmit={handleDocumentSubmit}>
              <label class="field">
                <span class="field-label">文档文件</span>
                <input
                  class="field-input"
                  type="file"
                  accept=".txt,.md,.csv,.json,.srt,.vtt,.docx,.pdf,text/*,application/vnd.openxmlformats-officedocument.wordprocessingml.document,application/pdf"
                  onchange={handleDocumentFileChange}
                />
                <span class="field-help">{documentHelperText}</span>
              </label>

              <label class="field">
                <span class="field-label">标题（可选）</span>
                <input
                  class="field-input"
                  type="text"
                  bind:value={documentTitle}
                  placeholder="例如：直播脚本审计版"
                  maxlength="120"
                />
                <span class="field-help">不填会自动使用文件名，后续可在报告列表里搜索。</span>
              </label>

              {#if documentError}
                <div class="notice" data-tone="danger">{documentError}</div>
              {/if}

              <div class="submit-row">
                <button class="primary-button" type="submit" disabled={!canSubmitDocument}>
                  {documentSubmitting ? '提取并提交中…' : '上传并分析文档'}
                </button>
                <p class="submit-hint">提交成功后只保留提取文本和报告产物，原始上传文档会被删除。</p>
              </div>
            </form>
          </section>
        {:else if activeTab === 'text'}
          <section class="panel-block">
            <div class="section-head">
              <div>
                <h3>提交文本内容</h3>
                <p>适合脚本、文案、字幕或任意长文本，先做最基础的长度校验。</p>
              </div>
              <span class="section-badge">最少 {MIN_TEXT_LENGTH} 字</span>
            </div>

            <form class="form-stack task-entry-form" onsubmit={handleTextSubmit}>
              <label class="field">
                <span class="field-label">文本内容</span>
                <textarea
                  class="field-input field-textarea"
                  bind:value={textContent}
                  placeholder="把要审计的内容直接粘贴到这里"
                  rows="10"
                ></textarea>
                <div class="field-foot">
                  <span class:field-error={textTooShort}>{textHelperText}</span>
                  <span class="counter">{textLength} 字</span>
                </div>
              </label>

              <label class="field">
                <span class="field-label">标题（可选）</span>
                <input
                  class="field-input"
                  type="text"
                  bind:value={textTitle}
                  placeholder="例如：短视频口播脚本初稿"
                  maxlength="120"
                />
                <span class="field-help">建议填一个方便识别的标题，后续看任务列表更清楚。</span>
              </label>

              {#if textError}
                <div class="notice" data-tone="danger">{textError}</div>
              {/if}

              <div class="submit-row">
                <button class="primary-button" type="submit" disabled={!canSubmitText}>
                  {textSubmitting ? '提交中…' : '提交文本任务'}
                </button>
                <p class="submit-hint">适合先审文案，再决定要不要继续走视频链路。</p>
              </div>
            </form>
          </section>
        {:else}
          <section class="panel-block panel-block-tight">
            <div class="section-head">
              <div>
                <h3>最近任务</h3>
                <p>
                  {#if hasTasks}
                    当前 {taskHealth.active} 个进行中，{taskHealth.needsAttention} 个需要处理，{taskHealth.history} 个历史失败已后置。
                  {:else}
                    首开自动加载，后面靠实时订阅持续更新。
                  {/if}
                </p>
              </div>

              <div class="section-actions">
                <span class="live-badge" data-state={streamState}>{streamBadgeText}</span>
                <button class="secondary-button" type="button" onclick={refreshRecentOverview} disabled={tasksLoading || taskSummaryLoading}>
                  {tasksLoading || taskSummaryLoading ? '加载中…' : '刷新'}
                </button>
              </div>
            </div>

            {#if recentNotice}
              <div class="notice" data-tone={recentNoticeTone}>{recentNotice}</div>
            {/if}

            {#if taskSummaryError && !authHelperText}
              <div class="notice" data-tone="neutral">{taskSummaryError} 当前先使用本地任务列表估算。</div>
            {/if}

            <section class="task-health-card" data-tone={taskHealth.tone} aria-label="任务健康摘要">
              <div class="task-health-main">
                <div class="task-health-kicker">任务健康</div>
                <h4>{taskSummaryLoading ? '正在刷新状态…' : taskHealth.title}</h4>
                <p>{taskHealth.message}</p>
                {#if taskHealth.generatedLabel}
                  <span class="task-health-time">更新时间：{taskHealth.generatedLabel}</span>
                {/if}
              </div>

              <div class="task-health-stats" aria-label="任务分类统计">
                <div class="task-health-stat" data-tone="accent">
                  <strong>{taskHealth.active}</strong>
                  <span>进行中</span>
                </div>
                <div class="task-health-stat" data-tone="danger">
                  <strong>{taskHealth.needsAttention}</strong>
                  <span>需处理</span>
                </div>
                <div class="task-health-stat" data-tone="neutral">
                  <strong>{taskHealth.history}</strong>
                  <span>历史</span>
                </div>
                <div class="task-health-stat" data-tone="success">
                  <strong>{taskHealth.done}</strong>
                  <span>已收口</span>
                </div>
              </div>
            </section>

            {#if taskHealth.needsAttention > 0 && taskHealth.recentFailures.length > 0}
              <div class="health-focus-list" aria-label="近期需要处理的任务">
                <div class="health-focus-title">优先处理</div>
                {#each taskHealth.recentFailures.slice(0, 2) as item (item.task_id)}
                  <button class="health-focus-item" type="button" onclick={() => (selectedTaskId = item.task_id)}>
                    <span>{item.title || item.vid || item.task_id}</span>
                    <small>{item.error_title || item.stage || '查看任务详情'}</small>
                  </button>
                {/each}
              </div>
            {/if}

            {#if hasTasks}
              <div class="task-filter-panel" aria-label="任务筛选">
                <div class="task-filter-head">
                  <span>{visibleTaskSummaryText}</span>
                  <div class="task-filter-inline-actions">
                    {#if hiddenHistoryCount > 0}
                      <button class="filter-inline-button" type="button" onclick={() => (taskBucketFilter = 'history')}>
                        查看历史
                      </button>
                      <button class="filter-inline-button" type="button" onclick={handleArchiveHistoryTasks} disabled={archiveHistorySubmitting}>
                        {archiveHistorySubmitting ? '归档中…' : '归档历史'}
                      </button>
                    {/if}
                    {#if archivedTaskCount > 0 && taskBucketFilter !== 'archived'}
                      <button class="filter-inline-button" type="button" onclick={() => (taskBucketFilter = 'archived')}>
                        已归档
                      </button>
                    {/if}
                  </div>
                </div>
                <div class="task-filter-tabs" role="tablist" aria-label="按任务分类筛选">
                  {#each taskFilterOptions as option (option.key)}
                    <button
                      class="task-filter-tab"
                      data-active={taskBucketFilter === option.key ? 'true' : undefined}
                      data-tone={option.tone}
                      type="button"
                      role="tab"
                      aria-selected={taskBucketFilter === option.key}
                      title={option.hint}
                      onclick={() => (taskBucketFilter = option.key)}
                    >
                      <span>{option.label}</span>
                      <strong>{option.count}</strong>
                    </button>
                  {/each}
                </div>
              </div>
            {/if}

            {#if showSubmitGuidance && submitGuidance}
              <section class="submit-guidance" data-tone={submitGuidance.tone} aria-label="提交成功后的下一步引导">
                <div class="submit-guidance-copy">
                  <div class="submit-guidance-kicker">下一步怎么做</div>
                  <h4>{submitGuidance.title}</h4>
                  <p>{submitGuidance.description}</p>
                  <div class="submit-guidance-meta">
                    <span>{submitGuidance.task.title || '未命名任务'}</span>
                    <span>阶段：{submitGuidance.task.stage || '等待开始'}</span>
                    <span>状态：{getTaskStatusLabel(submitGuidance.task.status)}</span>
                  </div>
                </div>

                <div class="submit-guidance-actions">
                  {#each submitGuidance.actions as action, actionIndex (`${action.kind}-${'key' in action ? action.key : 'link'}-${actionIndex}`)}
                    {#if action.kind === 'link'}
                      <a
                        class={[
                          action.variant === 'primary' ? 'primary-button' : 'secondary-button',
                          'submit-guidance-button',
                        ]}
                        href={action.href}
                      >
                        {action.label}
                      </a>
                    {:else}
                      <button
                        class={[
                          action.variant === 'primary' ? 'primary-button' : 'secondary-button',
                          'submit-guidance-button',
                        ]}
                        type="button"
                        onclick={(event) => handleSubmitGuidanceAction(action, event)}
                        disabled={
                          action.key === 'refresh-logs'
                            ? logsLoading
                            : action.key === 'retry-sync'
                              ? retryingTaskIds.includes(submitGuidance.task.task_id)
                              : action.key === 'retry-pipeline'
                                ? retryingPipelineTaskIds.includes(submitGuidance.task.task_id)
                                : false
                        }
                      >
                        {#if action.key === 'refresh-logs' && logsLoading}
                          刷新中…
                        {:else if action.key === 'retry-sync' && retryingTaskIds.includes(submitGuidance.task.task_id)}
                          重试中…
                        {:else if action.key === 'retry-pipeline' && retryingPipelineTaskIds.includes(submitGuidance.task.task_id)}
                          排队中…
                        {:else}
                          {action.label}
                        {/if}
                      </button>
                    {/if}
                  {/each}
                </div>

                <p class="submit-guidance-footnote">{submitGuidance.footnote}</p>
              </section>
            {/if}

            {#if streamError && !authHelperText && !tasksError}
              <div class="notice" data-tone="neutral">{streamError}</div>
            {/if}

            {#if authHelperText}
              <div class="state-panel" data-tone="neutral">
                <div class="state-title">需要先登录</div>
                <p>{authHelperText}</p>
                <div class="state-actions">
                  <button class="secondary-button" type="button" onclick={() => (window.location.href = `/login?next=${encodeURIComponent(window.location.pathname)}`)}>前往登录页</button>
                  <button class="secondary-button" type="button" onclick={() => (window.location.href = '/settings')}>系统设置</button>
                </div>
              </div>
            {:else if tasksError}
              <div class="state-panel" data-tone="danger">
                <div class="state-title">任务列表加载失败</div>
                <p>{tasksError}</p>
                <button class="secondary-button" type="button" onclick={refreshRecentOverview} disabled={tasksLoading || taskSummaryLoading}>重新加载</button>
              </div>
            {:else if tasksLoading && !hasTasks}
              <div class="loading-list" aria-label="最近任务加载中">
                {#each Array.from({ length: 3 }) as _, index (`loading-${index}`)}
                  <div class="loading-card">
                    <div class="loading-line loading-line-wide"></div>
                    <div class="loading-line"></div>
                    <div class="loading-line loading-line-short"></div>
                  </div>
                {/each}
              </div>
            {:else if recentIsEmpty}
              <div class="state-panel" data-tone="neutral">
                <div class="state-title">还没有最近任务</div>
                <p>先在上面的标签里提交一个任务，这里就会开始显示实时进度。</p>
              </div>
            {:else if filteredRecentIsEmpty}
              <div class="state-panel" data-tone="neutral">
                <div class="state-title">当前筛选下没有任务</div>
                <p>{visibleTaskSummaryText} 可以切到“日常视图”或“全部”继续查看。</p>
              </div>
            {:else}
              <div class="task-list" role="list">
                {#each visibleTasks as task (task.task_id)}
                  <article class="task-item" data-selected={selectedTaskId === task.task_id ? 'true' : undefined}>
                    <button class="task-main" type="button" onclick={() => handleTaskSelect(task)}>
                      <div class="task-head">
                        <div class="task-title-wrap">
                          <h4 class="task-title">{task.title || '未命名任务'}</h4>
                          <div class="task-meta">
                            <span>VID：{task.vid || '—'}</span>
                            <span>阶段：{task.failed_stage || task.stage || '等待开始'}</span>
                            <span>分类：{getTaskBucketLabel(task)}</span>
                          </div>
                        </div>
                        <div class="task-badges">
                          <span class="status-badge" data-tone={getTaskBucketTone(task)}>{getTaskBucketLabel(task)}</span>
                          <span class="status-badge" data-tone={getTaskStatusTone(task.status)}>{getTaskStatusLabel(task.status)}</span>
                        </div>
                      </div>

                      <div class="progress-row">
                        <span>进度</span>
                        <div class="progress-track" aria-hidden="true">
                          <div class="progress-fill" style={`width: ${clampProgress(task.progress)}%`}></div>
                        </div>
                        <span class="mono">{clampProgress(task.progress)}%</span>
                      </div>

                      <p class="task-detail">{getTaskLatestText(task)}</p>
                    </button>

                    {#if canOpenTaskReport(task) || task.can_retry_pipeline || task.can_retry_sync || canCancelTask(task) || canArchiveTask(task) || canDeleteTask(task)}
                      <div class="task-side">
                        {#if canOpenTaskReport(task)}
                          <a
                            class="ghost-button task-report-link"
                            href={getTaskReportHref(task)}
                            onclick={(event) => event.stopPropagation()}
                          >
                            打开报告
                          </a>
                        {/if}
                        {#if canCancelTask(task)}
                          <button
                            class="ghost-button ghost-button-danger"
                            type="button"
                            onclick={(event) => handleCancelTask(event, task)}
                            disabled={cancellingTaskIds.includes(task.task_id)}
                          >
                            {cancellingTaskIds.includes(task.task_id) ? '停止中…' : '停止'}
                          </button>
                        {/if}
                        {#if task.can_retry_pipeline}
                          <button
                            class="ghost-button"
                            type="button"
                            onclick={(event) => handleRetryPipeline(event, task)}
                            disabled={retryingPipelineTaskIds.includes(task.task_id)}
                          >
                            {retryingPipelineTaskIds.includes(task.task_id) ? '排队中…' : '重新分析'}
                          </button>
                        {/if}
                        {#if task.can_retry_sync}
                          <button
                            class="ghost-button"
                            type="button"
                            onclick={(event) => handleRetrySync(event, task)}
                            disabled={retryingTaskIds.includes(task.task_id)}
                          >
                            {retryingTaskIds.includes(task.task_id) ? '重试中…' : '重试同步'}
                          </button>
                        {/if}
                        {#if canArchiveTask(task)}
                          <button
                            class="ghost-button"
                            type="button"
                            onclick={(event) => handleArchiveTask(event, task)}
                            disabled={archivingTaskIds.includes(task.task_id)}
                          >
                            {archivingTaskIds.includes(task.task_id) ? '归档中…' : '归档'}
                          </button>
                        {/if}
                        {#if canDeleteTask(task)}
                          <button
                            class="ghost-button"
                            type="button"
                            onclick={(event) => handleDeleteTask(event, task)}
                            disabled={deletingTaskIds.includes(task.task_id)}
                          >
                            {deletingTaskIds.includes(task.task_id) ? '删除中…' : '删除'}
                          </button>
                        {/if}
                      </div>
                    {/if}
                  </article>
                {/each}
              </div>
            {/if}
          </section>

          {#if showLogsPanel}
            <section class="panel-block panel-block-tight">
              <div class="section-head">
                <div>
                  <h3>最近日志</h3>
                  <p>
                    {#if selectedTask}
                      {selectedTask.title || '未命名任务'} · {selectedTask.vid || '—'}
                    {:else if selectedTaskId}
                      任务 ID：{selectedTaskId}
                    {:else}
                      点一条任务后，这里会显示最近日志。
                    {/if}
                  </p>
                </div>

                {#if selectedTaskId}
                  <button class="secondary-button" type="button" onclick={() => loadTaskLogs(selectedTaskId)} disabled={logsLoading}>
                    {logsLoading ? '加载中…' : '刷新日志'}
                  </button>
                {/if}
              </div>

              {#if logsLoading}
                <div class="state-panel" data-tone="neutral">
                  <div class="state-title">正在拉取日志</div>
                  <p>马上就好，这里会展示最近 {LOG_LIMIT} 条日志。</p>
                </div>
              {:else if logsError}
                <div class="state-panel" data-tone="danger">
                  <div class="state-title">日志加载失败</div>
                  <p>{logsError}</p>
                </div>
              {:else if taskLogs.length > 0}
                <div class="log-list" role="log" aria-live="polite">
                  {#each taskLogs as line, index (`${selectedTaskId}-${index}`)}
                    <div class="log-line">
                      <span class="log-index">{String(index + 1).padStart(2, '0')}</span>
                      <span class="log-text">{line}</span>
                    </div>
                  {/each}
                </div>

                {#if logsTruncated}
                  <p class="log-footnote">日志太长，当前只展示最近一部分。</p>
                {/if}
              {:else if selectedTaskId}
                <div class="state-panel" data-tone="neutral">
                  <div class="state-title">暂时还没有日志</div>
                  <p>{selectedTaskLatestText}</p>
                </div>
              {/if}
            </section>
          {/if}
        {/if}
      </div>
    </div>
  </div>
{/if}

<style>
  .drawer-layer {
    --bg: color-mix(in srgb, var(--surface-container-lowest) 70%, transparent);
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
    --success: var(--success);
    --danger: var(--danger);
    position: fixed;
    inset: 0;
    z-index: 70;
    pointer-events: none;
  }

  .drawer-mask {
    position: absolute;
    inset: 0;
    border: 0;
    background: var(--bg);
    pointer-events: auto;
  }

  .drawer-panel {
    position: absolute;
    top: 12px;
    right: 12px;
    bottom: 12px;
    width: min(460px, calc(100vw - 24px));
    display: flex;
    flex-direction: column;
    overflow: hidden;
    border: 1px solid var(--line-strong);
    border-radius: 4px;
    background: color-mix(in srgb, var(--panel) 94%, transparent);
    box-shadow: none;
    pointer-events: auto;
    color: var(--text-primary);
    backdrop-filter: blur(12px);
  }

  .drawer-header {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 12px;
    padding: 16px 18px 12px;
    border-bottom: 1px solid var(--line);
    background: rgba(255, 255, 255, 0.02);
  }

  .header-copy h2 {
    margin: 4px 0 0;
    font-size: 20px;
    line-height: 1.25;
    font-weight: 700;
    letter-spacing: -0.02em;
  }

  .header-copy p {
    margin: 6px 0 0;
    font-size: 12px;
    line-height: 1.55;
    color: var(--text-secondary);
  }

  .eyebrow {
    font-size: 11px;
    letter-spacing: 0.16em;
    text-transform: uppercase;
    color: var(--text-muted);
  }

  .icon-button,
  .primary-button,
  .secondary-button,
  .ghost-button,
  .tab-button {
    border: 1px solid var(--line-strong);
    border-radius: 4px;
    transition:
      transform 0.18s ease,
      border-color 0.18s ease,
      background-color 0.18s ease,
      color 0.18s ease;
  }

  .icon-button,
  .secondary-button,
  .ghost-button {
    background: rgba(255, 255, 255, 0.03);
    color: var(--text-primary);
  }

  .icon-button,
  .secondary-button,
  .ghost-button,
  .primary-button {
    cursor: pointer;
  }

  .icon-button:hover,
  .secondary-button:hover,
  .ghost-button:hover,
  .tab-button:hover,
  .primary-button:hover {
    transform: translateY(-1px);
  }

  .icon-button:active,
  .secondary-button:active,
  .ghost-button:active,
  .tab-button:active,
  .primary-button:active {
    transform: translateY(0);
  }

  .icon-button:disabled,
  .secondary-button:disabled,
  .ghost-button:disabled,
  .primary-button:disabled {
    cursor: not-allowed;
    opacity: 0.56;
    transform: none;
  }

  .icon-button {
    min-width: 64px;
    padding: 10px 12px;
    font-size: 12px;
    line-height: 1;
  }

  .drawer-tabs {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 8px;
    padding: 10px 12px;
    border-bottom: 1px solid var(--line);
    background: rgba(255, 255, 255, 0.018);
  }

  .tab-button {
    padding: 10px 12px;
    background: rgba(255, 255, 255, 0.02);
    color: var(--text-secondary);
    font-size: 13px;
    line-height: 1.2;
    font-weight: 600;
  }

  .tab-button[data-active='true'] {
    background: var(--accent-soft);
    border-color: var(--highlight-border);
    color: var(--text-primary);
  }

  .drawer-body {
    flex: 1;
    overflow: auto;
    padding: 14px;
    display: flex;
    flex-direction: column;
    gap: 14px;
  }

  .panel-block {
    border: 1px solid var(--line);
    border-radius: 4px;
    background: color-mix(in srgb, var(--panel-2) 92%, transparent);
    padding: 14px;
  }

  .panel-block-tight {
    padding: 12px;
  }

  .section-head {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 12px;
    margin-bottom: 12px;
  }

  .section-head h3 {
    margin: 0;
    font-size: 15px;
    line-height: 1.3;
    font-weight: 700;
  }

  .section-head p {
    margin: 4px 0 0;
    font-size: 12px;
    line-height: 1.55;
    color: var(--text-secondary);
  }

  .section-badge,
  .live-badge,
  .status-badge {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 6px;
    min-height: 28px;
    padding: 0 10px;
    border-radius: 2px;
    border: 1px solid var(--line-strong);
    font-size: 11px;
    line-height: 1;
    white-space: nowrap;
  }

  .section-badge,
  .live-badge {
    color: var(--text-secondary);
    background: rgba(255, 255, 255, 0.02);
  }

  .live-badge[data-state='live'] {
    color: var(--success);
    border-color: color-mix(in srgb, var(--success) 30%, var(--line-strong));
    background: color-mix(in srgb, var(--success) 10%, transparent);
  }

  .live-badge[data-state='reconnecting'] {
    color: var(--accent);
    border-color: rgba(207, 154, 99, 0.28);
    background: rgba(207, 154, 99, 0.1);
  }

  .section-actions {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
    justify-content: flex-end;
  }

  .form-stack {
    display: flex;
    flex-direction: column;
    gap: 14px;
  }

  .task-entry-form {
    display: flex;
    flex-direction: column;
    gap: 16px;
    padding: 12px;
    border: 1px solid color-mix(in srgb, var(--line-strong) 64%, var(--accent) 28%);
    border-radius: 4px;
    background: linear-gradient(
      180deg,
      color-mix(in srgb, var(--panel-3) 90%, var(--accent-soft)) 0%,
      color-mix(in srgb, var(--panel) 92%, var(--panel-2)) 100%
    );
    box-shadow:
      inset 0 1px 0 rgba(255, 255, 255, 0.05),
      inset 0 0 0 1px rgba(0, 0, 0, 0.16);
  }

  .field {
    display: flex;
    flex-direction: column;
    gap: 8px;
  }

  .task-entry-form > .field {
    padding: 10px;
    border: 1px solid color-mix(in srgb, var(--line-strong) 78%, var(--text-primary) 18%);
    border-radius: 4px;
    background: color-mix(in srgb, var(--panel) 48%, var(--panel-3));
    box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.03);
    overflow: hidden;
    transition:
      border-color 0.18s ease,
      background-color 0.18s ease,
      box-shadow 0.18s ease;
  }

  .task-entry-form > .field:focus-within {
    border-color: color-mix(in srgb, var(--accent) 66%, var(--text-primary));
    background: color-mix(in srgb, var(--panel) 40%, var(--accent-soft));
    box-shadow: 0 0 0 2px color-mix(in srgb, var(--accent) 18%, transparent);
  }

  .field-label {
    font-size: 12px;
    line-height: 1.2;
    font-weight: 600;
    color: var(--text-primary);
  }

  .task-entry-form > .field .field-label {
    display: block;
    margin: -10px -10px 10px;
    padding: 8px 10px;
    border-bottom: 1px solid color-mix(in srgb, var(--line-strong) 76%, var(--text-primary) 14%);
    background: color-mix(in srgb, var(--panel-3) 84%, var(--panel));
    letter-spacing: 0.02em;
  }

  .field-input {
    width: 100%;
    border: 1px solid color-mix(in srgb, var(--line-strong) 82%, #7b6855 18%);
    border-radius: 4px;
    background: #fbf7f1;
    box-shadow:
      inset 0 1px 0 rgba(255, 255, 255, 0.88),
      inset 0 0 0 1px rgba(48, 37, 26, 0.05);
    color: #201a14;
    padding: 11px 12px;
    font-size: 13px;
    line-height: 1.45;
    resize: vertical;
    outline: none;
    transition:
      border-color 0.18s ease,
      background-color 0.18s ease,
      box-shadow 0.18s ease;
  }

  .field-input::placeholder {
    color: #786d62;
  }

  .field-input:hover {
    border-color: color-mix(in srgb, var(--line-strong) 64%, #7b6855 36%);
    background: #fffdfa;
  }

  .field-input:focus,
  .field-input:focus-visible {
    border-color: color-mix(in srgb, var(--accent) 78%, #7b6855 22%);
    background: #fffdfa;
    box-shadow:
      0 0 0 2px color-mix(in srgb, var(--accent) 24%, transparent),
      0 0 0 5px color-mix(in srgb, var(--accent) 10%, transparent),
      inset 0 1px 0 rgba(255, 255, 255, 0.9);
  }

  .field-textarea {
    min-height: 180px;
  }

  .field-help,
  .field-error,
  .counter,
  .submit-hint,
  .log-footnote {
    font-size: 12px;
    line-height: 1.5;
  }

  .field-help,
  .submit-hint,
  .log-footnote {
    color: var(--text-secondary);
  }

  .field-error {
    color: var(--danger);
  }

  .field-foot {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
  }

  .counter,
  .mono,
  .log-index {
    font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, Liberation Mono, monospace;
  }

  .counter,
  .mono {
    color: var(--text-muted);
  }

  .submit-row {
    display: flex;
    flex-direction: column;
    gap: 8px;
  }

  .primary-button,
  .secondary-button,
  .ghost-button {
    min-height: 40px;
    padding: 0 14px;
    font-size: 13px;
    font-weight: 600;
  }

  .primary-button {
    background: var(--accent-soft);
    border-color: var(--highlight-border);
    color: var(--text-primary);
  }

  .ghost-button {
    min-height: 34px;
    padding: 0 12px;
    font-size: 12px;
  }

  .notice,
  .state-panel {
    border-radius: 12px;
    border: 1px solid var(--line-strong);
    background: rgba(255, 255, 255, 0.025);
  }

  .notice {
    padding: 10px 12px;
    font-size: 12px;
    line-height: 1.5;
    color: var(--text-primary);
  }

  .notice[data-tone='success'] {
    border-color: color-mix(in srgb, var(--success) 28%, var(--line-strong));
    background: color-mix(in srgb, var(--success) 9%, transparent);
  }

  .notice[data-tone='danger'],
  .state-panel[data-tone='danger'] {
    border-color: color-mix(in srgb, var(--danger) 32%, var(--line-strong));
    background: color-mix(in srgb, var(--danger) 8%, transparent);
  }

  .task-health-card {
    display: grid;
    grid-template-columns: minmax(0, 1.2fr) minmax(180px, 0.8fr);
    gap: 14px;
    padding: 14px;
    border: 1px solid var(--line-strong);
    border-radius: 14px;
    background: color-mix(in srgb, var(--panel) 94%, var(--accent-soft));
  }

  .task-health-card[data-tone='success'] {
    border-color: color-mix(in srgb, var(--success) 24%, var(--line-strong));
    background: color-mix(in srgb, var(--success) 8%, var(--panel));
  }

  .task-health-card[data-tone='danger'] {
    border-color: color-mix(in srgb, var(--danger) 28%, var(--line-strong));
    background: color-mix(in srgb, var(--danger) 8%, var(--panel));
  }

  .task-health-card[data-tone='accent'] {
    border-color: color-mix(in srgb, var(--accent) 32%, var(--line-strong));
    background: color-mix(in srgb, var(--accent-soft) 72%, var(--panel));
  }

  .task-health-main {
    display: flex;
    flex-direction: column;
    gap: 7px;
    min-width: 0;
  }

  .task-health-kicker {
    font-size: 11px;
    line-height: 1.2;
    font-weight: 700;
    letter-spacing: 0.08em;
    color: var(--text-muted);
  }

  .task-health-main h4 {
    margin: 0;
    font-size: 16px;
    line-height: 1.35;
    color: var(--text-primary);
  }

  .task-health-main p {
    margin: 0;
    font-size: 12px;
    line-height: 1.65;
    color: var(--text-secondary);
  }

  .task-health-time {
    font-size: 11px;
    color: var(--text-muted);
  }

  .task-health-stats {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 8px;
  }

  .task-health-stat {
    display: flex;
    flex-direction: column;
    gap: 3px;
    min-width: 0;
    padding: 9px 10px;
    border: 1px solid var(--line);
    border-radius: 10px;
    background: rgba(255, 255, 255, 0.025);
  }

  .task-health-stat strong {
    font-size: 18px;
    line-height: 1;
    color: var(--text-primary);
  }

  .task-health-stat span {
    font-size: 11px;
    line-height: 1.3;
    color: var(--text-muted);
  }

  .task-health-stat[data-tone='success'] strong {
    color: var(--success);
  }

  .task-health-stat[data-tone='danger'] strong {
    color: var(--danger);
  }

  .task-health-stat[data-tone='accent'] strong {
    color: var(--accent);
  }

  .health-focus-list {
    display: flex;
    flex-direction: column;
    gap: 8px;
    padding: 12px;
    border: 1px solid color-mix(in srgb, var(--danger) 24%, var(--line-strong));
    border-radius: 12px;
    background: color-mix(in srgb, var(--danger) 7%, transparent);
  }

  .health-focus-title {
    font-size: 12px;
    font-weight: 700;
    color: var(--text-primary);
  }

  .health-focus-item {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: 3px;
    padding: 9px 10px;
    border: 1px solid var(--line);
    border-radius: 10px;
    background: rgba(255, 255, 255, 0.025);
    color: inherit;
    text-align: left;
    cursor: pointer;
  }

  .health-focus-item span {
    font-size: 12px;
    font-weight: 700;
    color: var(--text-primary);
  }

  .health-focus-item small {
    font-size: 11px;
    line-height: 1.45;
    color: var(--text-secondary);
  }

  .task-filter-panel {
    display: flex;
    flex-direction: column;
    gap: 10px;
    padding: 12px;
    border: 1px solid var(--line-strong);
    border-radius: 12px;
    background: rgba(255, 255, 255, 0.02);
  }

  .task-filter-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    font-size: 12px;
    line-height: 1.45;
    color: var(--text-secondary);
  }

  .task-filter-inline-actions {
    display: inline-flex;
    align-items: center;
    justify-content: flex-end;
    gap: 8px;
    flex-wrap: wrap;
  }

  .filter-inline-button {
    border: 0;
    background: transparent;
    color: var(--accent);
    font-size: 12px;
    font-weight: 700;
    cursor: pointer;
    white-space: nowrap;
  }

  .filter-inline-button:disabled {
    cursor: not-allowed;
    opacity: 0.58;
  }

  .task-filter-tabs {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 8px;
  }

  .task-filter-tab {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    min-width: 0;
    min-height: 36px;
    padding: 0 10px;
    border: 1px solid var(--line);
    border-radius: 10px;
    background: rgba(255, 255, 255, 0.025);
    color: var(--text-secondary);
    cursor: pointer;
  }

  .task-filter-tab span {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    font-size: 12px;
    font-weight: 700;
  }

  .task-filter-tab strong {
    font-size: 12px;
    color: var(--text-primary);
  }

  .task-filter-tab[data-active='true'] {
    border-color: var(--highlight-border);
    background: var(--accent-soft);
    color: var(--text-primary);
  }

  .task-filter-tab[data-active='true'][data-tone='success'] strong {
    color: var(--success);
  }

  .task-filter-tab[data-active='true'][data-tone='danger'] strong {
    color: var(--danger);
  }

  .task-filter-tab[data-active='true'][data-tone='accent'] strong {
    color: var(--accent);
  }

  .submit-guidance {
    display: flex;
    flex-direction: column;
    gap: 12px;
    padding: 14px;
    border: 1px solid var(--line-strong);
    border-radius: 14px;
    background: color-mix(in srgb, var(--panel) 94%, var(--accent-soft));
  }

  .submit-guidance[data-tone='success'] {
    border-color: color-mix(in srgb, var(--success) 24%, var(--line-strong));
    background: color-mix(in srgb, var(--success) 10%, var(--panel));
  }

  .submit-guidance[data-tone='danger'] {
    border-color: color-mix(in srgb, var(--danger) 24%, var(--line-strong));
    background: color-mix(in srgb, var(--danger) 8%, var(--panel));
  }

  .submit-guidance[data-tone='accent'] {
    border-color: color-mix(in srgb, var(--accent) 32%, var(--line-strong));
    background: color-mix(in srgb, var(--accent-soft) 72%, var(--panel));
  }

  .submit-guidance-copy {
    display: flex;
    flex-direction: column;
    gap: 8px;
  }

  .submit-guidance-kicker {
    font-size: 11px;
    line-height: 1.2;
    font-weight: 700;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--text-muted);
  }

  .submit-guidance h4 {
    margin: 0;
    font-size: 16px;
    line-height: 1.35;
    font-weight: 700;
    color: var(--text-primary);
  }

  .submit-guidance p,
  .submit-guidance-footnote {
    margin: 0;
    font-size: 12px;
    line-height: 1.65;
    color: var(--text-secondary);
  }

  .submit-guidance-meta {
    display: flex;
    flex-wrap: wrap;
    gap: 6px 12px;
    font-size: 11px;
    line-height: 1.45;
    color: var(--text-muted);
  }

  .submit-guidance-actions {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }

  .submit-guidance-button {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-width: 0;
    text-decoration: none;
    white-space: nowrap;
  }

  .submit-guidance-footnote {
    padding-top: 2px;
  }

  .state-panel {
    display: flex;
    flex-direction: column;
    gap: 10px;
    padding: 14px;
  }

  .state-title {
    font-size: 13px;
    line-height: 1.3;
    font-weight: 700;
    color: var(--text-primary);
  }

  .state-panel p {
    margin: 0;
    font-size: 12px;
    line-height: 1.6;
    color: var(--text-secondary);
  }

  .state-actions {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
  }

  .loading-list {
    display: flex;
    flex-direction: column;
    gap: 10px;
  }

  .loading-card {
    border: 1px solid var(--line);
    border-radius: 12px;
    background: rgba(255, 255, 255, 0.025);
    padding: 12px;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }

  .loading-line {
    height: 10px;
    border-radius: 999px;
    background: rgba(255, 255, 255, 0.06);
  }

  .loading-line-wide {
    width: 78%;
  }

  .loading-line-short {
    width: 42%;
  }

  .task-list {
    display: flex;
    flex-direction: column;
    gap: 10px;
  }

  .task-item {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 10px;
    align-items: stretch;
    padding: 10px;
    border: 1px solid var(--line);
    border-radius: 4px;
    background: color-mix(in srgb, var(--panel) 96%, transparent);
  }

  .task-item[data-selected='true'] {
    border-color: var(--highlight-border);
    background: var(--accent-soft);
  }

  .task-main {
    border: 0;
    padding: 0;
    background: transparent;
    color: inherit;
    text-align: left;
    cursor: pointer;
    display: flex;
    flex-direction: column;
    gap: 10px;
  }

  .task-head {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 8px;
  }

  .task-title-wrap {
    min-width: 0;
  }

  .task-badges {
    display: flex;
    align-items: flex-start;
    justify-content: flex-end;
    gap: 6px;
    flex-wrap: wrap;
    max-width: 180px;
  }

  .task-title {
    margin: 0;
    font-size: 14px;
    line-height: 1.4;
    font-weight: 700;
    color: var(--text-primary);
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
  }

  .task-meta {
    margin-top: 4px;
    display: flex;
    flex-wrap: wrap;
    gap: 4px 10px;
    font-size: 11px;
    line-height: 1.4;
    color: var(--text-muted);
  }

  .status-badge {
    color: var(--text-secondary);
    background: rgba(255, 255, 255, 0.03);
  }

  .status-badge[data-tone='success'] {
    color: var(--success);
    border-color: color-mix(in srgb, var(--success) 28%, var(--line-strong));
    background: color-mix(in srgb, var(--success) 8%, transparent);
  }

  .status-badge[data-tone='danger'] {
    color: var(--danger);
    border-color: color-mix(in srgb, var(--danger) 28%, var(--line-strong));
    background: color-mix(in srgb, var(--danger) 8%, transparent);
  }

  .status-badge[data-tone='accent'] {
    color: var(--accent);
    border-color: rgba(207, 154, 99, 0.28);
    background: rgba(207, 154, 99, 0.1);
  }

  .progress-row {
    display: grid;
    grid-template-columns: auto minmax(0, 1fr) auto;
    gap: 8px;
    align-items: center;
    font-size: 11px;
    line-height: 1.2;
    color: var(--text-secondary);
  }

  .progress-track {
    height: 8px;
    overflow: hidden;
    border-radius: 2px;
    background: color-mix(in srgb, var(--panel-3) 88%, transparent);
  }

  .progress-fill {
    height: 100%;
    border-radius: inherit;
    background: var(--accent);
  }

  .task-detail {
    margin: 0;
    font-size: 12px;
    line-height: 1.55;
    color: var(--text-secondary);
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
  }

  .task-side {
    display: flex;
    flex-direction: column;
    align-items: stretch;
    gap: 6px;
  }

  .task-report-link {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    text-decoration: none;
  }

  .ghost-button-danger {
    color: var(--danger);
    border-color: color-mix(in srgb, var(--danger) 28%, var(--line-strong));
    background: color-mix(in srgb, var(--danger) 7%, transparent);
  }

  .log-list {
    display: flex;
    flex-direction: column;
    gap: 8px;
    max-height: 280px;
    overflow: auto;
    padding-right: 4px;
  }

  .log-line {
    display: grid;
    grid-template-columns: 28px minmax(0, 1fr);
    gap: 10px;
    align-items: flex-start;
    padding: 8px 10px;
    border: 1px solid var(--line);
    border-radius: 10px;
    background: rgba(255, 255, 255, 0.02);
  }

  .log-index {
    color: var(--text-muted);
    font-size: 11px;
    line-height: 1.5;
  }

  .log-text {
    min-width: 0;
    font-size: 12px;
    line-height: 1.55;
    color: var(--text-secondary);
    white-space: pre-wrap;
    word-break: break-word;
  }

  @media (max-width: 640px) {
    .drawer-panel {
      top: 10px;
      right: 10px;
      bottom: 10px;
      width: calc(100vw - 20px);
    }

    .drawer-header {
      padding: 14px 14px 12px;
    }

    .drawer-body {
      padding: 12px;
    }

    .task-item {
      grid-template-columns: 1fr;
    }

    .task-side {
      justify-content: flex-start;
    }

    .task-health-card {
      grid-template-columns: 1fr;
    }

    .task-filter-tabs {
      grid-template-columns: repeat(2, minmax(0, 1fr));
    }

    .task-filter-head {
      align-items: flex-start;
      flex-direction: column;
    }

    .task-filter-inline-actions {
      justify-content: flex-start;
    }

    .field-foot,
    .section-head {
      flex-direction: column;
      align-items: flex-start;
    }

    .section-actions,
    .submit-guidance-actions {
      justify-content: flex-start;
    }

    .submit-guidance-button {
      width: 100%;
      white-space: normal;
    }
  }
</style>
