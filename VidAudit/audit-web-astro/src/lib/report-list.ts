import type {
  ContentCategory,
  ReportCollectionMetrics,
  ReportKindFilter,
  ReportListItem,
  ReportSortKey,
} from './report-types';
import { parseLooseDate, toNumber } from './format';

const CONTENT_CATEGORY_LABELS: Record<string, string> = {
  games: '游戏内容',
  kids: '少儿内容',
  story: '故事剧情',
  challenge: '挑战闯关',
  education: '教育科普',
  entertainment: '泛娱乐',
  performance: '表演展示',
  uncategorized: '未分类',
  all_cases: '全部案例',
  bad_cases: '问题案例',
  task_live: '实时任务',
};

function scoreLabelToNumeric(score: unknown): number {
  const text = String(score || '').trim().toUpperCase();
  if (!text || text === '—') return 0;
  if (text === 'SSS') return 10;

  const baseMap: Record<string, number> = {
    S: 9.7,
    A: 8.5,
    B: 7,
    C: 5.5,
    D: 4,
    E: 2.5,
    F: 1,
  };

  const base = baseMap[text.charAt(0)];
  if (!base) return 0;
  if (text.includes('+')) return base + 0.3;
  if (text.includes('-')) return base - 0.3;
  return base;
}

export function isTaskEntry(item: ReportListItem): boolean {
  return item.entry_kind === 'task';
}

export function isReportEntry(item: ReportListItem): boolean {
  return !isTaskEntry(item);
}

export function getReportTitle(item: ReportListItem): string {
  return item.title_zh || item.title || item.vid;
}

export function getReportSecondaryTitle(item: ReportListItem): string {
  if (!item.title || !item.title_zh) return '';
  return item.title === item.title_zh ? '' : item.title;
}

export function getReportScoreValue(item: ReportListItem): number {
  return toNumber(item.score_numeric, toNumber(item.weighted, scoreLabelToNumeric(item.score)));
}

export function getReportIssueCount(item: ReportListItem): number {
  return toNumber(item.report_improvement_count, toNumber(item.issues, 0));
}

export function getReportCoverGrade(item: ReportListItem): string {
  return String(item.cover_grade || '').trim() || '未评';
}

export function getReportKindLabel(item: ReportListItem): string {
  if (isTaskEntry(item)) {
    return item.content_kind === 'text' ? '文本任务' : '视频任务';
  }

  return item.content_kind === 'text' ? '文本报告' : '视频报告';
}

export function getEntryFamilyLabel(item: ReportListItem): string {
  return isTaskEntry(item) ? '任务' : '报告';
}

export function getContentCategoryValue(item: ReportListItem): string {
  if (isTaskEntry(item)) {
    return String(item.case_label || 'task_live').trim() || 'task_live';
  }

  return String(item.content_category || item.case_label || 'uncategorized').trim() || 'uncategorized';
}

export function getContentCategoryLabel(category: string): string {
  return CONTENT_CATEGORY_LABELS[category] || category || '未分类';
}

export function buildCategoryOptions(items: ReportListItem[]) {
  const values = new Set<string>();

  for (const item of items) {
    values.add(getContentCategoryValue(item));
  }

  return [
    { value: 'all', label: '全部分类' },
    ...Array.from(values)
      .sort((left, right) => getContentCategoryLabel(left).localeCompare(getContentCategoryLabel(right), 'zh-CN'))
      .map((value) => ({ value, label: getContentCategoryLabel(value) })),
  ];
}

export function buildReportCollectionMetrics(items: ReportListItem[]): ReportCollectionMetrics {
  return items.reduce<ReportCollectionMetrics>(
    (acc, item) => {
      acc.total += 1;
      if (isTaskEntry(item)) acc.taskCount += 1;
      else acc.reportCount += 1;

      if (item.content_kind === 'text') acc.textCount += 1;
      else acc.videoCount += 1;

      if (getReportScoreValue(item) >= 8) acc.highScoreCount += 1;
      if (['medium', 'high'].includes(String(item.risk_level || '').toLowerCase())) acc.flaggedCount += 1;
      return acc;
    },
    {
      total: 0,
      videoCount: 0,
      textCount: 0,
      taskCount: 0,
      reportCount: 0,
      highScoreCount: 0,
      flaggedCount: 0,
    },
  );
}

export function filterReportList(
  items: ReportListItem[],
  keyword: string,
  kindFilter: ReportKindFilter,
  categoryFilter = 'all',
): ReportListItem[] {
  const query = keyword.trim().toLowerCase();

  return items.filter((item) => {
    const itemContentKind = item.content_kind || 'video';

    if (kindFilter === 'task' && !isTaskEntry(item)) {
      return false;
    }

    if (kindFilter === 'report' && isTaskEntry(item)) {
      return false;
    }

    if (kindFilter === 'video' && itemContentKind !== 'video') {
      return false;
    }

    if (kindFilter === 'text' && itemContentKind !== 'text') {
      return false;
    }

    if (categoryFilter !== 'all' && getContentCategoryValue(item) !== categoryFilter) {
      return false;
    }

    if (!query) return true;

    const haystack = [
      item.vid,
      item.task_id,
      item.title,
      item.title_zh,
      item.channel,
      item.oneliner,
      item.audience,
      item.case_label,
      item.created_by,
      item.learning_value,
      item.audit_verdict_label,
      item.task_stage,
      item.task_status,
      item.task_error,
      getContentCategoryLabel(getContentCategoryValue(item)),
    ]
      .filter(Boolean)
      .join(' ')
      .toLowerCase();

    return haystack.includes(query);
  });
}

function getReportRecentTimestamp(item: ReportListItem): number {
  return parseLooseDate(item.task_updated_at || item.task_created_at || item.task_finished_at || item.submitted_at || item.upload_date || '');
}

export function sortReportList(items: ReportListItem[], sortKey: ReportSortKey): ReportListItem[] {
  const sorted = [...items];

  sorted.sort((left, right) => {
    if (sortKey === 'score') {
      return getReportScoreValue(right) - getReportScoreValue(left) || getReportRecentTimestamp(right) - getReportRecentTimestamp(left);
    }

    if (sortKey === 'views') {
      return toNumber(right.view_count, 0) - toNumber(left.view_count, 0) || getReportRecentTimestamp(right) - getReportRecentTimestamp(left);
    }

    if (sortKey === 'daily_views') {
      return toNumber(right.daily_views, 0) - toNumber(left.daily_views, 0) || getReportRecentTimestamp(right) - getReportRecentTimestamp(left);
    }

    if (sortKey === 'duration') {
      return toNumber(right.duration, 0) - toNumber(left.duration, 0) || getReportRecentTimestamp(right) - getReportRecentTimestamp(left);
    }

    return getReportRecentTimestamp(right) - getReportRecentTimestamp(left);
  });

  return sorted;
}

export function getContentCategoryTone(category: string): 'accent' | 'neutral' {
  return category === 'bad_cases' ? 'accent' : 'neutral';
}

export type ReportCategoryValue = ContentCategory | 'all_cases' | 'bad_cases' | 'task_live' | 'uncategorized';
