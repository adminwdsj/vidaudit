import type {
  ReportCollectionMetrics,
  ReportKindFilter,
  ReportListItem,
  ReportSortKey,
} from './report-types';
import { formatPlainTextSummary, parseLooseDate, toNumber } from './format';

export interface ReportDecisionTag {
  label: string;
  tone: 'neutral' | 'accent' | 'success' | 'warn';
}

export interface ReportCuratedGroup {
  key: string;
  title: string;
  description: string;
  items: ReportListItem[];
}

export interface ReportCompareCandidate {
  item: ReportListItem;
  reason: string;
}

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

function cleanTitle(value: unknown): string {
  return String(value || '').trim();
}

export function getReportTitle(item: ReportListItem): string {
  return cleanTitle(item.submitted_title) || cleanTitle(item.title_zh) || cleanTitle(item.title) || item.vid;
}

export function getReportSecondaryTitle(item: ReportListItem): string {
  const primary = getReportTitle(item);
  const candidates = [cleanTitle(item.title_zh), cleanTitle(item.title)].filter((title) => title && title !== primary);
  return candidates[0] || '';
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

export function getReportPlainSummary(item: ReportListItem): string {
  return formatPlainTextSummary(item.oneliner) || '暂无一句话结论。';
}

export function getReportRecentTimestamp(item: ReportListItem): number {
  return Math.max(
    parseLooseDate(item.report_generated_at),
    parseLooseDate(item.submitted_at),
    parseLooseDate(item.upload_date),
  );
}

export function hasReportRedlineRisk(item: ReportListItem): boolean {
  return Boolean(item.redline_has_risk) || String(item.redline_status || '').toLowerCase() === 'risk';
}

export function getReportRedlineSummary(item: ReportListItem): string {
  return String(item.redline_summary || '').trim();
}

export function getReportPrimaryDecision(item: ReportListItem): string {
  const score = getReportScoreValue(item);
  const issues = getReportIssueCount(item);
  const risk = String(item.risk_level || '').toLowerCase();
  const learning = String(item.learning_value || '').toLowerCase();

  if (score >= 8 && learning === 'high' && risk !== 'high') return '值得精读';
  if (issues >= 3 || risk === 'high') return '谨慎参考';
  if (learning === 'high') return '值得参考';
  return '可快速扫读';
}

export function getReportReadingPath(item: ReportListItem): string {
  const score = getReportScoreValue(item);
  const issues = getReportIssueCount(item);
  const learning = String(item.learning_value || '').toLowerCase();

  if (learning === 'high' && score >= 8) return '建议先看总评，再看七维拆解。';
  if (issues >= 3) return '建议先看总评，再重点看问题诊断。';
  if (item.content_kind === 'text') return '建议先看总评，再看结构和台词判断。';
  return '建议先看总评，再按目录精读正文。';
}

export function buildReportDecisionTags(item: ReportListItem): ReportDecisionTag[] {
  const tags: ReportDecisionTag[] = [];
  const score = getReportScoreValue(item);
  const issues = getReportIssueCount(item);
  const risk = String(item.risk_level || '').toLowerCase();
  const learning = String(item.learning_value || '').toLowerCase();
  const isText = item.content_kind === 'text';

  if (hasReportRedlineRisk(item)) {
    tags.push({ label: '疑似踩红线', tone: 'warn' });
  }

  if (learning === 'high') {
    tags.push({ label: '高学习价值', tone: 'success' });
  }

  if (score >= 8) {
    tags.push({ label: '适合先看', tone: 'accent' });
  } else if (score >= 6.5) {
    tags.push({ label: '值得拆解', tone: 'neutral' });
  }

  if (issues >= 3 || risk === 'high') {
    tags.push({ label: '谨慎参考', tone: 'warn' });
  } else if (issues === 0 && score >= 7.5) {
    tags.push({ label: '可直接借鉴', tone: 'accent' });
  }

  if (isText) {
    tags.push({ label: '文本样本', tone: 'neutral' });
  }

  return tags.slice(0, 3);
}

function uniqueByVid(items: ReportListItem[]): ReportListItem[] {
  const seen = new Set<string>();
  const result: ReportListItem[] = [];

  for (const item of items) {
    if (!item.vid || seen.has(item.vid)) continue;
    seen.add(item.vid);
    result.push(item);
  }

  return result;
}

function pickTopItems(items: ReportListItem[], predicate: (item: ReportListItem) => boolean, limit = 3): ReportListItem[] {
  return uniqueByVid(sortReportList(items.filter(predicate), 'score')).slice(0, limit);
}

function getReportCompareReason(base: ReportListItem, candidate: ReportListItem): string {
  if (candidate.content_kind === base.content_kind) {
    if (candidate.channel && base.channel && candidate.channel === base.channel) {
      return '同频道样本，更适合看同一账号在结构和回报上的差异。';
    }

    if (String(candidate.learning_value || '').toLowerCase() === 'high' && String(base.learning_value || '').toLowerCase() !== 'high') {
      return '同类型里学习价值更高，适合拿来做正反参照。';
    }

    return '同类型内容，适合横着看评分、问题数和一句话结论。';
  }

  if (candidate.content_kind === 'text') {
    return '这是文本样本，适合和当前案例对照结构、台词与信息组织。';
  }

  return '这是视频样本，适合和当前案例对照节奏、封面与回报设计。';
}

export function buildReportCompareCandidates(items: ReportListItem[], currentVid: string, limit = 2): ReportCompareCandidate[] {
  const current = items.find((item) => item.vid === currentVid);
  if (!current) return [];

  const currentKind = current.content_kind || 'video';
  const currentChannel = String(current.channel || '').trim();
  const currentScore = getReportScoreValue(current);

  const pool = uniqueByVid(items)
    .filter((item) => item.vid !== currentVid)
    .map((item) => {
      const sameKind = (item.content_kind || 'video') === currentKind;
      const sameChannel = Boolean(currentChannel) && item.channel === currentChannel;
      const scoreGap = Math.abs(getReportScoreValue(item) - currentScore);
      const issues = getReportIssueCount(item);
      const learningHigh = String(item.learning_value || '').toLowerCase() === 'high';
      const rank = [
        sameChannel ? 0 : 1,
        sameKind ? 0 : 1,
        learningHigh ? 0 : 1,
        scoreGap,
        -issues,
      ] as const;

      return { item, rank };
    })
    .sort((left, right) => {
      for (let index = 0; index < left.rank.length; index += 1) {
        const diff = left.rank[index] - right.rank[index];
        if (diff !== 0) return diff;
      }
      return getReportScoreValue(right.item) - getReportScoreValue(left.item);
    })
    .slice(0, limit);

  return pool.map(({ item }) => ({
    item,
    reason: getReportCompareReason(current, item),
  }));
}

export function buildCuratedReportGroups(items: ReportListItem[]): ReportCuratedGroup[] {
  const all = uniqueByVid(items);
  const gettingStarted = pickTopItems(
    all,
    (item) => item.content_kind !== 'text' && getReportScoreValue(item) >= 7 && String(item.risk_level || '').toLowerCase() !== 'high',
  );
  const worthLearning = pickTopItems(
    all,
    (item) => String(item.learning_value || '').toLowerCase() === 'high',
  );
  const cautionary = pickTopItems(
    all,
    (item) => getReportIssueCount(item) >= 3 || String(item.risk_level || '').toLowerCase() === 'high',
  );

  return [
    {
      key: 'getting-started',
      title: '推荐起手样本',
      description: '适合第一次进来先看，能快速感受到报告怎么用。',
      items: gettingStarted,
    },
    {
      key: 'worth-learning',
      title: '高学习价值',
      description: '更适合拆解方法、借结构，而不是只看热闹。',
      items: worthLearning,
    },
    {
      key: 'cautionary',
      title: '谨慎参考样本',
      description: '适合看问题和避坑，别直接照抄。',
      items: cautionary,
    },
  ].filter((group) => group.items.length > 0);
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
      item.submitted_title,
      item.channel,
      item.oneliner,
      item.audience,
      item.case_label,
      item.created_by,
      item.learning_value,
      item.redline_label,
      item.redline_summary,
      item.redline_status,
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

    const rightDate = getReportRecentTimestamp(right);
    const leftDate = getReportRecentTimestamp(left);
    if (rightDate !== leftDate) return rightDate - leftDate;
    return getReportScoreValue(right) - getReportScoreValue(left);
  });

  return sorted;
}
