export const STAGE_RESULT_KEYS = [
  'step_00_09_premise',
  'step_01_01_story',
  'step_01_02_data',
  'step_01_03_cover',
  'step_01_04_visual_precheck',
  'step_01_05_diagnosis',
  'step_01_06_scoring',
  'step_03_01_distill',
  'step_03_05_grade_fix',
  'step_03_07_highlight_calibration',
] as const;

export type StageResultKey = (typeof STAGE_RESULT_KEYS)[number];
export type ReportSortKey = 'recent' | 'score' | 'views' | 'daily_views' | 'duration';
export type ReportKindFilter = 'all' | 'task' | 'report' | 'video' | 'text';
export type ReportViewMode = 'rows' | 'cards';
export type RiskLevel = 'low' | 'medium' | 'high' | string;
export type ContentCategory =
  | 'games'
  | 'kids'
  | 'story'
  | 'challenge'
  | 'education'
  | 'entertainment'
  | 'performance'
  | 'uncategorized';
export type TargetAgeBand = '3-6' | '6-10' | '10-14' | '14+' | 'unknown';
export type ClassificationSource = 'rule' | 'manual' | 'unknown';

export interface MarkdownHeading {
  depth: number;
  text: string;
  id: string;
  line: number;
}

export interface TimelineMarker {
  id: string;
  startSec: number;
  endSec: number;
  label: string;
  detail: string;
  intensity: number;
  kind: 'highlight' | 'warning' | 'neutral';
  source: 'report' | 'supplement';
}

export interface SubtitleCue {
  index: number;
  startSec: number;
  endSec: number;
  timecode: string;
  text: string;
}

export interface ReportCollectionMetrics {
  total: number;
  videoCount: number;
  textCount: number;
  taskCount: number;
  reportCount: number;
  highScoreCount: number;
  flaggedCount: number;
}

export interface ReportListItem {
  vid: string;
  entry_kind?: 'report' | 'task';
  title?: string;
  title_zh?: string;
  channel?: string;
  duration?: number;
  view_count?: number;
  like_count?: number;
  comment_count?: number;
  upload_date?: string;
  daily_views?: number;
  score?: string;
  weighted?: number | null;
  audience?: string;
  report_improvement_count?: number;
  audit_issue_count?: number;
  issues?: number;
  confidence?: string | null;
  oneliner?: string;
  cover_model?: string;
  cover_grade?: string;
  has_subs?: boolean;
  report_schema_version?: string;
  content_kind?: string;
  task_kind?: string;
  visibility?: string;
  created_by?: string;
  submitted_at?: string;
  source_type?: string;
  text_length?: number;
  case_label?: string;
  score_numeric?: number | null;
  risk_level?: RiskLevel;
  learning_value?: string;
  audit_verdict_label?: string;
  content_category?: ContentCategory;
  content_subcategory?: string;
  target_age_band?: TargetAgeBand;
  classification_source?: ClassificationSource;
  task_id?: string;
  task_status?: TaskRecord['status'];
  task_stage?: string;
  task_progress?: number;
  task_error?: string;
  task_updated_at?: string;
  task_created_at?: string;
  task_finished_at?: string | null;
  report_ready?: boolean;
  [key: string]: unknown;
}

export interface HeatmapPoint {
  start_time: number;
  end_time: number;
  value: number;
}

export interface ReportMetaData {
  vid?: string;
  title?: string;
  title_zh?: string;
  channel?: string;
  duration?: number;
  duration_sec?: number;
  view_count?: number;
  like_count?: number;
  comment_count?: number;
  upload_date?: string;
  source_type?: string;
  uploaded_at?: string;
  text_length?: number;
  content_kind?: string;
  task_kind?: string;
  visibility?: string;
  created_by?: string;
  submitted_at?: string;
  heatmap?: HeatmapPoint[];
  [key: string]: unknown;
}

export interface AuditVerdict {
  verdict?: string;
  issues?: unknown[];
  [key: string]: unknown;
}

export interface ScoreBreakdown {
  G1?: number;
  G2?: number;
  B1?: number;
  R1?: number;
  M1?: number;
  M2?: number;
  final_score?: number;
  weighted?: number;
  d2?: number;
  d3?: number;
  d6?: number;
  grade?: string;
  [key: string]: unknown;
}

export interface PredictionSummary {
  channel_rank?: string;
  completion?: string;
  replay?: string;
  bottom_reason?: string;
}

