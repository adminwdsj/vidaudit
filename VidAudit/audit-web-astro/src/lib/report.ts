import fs from 'node:fs';
import path from 'node:path';
import { extractMarkdownHeadings } from './markdown';
import { findReportListItem, getReportAssetUrls, getReportsDir, loadReportList } from './manifest';
import { formatPlainTextSummary, toBoolean, toNullableNumber, toNumber } from './format';
import {
  buildReportCompareCandidates,
  buildReportDecisionTags,
  getReportIssueCount,
  getReportPlainSummary,
  getReportPrimaryDecision,
  getReportReadingPath,
} from './report-list';
import type {
  PipelineMetricsData,
  ReportDetailData,
  ReportDetailOverview,
  ReportMetaData,
  ReportReaderSection,
  ReportScoreDimensionCard,
  ReportSummaryData,
  StageResultEntry,
  StageResultKey,
} from './report-types';
import { STAGE_RESULT_KEYS } from './report-types';
import { REPORTS_BASE_PATH } from './runtime-config';

const STAGE_RESULT_LABELS: Record<StageResultKey, string> = {
  step_00_09_premise: '前提解剖',
  step_01_01_story: '编剧分析',
  step_01_02_data: '数据分析',
  step_01_03_cover: '封面分析',
  step_01_04_visual_precheck: '画面预评估',
  step_01_05_diagnosis: '诊断阶段',
  step_01_06_scoring: '评分阶段',
  step_03_01_distill: '主编顾问',
  step_03_05_grade_fix: '评级修正',
  step_03_07_highlight_calibration: '重播热点校准',
};

const REPORT_READER_SECTIONS: ReportReaderSection[] = [
  { id: 'detail-summary', label: '先看结论', note: '先判断这份报告值不值得继续读' },
  { id: 'detail-scores', label: '七维拆解', note: '综合评级、总分和七维证据表' },
  { id: 'detail-media-player', label: '视频字幕', note: '先点开视频，再带着字幕往下看' },
  { id: 'detail-article', label: '正文精读', note: '正文回到主阅读轨，按 H2 大模块顺着读' },
  { id: 'detail-media', label: '补充材料', note: '预测、对比、原始产物按需展开' },
];

const SCORE_DIMENSION_META = [
  { key: 'G1', sourceLabel: '钩子', label: '前奏吸附力', hint: '看开头钩子是不是够快、够准。' },
  { key: 'G2', sourceLabel: '秒懂', label: '认知门槛', hint: '看观众能不能快速看懂。' },
  { key: 'B1', sourceLabel: '内容回报', label: '内容回报力', hint: '看内容承诺有没有持续兑现。' },
  { key: 'L1', sourceLabel: '台词引导', label: '台词引导力', hint: '台词在关键节点有没有把观众领过去。旧报告未重跑时这里会先显示为空。' },
  { key: 'R1', sourceLabel: '节奏', label: '节奏控制力', hint: '看回报分布是否合理、安静段有没有有效回收。' },
  { key: 'M1', sourceLabel: '沉浸', label: '沉浸拉力', hint: '全片有没有核心驱动力让观众停不下来。' },
  { key: 'M2', sourceLabel: '传播', label: '社交弹药', hint: '看有没有想转发、想复述的点。' },
] as const;

function readJsonFile<T>(filePath: string, fallback: T): T {
  if (!fs.existsSync(filePath)) return fallback;
  try {
    return JSON.parse(fs.readFileSync(filePath, 'utf-8')) as T;
  } catch {
    return fallback;
  }
}

function readTextFile(filePath: string): string {
  if (!fs.existsSync(filePath)) return '';
  try {
    return fs.readFileSync(filePath, 'utf-8');
  } catch {
    return '';
  }
}

function createReportFilePath(vid: string, suffix: string): string {
  return path.join(getReportsDir(), `${vid}.${suffix}`);
}

