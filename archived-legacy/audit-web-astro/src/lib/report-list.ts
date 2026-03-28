import type {
  ReportCollectionMetrics,
  ReportKindFilter,
  ReportListItem,
  ReportSortKey,
} from './report-types';
import { parseLooseDate, toNumber } from './format';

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
  return item.content_kind === 'text' ? '文本' : '视频';
}

export function buildReportCollectionMetrics(items: ReportListItem[]): ReportCollectionMetrics {
  return items.reduce<ReportCollectionMetrics>(
    (acc, item) => {
      acc.total += 1;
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
      highScoreCount: 0,
      flaggedCount: 0,
    },
  );
}

export function filterReportList(items: ReportListItem[], keyword: string, kindFilter: ReportKindFilter): ReportListItem[] {
  const query = keyword.trim().toLowerCase();

  return items.filter((item) => {
    if (kindFilter !== 'all' && (item.content_kind || 'video') !== kindFilter) {
      return false;
    }

    if (!query) return true;

    const haystack = [
      item.vid,
      item.title,
      item.title_zh,
      item.channel,
      item.oneliner,
      item.audience,
      item.case_label,
      item.created_by,
      item.learning_value,
    ]
      .filter(Boolean)
      .join(' ')
      .toLowerCase();

    return haystack.includes(query);
  });
}

export function sortReportList(items: ReportListItem[], sortKey: ReportSortKey): ReportListItem[] {
  const sorted = [...items];

  sorted.sort((left, right) => {
    if (sortKey === 'score') {
      return getReportScoreValue(right) - getReportScoreValue(left);
    }
    if (sortKey === 'views') {
      return toNumber(right.view_count, 0) - toNumber(left.view_count, 0);
    }
    if (sortKey === 'daily_views') {
      return toNumber(right.daily_views, 0) - toNumber(left.daily_views, 0);
    }
    if (sortKey === 'duration') {
      return toNumber(right.duration, 0) - toNumber(left.duration, 0);
    }

    const rightDate = parseLooseDate(right.submitted_at || right.upload_date);
    const leftDate = parseLooseDate(left.submitted_at || left.upload_date);
    return rightDate - leftDate;
  });

  return sorted;
}
