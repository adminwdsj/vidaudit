import type { ReportAssetUrls, StageResultKey } from './report-types';
import { STAGE_RESULT_KEYS } from './report-types';
import { REPORTS_BASE_PATH } from './runtime-config';

export function buildReportAssetUrls(vid: string): ReportAssetUrls {
  const stageResults = Object.fromEntries(
    STAGE_RESULT_KEYS.map((key) => [key, `${REPORTS_BASE_PATH}/${vid}.${key.replaceAll('_', '-')}.md`]),
  ) as Partial<Record<StageResultKey, string>>;

  return {
    manifest: `${REPORTS_BASE_PATH}/manifest.json`,
    reportMarkdown: `${REPORTS_BASE_PATH}/${vid}.report.md`,
    metaJson: `${REPORTS_BASE_PATH}/${vid}.meta.json`,
    summaryJson: `${REPORTS_BASE_PATH}/${vid}.report_summary.json`,
    pipelineMetricsJson: `${REPORTS_BASE_PATH}/${vid}.pipeline_metrics.json`,
    translationMetricsJson: `${REPORTS_BASE_PATH}/${vid}.translation_metrics.json`,
    alertJson: `${REPORTS_BASE_PATH}/${vid}.alert.json`,
    zhSubtitle: `${REPORTS_BASE_PATH}/${vid}.zh.txt`,
    enSubtitle: `${REPORTS_BASE_PATH}/${vid}.en.txt`,
    sceneText: `${REPORTS_BASE_PATH}/${vid}.scene.txt`,
    stageResults,
  };
}