function isUsableSubtitleText(text: string, minChars = 40, minTimestampHits = 1): boolean {
  const normalized = String(text || '').trim();
  if (normalized.length < minChars) return false;
  const lowered = normalized.toLowerCase();
  const invalidMarkers = ['<chinese>', '</chinese>', 'think>', '<think', '</think>'];
  if (invalidMarkers.some((marker) => lowered.includes(marker))) return false;
  const timestampHits = normalized.split(/\r?\n/).filter((line) => /^\s*\[\d{1,2}:\d{2}(?::\d{2})?\]\s+/.test(line)).length;
  return timestampHits >= minTimestampHits;
}

const ENGLISH_STOPWORDS = new Set([
  'about', 'after', 'again', 'all', 'also', 'and', 'are', 'because', 'been', 'but', 'can',
  "can't", 'could', 'did', "didn't", 'does', 'doing', "don't", 'down', 'for', 'from', 'get', 'gonna', 'going',
  'got', 'had', 'has', 'have', 'here', 'hey', 'him', 'his', 'how', 'i', "i'm", 'in', 'into', 'is', 'it', "it's", 'just', 'know', 'let', 'like',
  'look', 'make', 'me', 'my', 'need', 'no', 'not', 'now', 'of', 'off', 'okay', 'on', 'one', 'or', 'out', 'over', 'right', 'said',
  'see', 'she', 'so', 'some', 'stuff', 'that', "that's", 'the', 'their', 'them', 'then', 'there', 'they', 'this',
  'those', 'thing', 'time', 'to', 'too', 'up', 'want', 'was', 'way', 'we', 'well', 'were', 'what', 'when', 'where', 'who',
  'why', 'will', 'with', 'would', 'yeah', 'you', "you're", 'your',
]);

const NON_ENGLISH_LATIN_STOPWORDS = new Set([
  'que', 'não', 'nao', 'para', 'por', 'com', 'uma', 'mais', 'muito', 'como', 'isso',
  'este', 'esta', 'está', 'estao', 'estão', 'porque', 'você', 'voce', 'eles', 'elas',
  'cuando', 'pero', 'usted', 'de', 'del', 'el', 'la', 'los', 'las', 'una', 'es',
  'se', 'si', 'lo', 'te', 'mi', 'tu', 'yo', 'nos', 'avec', 'dans',
  'pour', 'pas', 'plus', 'mais', 'vous', 'est', 'les', 'des', 'une', 'und', 'ich',
  'nicht', 'mit', 'die', 'der', 'das', 'ein', 'eine', 'ist', 'auf', 'zu', 'den', 'dem',
]);

function languageCodeIsEnglish(value: unknown): boolean {
  const lang = String(value || '').trim().toLowerCase().replace(/_/g, '-');
  return lang === 'en' || lang.startsWith('en-');
}

function defaultSubtitleSourceEnglishState(vid: string): boolean | null {
  const payload = readJsonFile<Record<string, unknown>>(createReportFilePath(vid, 'default-only.source.json'), {});
  const rawLanguage = String(payload.language || payload.requested_language || '').trim();
  if (!rawLanguage) return null;
  return languageCodeIsEnglish(rawLanguage);
}

function defaultSubtitleIsEnglish(vid: string, sourceText: string): boolean {
  const sourceState = defaultSubtitleSourceEnglishState(vid);
  if (sourceState !== null) return sourceState;
  return looksLikeEnglishSubtitle(sourceText);
}

