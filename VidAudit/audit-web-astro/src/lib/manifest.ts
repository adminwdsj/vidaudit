import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import type { ReportAssetUrls, ReportListItem } from './report-types';
import { buildReportAssetUrls } from './report-paths';
import { toBoolean, toNullableNumber, toNumber } from './format';

const workspaceRoot = path.resolve(process.cwd(), '..');
const defaultReportsDir = path.join(workspaceRoot, 'audit-web-astro', 'public', 'reports');

function readEnvValueFromFile(filePath: string, name: string): string {
  try {
    if (!fs.existsSync(filePath)) return '';
    const lines = fs.readFileSync(filePath, 'utf-8').split(/\r?\n/);
    for (const rawLine of lines) {
      const line = rawLine.trim();
      if (!line || line.startsWith('#') || !line.includes('=')) continue;
      const [rawKey, ...rawValueParts] = line.split('=');
      if (rawKey.trim() !== name) continue;
      return rawValueParts.join('=').trim().replace(/^['\"]|['\"]$/g, '');
    }
  } catch {
    return '';
  }
  return '';
}

function loadEnvValue(name: string): string {
  const direct = String(process.env[name] || '').trim();
  if (direct) return direct;

  const candidates = [
    path.join(workspaceRoot, '.env'),
    String(process.env.VIDAUDIT_ENV_FILE || '').trim(),
    path.join(os.homedir(), 'srv/vidaudit/etc/.env'),
  ].filter(Boolean);

  for (const filePath of candidates) {
    const value = readEnvValueFromFile(filePath, name);
    if (value) return value;
  }
  return '';
}

function resolvePathValue(raw: string, fallback: string): string {
  if (!raw) return fallback;
  const expanded = raw.startsWith('~/') ? path.join(os.homedir(), raw.slice(2)) : raw;
  return path.isAbsolute(expanded) ? expanded : path.resolve(workspaceRoot, expanded);
}

function resolveReportsDir(): string {
  const configured = loadEnvValue('REPORTS_DIR') || loadEnvValue('AUDIT_REPORTS_DIR');
  return resolvePathValue(configured, defaultReportsDir);
}

const reportsDir = resolveReportsDir();
const manifestPath = path.join(reportsDir, 'manifest.json');

export interface ReportsManifest {
  generated_at?: string;
  videos: ReportListItem[];
}

function readJsonFile<T>(filePath: string, fallback: T): T {
  try {
    if (!fs.existsSync(filePath)) return fallback;
    return JSON.parse(fs.readFileSync(filePath, 'utf-8')) as T;
  } catch {
    return fallback;
  }
}

function normalizeItem(input: Record<string, unknown>): ReportListItem {
  return {
    ...input,
    vid: String(input.vid ?? '').trim(),
    title: typeof input.title === 'string' ? input.title : undefined,
    title_zh: typeof input.title_zh === 'string' ? input.title_zh : undefined,
    submitted_title: typeof input.submitted_title === 'string' ? input.submitted_title : undefined,
    channel: typeof input.channel === 'string' ? input.channel : undefined,
    duration: toNumber(input.duration, 0) || undefined,
    view_count: toNumber(input.view_count, 0) || undefined,
    like_count: toNumber(input.like_count, 0) || undefined,
    comment_count: toNumber(input.comment_count, 0) || undefined,
    upload_date: typeof input.upload_date === 'string' ? input.upload_date : undefined,
    daily_views: toNumber(input.daily_views, 0) || undefined,
    score: typeof input.score === 'string' ? input.score : undefined,
    weighted: toNullableNumber(input.weighted),
    audience: typeof input.audience === 'string' ? input.audience : undefined,
    report_improvement_count: toNumber(input.report_improvement_count, 0) || undefined,
    audit_issue_count: toNumber(input.audit_issue_count, 0) || undefined,
    issues: toNumber(input.issues, 0) || undefined,
    confidence: typeof input.confidence === 'string' ? input.confidence : undefined,
    oneliner: typeof input.oneliner === 'string' ? input.oneliner : undefined,
    cover_model: typeof input.cover_model === 'string' ? input.cover_model : undefined,
    cover_grade: typeof input.cover_grade === 'string' ? input.cover_grade : undefined,
    has_subs: toBoolean(input.has_subs),
    report_schema_version: typeof input.report_schema_version === 'string' ? input.report_schema_version : undefined,
    content_kind: typeof input.content_kind === 'string' ? input.content_kind : undefined,
    task_kind: typeof input.task_kind === 'string' ? input.task_kind : undefined,
    visibility: typeof input.visibility === 'string' ? input.visibility : undefined,
    created_by: typeof input.created_by === 'string' ? input.created_by : undefined,
    submitted_at: typeof input.submitted_at === 'string' ? input.submitted_at : undefined,
    report_generated_at: typeof input.report_generated_at === 'string' ? input.report_generated_at : undefined,
    source_type: typeof input.source_type === 'string' ? input.source_type : undefined,
    text_length: toNumber(input.text_length, 0) || undefined,
    case_label: typeof input.case_label === 'string' ? input.case_label : undefined,
    score_numeric: toNullableNumber(input.score_numeric),
    risk_level: typeof input.risk_level === 'string' ? input.risk_level : undefined,
    learning_value: typeof input.learning_value === 'string' ? input.learning_value : undefined,
    audit_verdict_label: typeof input.audit_verdict_label === 'string' ? input.audit_verdict_label : undefined,
  };
}

function hasReportMarkdown(vid: string): boolean {
  return Boolean(vid) && fs.existsSync(path.join(reportsDir, `${vid}.report.md`));
}

function readManifestFile(): ReportsManifest {
  const raw = readJsonFile<{ generated_at?: string; videos?: unknown } | unknown[]>(manifestPath, { videos: [] });
  const videos: unknown[] = Array.isArray((raw as ReportsManifest).videos)
    ? (raw as ReportsManifest).videos
    : Array.isArray(raw)
      ? raw
      : [];

  return {
    generated_at: !Array.isArray(raw) ? raw.generated_at : undefined,
    videos: videos
      .filter((item): item is Record<string, unknown> => Boolean(item) && typeof item === 'object')
      .map((item) => normalizeItem(item))
      .filter((item) => hasReportMarkdown(item.vid)),
  };
}

export function getReportsDir(): string {
  return reportsDir;
}

export function loadManifest(): ReportsManifest {
  return readManifestFile();
}

export function loadReportList(): ReportListItem[] {
  return readManifestFile().videos;
}

export function findReportListItem(vid: string): ReportListItem | undefined {
  return loadReportList().find((item) => item.vid === vid);
}

export function getReportAssetUrls(vid: string): ReportAssetUrls {
  return buildReportAssetUrls(vid);
}
