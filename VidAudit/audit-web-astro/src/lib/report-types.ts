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
export type ReportKindFilter = 'all' | 'video' | 'text';
export type ReportViewMode = 'rows' | 'cards';
export type RiskLevel = 'low' | 'medium' | 'high' | string;

export interface MarkdownHeading {
  depth: number;
  text: string;
  id: string;
  line: number;
}

export interface ReportReaderSection {
  id: string;
  label: string;
  note?: string;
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
  highScoreCount: number;
  flaggedCount: number;
}

export interface ReportListItem {
  vid: string;
  title?: string;
  title_zh?: string;
  submitted_title?: string;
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
  report_generated_at?: string;
  source_type?: string;
  text_length?: number;
  case_label?: string;
  score_numeric?: number | null;
  risk_level?: RiskLevel;
  learning_value?: string;
  audit_verdict_label?: string;
  redline_status?: string;
  redline_has_risk?: boolean;
  redline_label?: string;
  redline_summary?: string;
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
  L1?: number;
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

export type ReportScoreTone = 'strong' | 'steady' | 'weak' | 'unknown';

export interface ReportScoreDimensionCard {
  key: 'G1' | 'G2' | 'B1' | 'L1' | 'R1' | 'M1' | 'M2';
  label: string;
  value: number | null;
  progress: number;
  tone: ReportScoreTone;
  toneLabel: string;
  evidence: string;
  comment: string;
  reason: string;
  hint: string;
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
  predictions?: PredictionSummary;
  architecture?: string;
  total_sec?: number | null;
  content_kind?: string;
  task_kind?: string;
  visibility?: string;
  created_by?: string;
  submitted_at?: string;
  report_generated_at?: string;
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
  videoUrl: string;
  channelUrl: string;
  channelName: string;
  channelAvatarUrl: string;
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
  readerSections: ReportReaderSection[];
  scoreDimensionCards: ReportScoreDimensionCard[];
}

export interface TaskArtifactStageEntry {
  stage: string;
  path: string;
  size: number;
}

export interface TaskArtifactSummary {
  report_ready?: boolean;
  summary_ready?: boolean;
  meta_ready?: boolean;
  pipeline_metrics_ready?: boolean;
  translation_metrics_ready?: boolean;
  artifact_incomplete?: boolean;
  stage_results?: TaskArtifactStageEntry[];
}

export interface TaskRequestSummary {
  total?: number;
  running?: number;
  completed?: number;
  failed?: number;
}

export interface TaskRequestRecord {
  request_id: string;
  task_id?: string;
  vid?: string;
  stage?: string;
  kind?: 'chat' | 'vision' | string;
  status?: 'running' | 'completed' | 'failed' | string;
  started_at?: string;
  updated_at?: string;
  finished_at?: string;
  elapsed_sec?: number;
  attempt?: number;
  model?: string;
  endpoint?: string;
  base_url?: string;
  candidate_index?: number;
  url?: string;
  stream?: boolean;
  system_prompt?: string;
  user_prompt?: string;
  response_text?: string;
  error?: string;
  usage?: Record<string, unknown>;
  image_url?: string;
  task_type?: string;
  content_kind?: string;
  source_type?: string;
  cover_mode?: string;
  [key: string]: unknown;
}

export interface TaskRequestsPayload {
  task_id: string;
  vid?: string;
  title?: string;
  type?: string;
  updated_at?: string;
  summary?: TaskRequestSummary;
  requests: TaskRequestRecord[];
}

export interface TaskRecord {
  task_id: string;
  vid: string;
  type: string;
  title: string;
  status: 'queued' | 'running' | 'retry_scheduled' | 'completed' | 'failed' | 'cancelled' | string;
  progress: number;
  stage: string;
  error: string;
  line?: string;
  last_line?: string;
  can_retry_sync?: boolean;
  can_retry_pipeline?: boolean;
  error_code?: string;
  failed_stage?: string;
  artifact_incomplete?: boolean;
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
  request_summary?: TaskRequestSummary;
  last_request_at?: string;
  has_request_details?: boolean;
  error_category?: string;
  error_title?: string;
  error_hint?: string;
  error_is_transient?: boolean;
  is_stale_failure?: boolean;
  archived_at?: string;
  archive_reason?: string;
  display_bucket?: 'active' | 'needs_attention' | 'history' | 'done' | 'archived' | string;
  [key: string]: unknown;
}

export interface TaskSummaryItem {
  task_id: string;
  vid: string;
  title: string;
  status: string;
  stage: string;
  updated_at: string;
  error_title: string;
  error_hint: string;
  archived_at?: string;
  display_bucket: 'active' | 'needs_attention' | 'history' | 'done' | 'archived' | string;
}

export interface TaskSummaryPayload {
  ok: boolean;
  generated_at: string;
  health: 'ok' | 'busy' | 'attention' | string;
  message: string;
  total: number;
  buckets: {
    active: number;
    needs_attention: number;
    history: number;
    done: number;
    archived?: number;
    [key: string]: number;
  };
  statuses: Record<string, number>;
  categories: Record<string, number>;
  active_tasks: TaskSummaryItem[];
  recent_failures: TaskSummaryItem[];
}

export interface SessionState {
  authenticated: boolean;
  mode?: 'session' | 'token' | 'none' | string;
  session_enabled?: boolean;
  token_enabled?: boolean;
  expires_at?: string | null;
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
  can_retry_pipeline?: boolean;
  error_code?: string;
  failed_stage?: string;
  artifact_incomplete?: boolean;
  artifact_summary?: TaskArtifactSummary;
  request_summary?: TaskRequestSummary;
  last_request_at?: string;
  has_request_details?: boolean;
  error_category?: string;
  error_title?: string;
  error_hint?: string;
  error_is_transient?: boolean;
  is_stale_failure?: boolean;
  archived_at?: string;
  archive_reason?: string;
  display_bucket?: 'active' | 'needs_attention' | 'history' | 'done' | 'archived' | string;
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
  source_url?: string;
  submitted_title?: string;
  degraded?: boolean;
  redline_has_risk?: boolean;
  redline_summary?: string;
  redline_label?: string;
  risk_level?: string;
  learning_value?: string;
  content_kind?: string;
  task_kind?: string;
  source_type?: string;
  report_ready?: boolean;
  detail_url?: string;
  data_quality?: number;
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

export interface GatewayAutoRetryConfig {
  enabled: boolean;
  max_retries: number;
  interval_seconds: number;
  retry_degraded_failures?: boolean;
  final_action?: 'degrade' | 'fail' | string;
}

export interface ModelSettings {
  endpoints: ModelEndpoint[];
  current: Record<string, ModelStageConfig>;
  presets?: ModelPreset[];
  gateway_auto_retry: GatewayAutoRetryConfig;
  [key: string]: unknown;
}