function looksLikeEnglishSubtitle(text: string): boolean {
  const body = String(text || '')
    .replace(/\[\d{1,2}:\d{2}(?::\d{2})?\]/g, ' ')
    .replace(/\[[a-zA-Z ]{1,24}\]/g, ' ')
    .trim();
  if (!body) return false;
  const chineseChars = Array.from(body).filter((char) => /[\u4e00-\u9fff]/.test(char)).length;
  if (chineseChars / Math.max(1, body.replace(/\s/g, '').length) > 0.3) return false;

  const tokens = body.toLowerCase().match(/[a-z]+(?:'[a-z]+)?/g) || [];
  if (!tokens.length) return false;
  const alphaChars = Array.from(body).filter((char) => /\p{L}/u.test(char));
  const asciiAlpha = alphaChars.filter((char) => /^[a-z]$/i.test(char)).length;
  const asciiRatio = asciiAlpha / Math.max(1, alphaChars.length);
  if (asciiRatio < 0.82) return false;

  const englishHits = tokens.filter((token) => ENGLISH_STOPWORDS.has(token)).length;
  const nonEnglishHits = tokens.filter((token) => NON_ENGLISH_LATIN_STOPWORDS.has(token)).length;
  if (nonEnglishHits >= 2 && nonEnglishHits >= englishHits) return false;
  if (tokens.length <= 6) return asciiRatio >= 0.9 && (englishHits >= 1 || nonEnglishHits === 0);
  if (englishHits >= Math.max(1, Math.floor(tokens.length * 0.08))) return true;
  return asciiRatio >= 0.94 && nonEnglishHits === 0;
}

function normalizeMeta(data: ReportMetaData): ReportMetaData {
  return {
    ...data,
    duration: toNumber(data.duration ?? data.duration_sec, 0) || undefined,
    duration_sec: toNumber(data.duration_sec ?? data.duration, 0) || undefined,
    view_count: toNumber(data.view_count, 0) || undefined,
    like_count: toNumber(data.like_count, 0) || undefined,
    comment_count: toNumber(data.comment_count, 0) || undefined,
    text_length: toNumber(data.text_length, 0) || undefined,
  };
}

function normalizeSummary(data: ReportSummaryData): ReportSummaryData {
  return {
    ...data,
    improvement_count: toNumber(data.improvement_count, 0) || undefined,
    weighted: toNullableNumber(data.weighted),
    d2: toNullableNumber(data.d2),
    d3: toNullableNumber(data.d3),
    d6: toNullableNumber(data.d6),
    total_sec: toNullableNumber(data.total_sec),
    text_length: toNullableNumber(data.text_length),
    predictions: (data.predictions && typeof data.predictions === 'object') ? data.predictions : undefined,
    audit_mode: typeof (data.audit_mode ?? data.grade_fix_mode ?? data.step3_5_mode) === 'string'
      ? String(data.audit_mode ?? data.grade_fix_mode ?? data.step3_5_mode)
      : undefined,
    audit_label: typeof (data.audit_label ?? data.grade_fix_label ?? data.step3_5_label) === 'string'
      ? String(data.audit_label ?? data.grade_fix_label ?? data.step3_5_label)
      : undefined,
    audit_changed: toBoolean(data.audit_changed ?? data.grade_fix_changed ?? data.step3_5_changed),
    highlight_cal_supplemented: toBoolean(data.highlight_cal_supplemented ?? data.highlight_calibration_supplemented ?? data.step3_7_supplemented),
    distill_include_scoring: toBoolean(data.distill_include_scoring ?? data.step3_include_ops),
    distill_scoring_mode: typeof (data.distill_scoring_mode ?? data.step3_ops_mode) === 'string'
      ? String(data.distill_scoring_mode ?? data.step3_ops_mode)
      : undefined,
    step3_5_changed: toBoolean(data.step3_5_changed ?? data.audit_changed ?? data.grade_fix_changed),
    step3_7_supplemented: toBoolean(data.step3_7_supplemented ?? data.highlight_cal_supplemented ?? data.highlight_calibration_supplemented),
    step3_include_ops: toBoolean(data.step3_include_ops ?? data.distill_include_scoring),
    step3_ops_mode: typeof (data.step3_ops_mode ?? data.distill_scoring_mode) === 'string'
      ? String(data.step3_ops_mode ?? data.distill_scoring_mode)
      : undefined,
  };
}

function getReportAudienceText(data: ReportDetailData): string {
  const audience = data.summary.audience || data.entry.audience || '';
  if (audience && audience !== '—') return String(audience);
  return data.entry.content_kind === 'text' ? '更适合看文本结构、表达节奏和台词组织的人。' : '更适合拿来做视频结构、节奏和回报设计复盘的人。';
}

function getDetailRecommendationText(data: ReportDetailData): string {
  const primary = getReportPrimaryDecision(data.entry);
  const issues = getReportIssueCount(data.entry);
  const learning = String(data.entry.learning_value || data.summary.learning_value || '').toLowerCase();

  if (primary === '值得精读') return '这份报告适合认真读完，优先看总评、七维拆解和正文里的可复用判断。';
  if (issues >= 3) return '这份报告更适合当反例或避坑样本，不建议只看分数就直接照抄。';
  if (learning === 'high') return '这份报告更适合拿来拆方法和结构，而不是只看表面题材。';
  return '这份报告适合先快速扫读，再决定要不要深读全文。';
}

function buildVideoUrl(vid: string): string {
  const id = String(vid || '').trim();
  return id ? `https://www.youtube.com/watch?v=${id}` : '';
}

function buildChannelUrl(channelName: string): string {
  const name = String(channelName || '').trim();
  if (!name) return '';
  return `https://www.youtube.com/results?search_query=${encodeURIComponent(name)}`;
}

function buildChannelAvatarUrl(channelName: string): string {
  const name = String(channelName || '').trim();
  if (!name) return '';
  return `https://ui-avatars.com/api/?name=${encodeURIComponent(name)}&background=F1E7D6&color=3B2E22&size=96&bold=true&format=png`;
}

function parseOverviewScoreRows(reportMarkdown: string): Map<string, { score: number | null; evidence: string; comment: string }> {
  const rows = new Map<string, { score: number | null; evidence: string; comment: string }>();
  const match = reportMarkdown.match(/##\s*总评总览[\s\S]*?\n\|\s*维度\s*\|\s*分数\s*\|\s*证据\/内容\s*\|\s*点评\s*\|([\s\S]*?)(?:\n---\s*\n|\n##\s|$)/);
  const tableBody = match?.[1] || '';
  const lines = tableBody.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);

  for (const line of lines) {
    if (!line.startsWith('|')) continue;
    const cells = line
      .split('|')
      .map((cell) => cell.trim())
      .filter(Boolean);
    if (cells.length < 4) continue;
    if (cells[0] === '------' || cells[0] === '维度') continue;

    rows.set(cells[0], {
      score: Number.isFinite(Number(cells[1])) ? Number(cells[1]) : null,
      evidence: cells[2] || '',
      comment: cells[3] || '',
    });
  }

  return rows;
}

function getScoreTone(value: number | null): { tone: ReportScoreDimensionCard['tone']; toneLabel: string } {
  if (typeof value !== 'number' || Number.isNaN(value)) {
    return { tone: 'unknown', toneLabel: '待补齐' };
  }
  if (value >= 8) return { tone: 'strong', toneLabel: '强项' };
  if (value >= 6) return { tone: 'steady', toneLabel: '中位' };
  return { tone: 'weak', toneLabel: '短板' };
}

function buildScoreDimensionCards(data: ReportDetailData): ReportScoreDimensionCard[] {
  const scoreBreakdown: Partial<Record<ReportScoreDimensionCard['key'], number>> = data.summary.scores ?? {};
  const overviewRows = parseOverviewScoreRows(data.reportMarkdown);

  return SCORE_DIMENSION_META.map((item) => {
    const rawValue = scoreBreakdown[item.key];
    const value: number | null = typeof rawValue === 'number' ? rawValue : null;
    const overviewRow = overviewRows.get(item.sourceLabel);
    const evidence = overviewRow?.evidence || '';
    const comment = overviewRow?.comment || '';
    const progress = typeof value === 'number' ? Math.max(0, Math.min(100, Math.round((value / 10) * 100))) : 0;
    const { tone, toneLabel } = getScoreTone(value);
    const reason = comment || item.hint;

    return {
      key: item.key,
      label: item.label,
      value,
      progress,
      tone,
      toneLabel,
      evidence,
      comment,
      reason,
      hint: item.hint,
    };
  });
}

export function buildDetailQuickSummary(data: ReportDetailData) {
  const summaryText = formatPlainTextSummary(data.summary.oneliner || data.entry.oneliner) || '这份报告还没有整理出一句话总结。';
  const issueCount = getReportIssueCount(data.entry);
  const tags = buildReportDecisionTags(data.entry);
  const compareCandidates = buildReportCompareCandidates(loadReportList(), data.entry.vid, 2);

  return {
    summaryText,
    primaryDecision: getReportPrimaryDecision(data.entry),
    recommendation: getDetailRecommendationText(data),
    readingPath: getReportReadingPath(data.entry),
    audience: getReportAudienceText(data),
    issueFocus: issueCount > 0 ? `当前识别到 ${issueCount} 个重点问题，建议优先看总评与问题诊断。` : '当前没有明显硬伤，更适合把重点放在可借鉴结构和节奏上。',
    tags,
    compareCandidates,
  };
}

export function loadReportStaticPaths() {
  const files = fs.existsSync(getReportsDir()) ? fs.readdirSync(getReportsDir()) : [];
  const vids = new Set<string>();

  files.forEach((file) => {
    const matched = /^(.+)\.report\.md$/.exec(file);
    if (matched?.[1]) vids.add(matched[1]);
  });

  return Array.from(vids).map((vid) => ({ params: { vid } }));
}

export function loadReportMeta(vid: string): ReportMetaData {
  return normalizeMeta(readJsonFile<ReportMetaData>(createReportFilePath(vid, 'meta.json'), {}));
}

export function loadReportSummary(vid: string): ReportSummaryData {
  return normalizeSummary(readJsonFile<ReportSummaryData>(createReportFilePath(vid, 'report_summary.json'), {}));
}

export function loadReportMarkdown(vid: string): string {
  return readTextFile(createReportFilePath(vid, 'report.md'));
}

export function loadSubtitleText(vid: string, language: 'zh' | 'en'): string {
  const direct = readTextFile(createReportFilePath(vid, `${language}.txt`));
  if (language === 'zh') {
    return isUsableSubtitleText(direct, 40, 1) ? direct : '';
  }
  return direct;
}

export function loadSourceSubtitleText(vid: string): string {
  const source = readTextFile(createReportFilePath(vid, 'default-only.txt'));
  if (isUsableSubtitleText(source, 80, 3) && defaultSubtitleIsEnglish(vid, source)) return source;
  return loadSubtitleText(vid, 'en');
}

export function loadPipelineMetrics(vid: string): PipelineMetricsData | null {
  return readJsonFile<PipelineMetricsData | null>(createReportFilePath(vid, 'pipeline_metrics.json'), null);
}

export function loadTranslationMetrics(vid: string): Record<string, unknown> | null {
  return readJsonFile<Record<string, unknown> | null>(createReportFilePath(vid, 'translation_metrics.json'), null);
}

export function loadAlertMetrics(vid: string): Record<string, unknown> | null {
  return readJsonFile<Record<string, unknown> | null>(createReportFilePath(vid, 'alert.json'), null);
}

export function loadStageResults(vid: string): Partial<Record<StageResultKey, string>> {
  return Object.fromEntries(
    STAGE_RESULT_KEYS.map((key) => [key, readTextFile(createReportFilePath(vid, `${key.replaceAll('_', '-')}.md`))]),
  ) as Partial<Record<StageResultKey, string>>;
}

export function buildStageResultEntries(
  vid: string,
  stageResults: Partial<Record<StageResultKey, string>>,
  pipelineMetrics: PipelineMetricsData | null = null,
): StageResultEntry[] {
  const assetUrls = getReportAssetUrls(vid);
  const stageMetrics = pipelineMetrics?.stages || {};

  return STAGE_RESULT_KEYS.map((key) => {
    const metric = stageMetrics[key];
    return {
      key,
      label: STAGE_RESULT_LABELS[key],
      markdown: stageResults[key] || '',
      available: Boolean(stageResults[key]?.trim()),
      url: assetUrls.stageResults[key] || '',
      usedModel: metric?.used_model,
      usedEndpoint: metric?.used_endpoint,
      candidateIndex: typeof metric?.candidate_index === 'number' ? metric.candidate_index : undefined,
    };
  });
}

export function loadReportDetail(vid: string): ReportDetailData | null {
  const entry = findReportListItem(vid) ?? { vid };
  const reportMarkdown = loadReportMarkdown(vid);

  if (!reportMarkdown.trim()) return null;

  const stageResults = loadStageResults(vid);
  const pipelineMetrics = loadPipelineMetrics(vid);
  const meta = loadReportMeta(vid);
  const summary = loadReportSummary(vid);
  const subtitleZh = loadSubtitleText(vid, 'zh');
  const subtitleEn = loadSourceSubtitleText(vid);
  const translationMetrics = loadTranslationMetrics(vid);
  const alert = loadAlertMetrics(vid);
  const assetUrls = getReportAssetUrls(vid);
  const sourceSubtitle = readTextFile(createReportFilePath(vid, 'default-only.txt'));
  if (isUsableSubtitleText(sourceSubtitle, 80, 3) && defaultSubtitleIsEnglish(vid, sourceSubtitle)) {
    assetUrls.enSubtitle = `${REPORTS_BASE_PATH}/${vid}.default-only.txt`;
  }
  const headings = extractMarkdownHeadings(reportMarkdown);

  const baseData: ReportDetailData = {
    entry,
    meta,
    summary,
    reportMarkdown,
    subtitleZh,
    subtitleEn,
    pipelineMetrics,
    translationMetrics,
    alert,
    stageResults,
    stageResultEntries: buildStageResultEntries(vid, stageResults, pipelineMetrics),
    assetUrls,
    headings,
    readerSections: REPORT_READER_SECTIONS,
    scoreDimensionCards: [],
  };

  return {
    ...baseData,
    scoreDimensionCards: buildScoreDimensionCards(baseData),
  };
}

export function countAvailableStageResults(stageResults: Partial<Record<StageResultKey, string>>): number {
  return Object.values(stageResults).filter((value) => Boolean(value && value.trim())).length;
}

export function formatReportTitle(data: ReportDetailData): string {
  return (
    data.summary.title_zh ||
    data.meta.title_zh ||
    data.entry.title_zh ||
    data.meta.title ||
    data.entry.title ||
    data.entry.vid
  );
}

export function formatReportSubtitle(data: ReportDetailData): string {
  const english = data.meta.title || data.entry.title || '';
  const chinese = data.summary.title_zh || data.meta.title_zh || data.entry.title_zh || '';
  if (!english || !chinese || english === chinese) return '';
  return english;
}

export function formatReportDescription(data: ReportDetailData): string {
  return data.summary.oneliner || data.entry.oneliner || 'AI 剧本审计报告详情';
}

export function getPrimaryScore(data: ReportDetailData): string {
  return data.summary.score || data.entry.score || '—';
}

export function buildReportDetailOverview(data: ReportDetailData): ReportDetailOverview {
  const channelName = data.meta.channel || data.entry.channel || '未知频道';
  return {
    title: formatReportTitle(data),
    subtitle: formatReportSubtitle(data),
    description: formatReportDescription(data),
    score: getPrimaryScore(data),
    coverGrade: data.summary.cover_grade || data.entry.cover_grade || '—',
    audience: data.summary.audience || data.entry.audience || '—',
    duration: data.meta.duration || data.entry.duration || 0,
    viewCount: data.meta.view_count || data.entry.view_count || 0,
    totalSec: data.summary.total_sec ?? data.pipelineMetrics?.total_sec ?? null,
    issueCount: data.summary.improvement_count ?? data.entry.report_improvement_count ?? data.entry.issues ?? 0,
    stageResultCount: countAvailableStageResults(data.stageResults),
    confidence: data.summary.confidence || data.entry.confidence || '—',
    riskLevel: String(data.entry.risk_level || 'low'),
    learningValue: String(data.entry.learning_value || 'medium'),
    architecture: data.summary.architecture || 'triangle_v2',
    hasSubtitles: Boolean(data.entry.has_subs) || Boolean(data.assetUrls.zhSubtitle),
    hasHotspotSupplement: data.reportMarkdown.includes('重播热点校准补充'),
    videoUrl: buildVideoUrl(data.entry.vid),
    channelUrl: buildChannelUrl(channelName),
    channelName,
    channelAvatarUrl: buildChannelAvatarUrl(channelName),
  };
}