export interface ReportSummaryData {
  report_schema_version?: string;
  vid?: string;
  generated_at?: string;
  score?: string;
  audience?: string;
  title_zh?: string;
  confidence?: string | null;
  improvement_count?: number;
  oneliner?: string;
  cover_grade?: string;
  cover_model?: string;
  audit_verdict?: AuditVerdict;
  pipeline_models?: Record<string, unknown>;
  pipeline_used_models?: Record<string, unknown>;
  scores?: ScoreBreakdown;
  weighted?: number | null;
  d2?: number | null;
  d3?: number | null;
  d6?: number | null;
  final_score_v7?: number | null;
  grade_v7?: string;
  predictions?: PredictionSummary;
  architecture?: string;
  total_sec?: number | null;
  content_kind?: string;
  task_kind?: string;
  visibility?: string;
  created_by?: string;
  submitted_at?: string;
  source_type?: string;
  text_length?: number | null;
  audit_mode?: string;
  audit_label?: string;
  audit_changed?: boolean;
  highlight_cal_supplemented?: boolean;
  distill_include_scoring?: boolean;
  distill_scoring_mode?: string;
  step3_5_mode?: string;
  step3_5_label?: string;
  step3_5_changed?: boolean;
  step3_7_supplemented?: boolean;
  step3_include_ops?: boolean;
  step3_ops_mode?: string;
  [key: string]: unknown;
}

export interface PipelineStageMetric {
  sec?: number;
  tokens?: number;
  used_model?: string;
  used_endpoint?: string;
  used_base_url?: string;
  candidate_index?: number;
  [key: string]: unknown;
}

export interface PipelineMetricsData {
  vid?: string;
  generated_at?: string;
  total_sec?: number;
  stages?: Record<string, PipelineStageMetric>;
  [key: string]: unknown;
}

export interface ReportAssetUrls {
  manifest: string;
  reportMarkdown: string;
  metaJson: string;
  summaryJson: string;
  pipelineMetricsJson: string;
  translationMetricsJson: string;
  alertJson: string;
  zhSubtitle: string;
  enSubtitle: string;
  sceneText: string;
  stageResults: Partial<Record<StageResultKey, string>>;
}

export interface StageResultEntry {
  key: StageResultKey;
  label: string;
  markdown: string;
  available: boolean;
  url: string;
  usedModel?: string;
  usedEndpoint?: string;
  candidateIndex?: number;
}

export interface ReportDetailOverview {
  title: string;
  subtitle: string;
  description: string;
  score: string;
  coverGrade: string;
  audience: string;
  duration: number;
  viewCount: number;
  totalSec: number | null;
  issueCount: number;
  stageResultCount: number;
  confidence: string;
  riskLevel: string;
  learningValue: string;
  architecture: string;
  hasSubtitles: boolean;
  hasHotspotSupplement: boolean;
}

export interface ReportDetailData {
  entry: ReportListItem;
  meta: ReportMetaData;
  summary: ReportSummaryData;
  reportMarkdown: string;
  subtitleZh: string;
  subtitleEn: string;
  pipelineMetrics: PipelineMetricsData | null;
  translationMetrics: Record<string, unknown> | null;
  alert: Record<string, unknown> | null;
  stageResults: Partial<Record<StageResultKey, string>>;
  stageResultEntries: StageResultEntry[];
  assetUrls: ReportAssetUrls;
  headings: MarkdownHeading[];
}

export interface TaskArtifactSummary {
  available: boolean;
  pipeline_metrics: Record<string, unknown> | null;
  translation_metrics: Record<string, unknown> | null;
  alert: Record<string, unknown> | null;
}

export interface TaskRecord {
  task_id: string;
  vid: string;
  type: string;
  title: string;
  status: 'queued' | 'running' | 'completed' | 'failed' | string;
  progress: number;
  stage: string;
  error: string;
  line?: string;
  last_line?: string;
  can_retry_sync?: boolean;
  error_code?: string;
  content_kind?: string;
  task_kind?: string;
  visibility?: string;
  created_at?: string;
  started_at?: string | null;
  finished_at?: string | null;
  logs?: string[];
  source_type?: string;
  source_url?: string;
  updated_at?: string;
  artifact_summary?: TaskArtifactSummary;
  [key: string]: unknown;
}

export interface TaskSnapshotEvent {
  type: 'snapshot';
  tasks: TaskRecord[];
  ts: number;
}

export interface TaskDeltaEvent {
  task_id: string;
  vid: string;
  type: string;
  title: string;
  status: string;
  progress: number;
  stage: string;
  line: string;
  error: string;
  can_retry_sync?: boolean;
  error_code?: string;
  ts: number;
}

export type TaskSseMessage = TaskSnapshotEvent | TaskDeltaEvent;

export interface CompareVideo {
  vid: string;
  score: string;
  weighted: number | null;
  d2: number | null;
  d3: number | null;
  d6: number | null;
  oneliner: string;
  improvement_count: number;
  cover_grade: string;
  audience: string;
  confidence: number | string | null;
  total_sec: number | null;
  architecture: string;
  title: string;
  title_zh: string;
  channel: string;
  view_count: number;
  duration: number;
  source: string;
}

export interface ModelEndpoint {
  name: string;
  base_url: string;
  api_key?: string;
}

export interface ModelStageConfig {
  model: string;
  endpoint: string;
  fallbacks?: Array<{
    model: string;
    endpoint: string;
  }>;
}

export interface ModelPreset {
  name: string;
  label: string;
  desc?: string;
  stages: Record<string, ModelStageConfig>;
}

export interface ModelSettings {
  endpoints: ModelEndpoint[];
  current: Record<string, ModelStageConfig>;
  presets?: ModelPreset[];
}
