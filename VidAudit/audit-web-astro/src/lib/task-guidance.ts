import type { TaskRecord } from './report-types';

export type SubmitGuidanceTone = 'neutral' | 'success' | 'danger' | 'accent';

export function hasIncompleteArtifacts(task: Pick<TaskRecord, 'artifact_summary'> | null | undefined): boolean {
  const summary = task?.artifact_summary;
  if (!summary) return false;
  return Boolean(summary.report_ready === false || summary.summary_ready === false || summary.meta_ready === false || summary.artifact_incomplete);
}

export function shouldTreatTaskAsWarning(
  task: Pick<TaskRecord, 'status' | 'artifact_incomplete' | 'artifact_summary'> | null | undefined,
): boolean {
  if (!task) return false;
  return task.status === 'completed' && (Boolean(task.artifact_incomplete) || hasIncompleteArtifacts(task));
}

type GuidanceTask = Pick<
  TaskRecord,
  'status' | 'artifact_incomplete' | 'artifact_summary' | 'error_title' | 'error_hint' | 'display_bucket'
>;

export function getSubmitGuidanceTitle(task: GuidanceTask | null | undefined) {
  if (shouldTreatTaskAsWarning(task)) {
    return '这条任务看着完成了，但产物还没收干净';
  }

  if (task?.status === 'failed' && task.error_title) {
    return task.error_title;
  }

  if (task?.display_bucket === 'history') {
    return '这是历史失败，不代表当前服务异常';
  }

  switch (task?.status) {
    case 'completed':
      return '报告已经出来，可以直接去读';
    case 'failed':
      return '这条任务卡住了，先看日志再决定是否重试';
    case 'cancelled':
      return '这条任务已经停止';
    case 'running':
    case 'queued':
      return '任务已经收下，下一步先盯进度';
    case 'retry_scheduled':
      return task.error_title || '模型接口不稳，系统已安排自动重试';
    default:
      return '先看这条任务，下一步就按这里走';
  }
}

export function getSubmitGuidanceDescription(task: GuidanceTask | null | undefined) {
  if (shouldTreatTaskAsWarning(task)) {
    return '正文可能已经写出来了，但缓存里还缺摘要、元数据或某一阶段结果。先别当成彻底成功：优先点「重新分析」让整条管线重跑；若只是前端同步脚本失败，再用「重试同步」。按阶段单独重跑尚未接入。';
  }

  if (task?.error_hint) {
    return task.error_hint;
  }

  switch (task?.status) {
    case 'completed':
      return '报告已经生成好了，可以直接打开细读；如果你在挑选案例，也可以顺手进入对比工作台，并预填当前样本。';
    case 'failed':
      return '先看最近日志，把失败点看清楚。管线或模型类错误用「重新分析」；若明确是同步脚本/静态资源问题，再用「重试同步」更省时间。';
    case 'cancelled':
      return '这条任务已从队列或运行链路里停止。需要重新跑时可以重新提交；不想保留记录时可在最近任务里删除。';
    case 'retry_scheduled':
      return '系统已经把这条任务放进自动重试队列，不用重复提交；如果一直失败，再手动重新分析。';
    case 'running':
    case 'queued':
      return '先看最近日志和阶段进度就够了，管线会自己往下跑，不用你一遍遍重复提交。';
    default:
      return '先看这条任务的最新状态，再决定下一步是读报告、看日志，还是继续排查。';
  }
}

export function getSubmitGuidanceFootnote(task: Pick<TaskRecord, 'status' | 'artifact_incomplete' | 'artifact_summary'> | null | undefined) {
  if (shouldTreatTaskAsWarning(task)) {
    return '先把同步和摘要补完整，再去读报告，能少走回头路。';
  }

  switch (task?.status) {
    case 'completed':
      return '读完这份，再去横向比两条，最容易看出差距。';
    case 'failed':
      return '别急着重复提交，先看失败点更省时间。';
    case 'cancelled':
      return '已停止的任务不会继续自动分析。';
    case 'running':
    case 'queued':
      return '管线会自动往下跑，你盯这里就够了。';
    default:
      return '先把这条任务看明白，再决定下一步。';
  }
}

export function getSubmitGuidanceTone(task: Pick<TaskRecord, 'status' | 'artifact_incomplete' | 'artifact_summary'> | null | undefined): SubmitGuidanceTone {
  if (shouldTreatTaskAsWarning(task)) {
    return 'danger';
  }

  switch (task?.status) {
    case 'completed':
      return 'success';
    case 'failed':
      return 'danger';
    case 'cancelled':
      return 'neutral';
    case 'running':
    case 'queued':
      return 'accent';
    default:
      return 'neutral';
  }
}
