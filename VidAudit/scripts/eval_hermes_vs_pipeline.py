#!/usr/bin/env python3
from __future__ import annotations

import argparse
import importlib
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import mean
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from hermes.contracts import CanonicalResult, DimScore
from lib.common_utils import atomic_write_json, safe_float

DIMENSION_KEYS = ["G1", "G2", "B1", "L1", "R1", "M1", "M2"]
CHANNEL_DEFAULT = "maizen"
THRESHOLDS = {
    "score_mae": 3.0,
    "dimension_avg_diff": 0.4,
    "anchor_consistency_rate": 1.0,
    "failure_rate": 0.05,
    "duration_ratio": 1.2,
}
RSS_CHANNEL_ID = "UCJHBJ7F-nAIlMGolm0Hu4vg"
_HOLDOUT_DEFAULT = BASE_DIR / "scripts" / "hermes_holdout.json"
_OUTPUT_DEFAULT = BASE_DIR / "docs" / "bench_compare"
LEGACY_VISUAL_PRE_STAGE_KEY = "step_01_04_visual_precheck"
LEGACY_POST_VISUAL_PRE_STAGE_KEYS = ("step_01_05_diagnosis", "step_01_06_scoring")
LEGACY_VISUAL_PRE_PROMPT_PATH = BASE_DIR / "prompts" / "step-01-04-visual-precheck" / "common.md"
HERMES_COMMON_PROMPT_DIRS = (
    "step-00-05-scene-tag",
    "step-00-09-premise",
    "step-01-01-story",
    "step-01-02-data",
    "step-01-04-visual-precheck",
    "step-01-05-diagnosis",
    "step-01-06-scoring",
    "step-03-01-distill",
)
_cache_override = os.environ.get("VIDAUDIT_CACHE_DIR", "").strip()
_ACTIVE_CACHE_DIR: Path | None = None
LEGACY_NAIVE_TIMESTAMP_TZ = timezone(timedelta(hours=8))


def _hermes_runtime_dependency_paths(channel: str) -> list[Path]:
    normalized_channel = str(channel or CHANNEL_DEFAULT).strip().lower() or CHANNEL_DEFAULT
    dependency_paths: list[Path] = []

    hermes_dir = BASE_DIR / "hermes"
    if hermes_dir.exists():
        dependency_paths.extend(sorted(hermes_dir.glob("*.py")))

    skill_dir = BASE_DIR / "skills" / normalized_channel
    if skill_dir.exists():
        dependency_paths.extend(sorted(skill_dir.rglob("*.yaml")))
        dependency_paths.extend(sorted(skill_dir.rglob("*.yml")))
        dependency_paths.extend(sorted(skill_dir.rglob("*.md")))

    prompts_root = BASE_DIR / "prompts"
    for prompt_dir in HERMES_COMMON_PROMPT_DIRS:
        stage_dir = prompts_root / prompt_dir
        if stage_dir.exists():
            dependency_paths.extend(sorted(stage_dir.rglob("*.md")))

    model_settings_path = BASE_DIR / "model-settings.json"
    if model_settings_path.exists():
        dependency_paths.append(model_settings_path)

    deduped: list[Path] = []
    seen: set[str] = set()
    for path in dependency_paths:
        key = str(path)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(path)
    return deduped



def _has_eval_artifacts(path: Path | None) -> bool:
    return bool(path and path.exists() and any(path.glob("*.report_summary.json")))



def _build_cache_candidates() -> list[Path]:
    candidates: list[Path] = []
    if _cache_override:
        candidates.append(Path(_cache_override))
    candidates.append(BASE_DIR / "docs" / ".sub_cache")
    for ancestor in BASE_DIR.parents:
        candidates.append(ancestor / "VidAudit" / "docs" / ".sub_cache")
    deduped: list[Path] = []
    seen: set[str] = set()
    for candidate in candidates:
        key = str(candidate)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(candidate)
    return deduped


CACHE_CANDIDATES = _build_cache_candidates()
DEFAULT_CACHE_DIR = next((path for path in CACHE_CANDIDATES if _has_eval_artifacts(path)), BASE_DIR / "docs" / ".sub_cache")
os.environ.setdefault("VIDAUDIT_CACHE_DIR", str(DEFAULT_CACHE_DIR))



def _round(value: float | None, digits: int = 3) -> float | None:
    if value is None:
        return None
    return round(float(value), digits)



def _mean(values: list[float]) -> float | None:
    if not values:
        return None
    return float(mean(values))



def _read_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return payload if isinstance(payload, dict) else {}



def _legacy_score(summary: dict[str, Any]) -> float | None:
    scores = summary.get("scores") if isinstance(summary.get("scores"), dict) else {}
    return safe_float(summary.get("weighted") or scores.get("weighted") or scores.get("final_score"))



def _legacy_dim_scores(summary: dict[str, Any]) -> dict[str, float | None]:
    scores = summary.get("scores") if isinstance(summary.get("scores"), dict) else {}
    return {key: safe_float(scores.get(key)) for key in DIMENSION_KEYS}



def _hermes_dim_scores(result: CanonicalResult) -> dict[str, float | None]:
    values: dict[str, float | None] = {}
    for key in DIMENSION_KEYS:
        dim = result.dimensions.get(key)
        values[key] = safe_float(dim.score) if isinstance(dim, DimScore) else None
    return values



def _dimension_diffs(legacy_scores: dict[str, float | None], hermes_scores: dict[str, float | None]) -> dict[str, float]:
    diffs: dict[str, float] = {}
    for key in DIMENSION_KEYS:
        legacy = legacy_scores.get(key)
        hermes = hermes_scores.get(key)
        if legacy is None or hermes is None:
            continue
        diffs[key] = round(abs(float(hermes) - float(legacy)), 3)
    return diffs



def _hermes_duration_sec(result: CanonicalResult) -> float:
    total_ms = sum(max(0, int(step.duration_ms or 0)) for step in result.steps)
    return round(total_ms / 1000, 3)



def _legacy_duration_sec(summary: dict[str, Any], metrics: dict[str, Any]) -> float | None:
    return safe_float(metrics.get("total_sec") or summary.get("total_sec"))



def _normalize_anchor_payload(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True)



def _compute_anchor_scores_with_cache(cache_dir: Path, vid: str, meta: dict[str, Any]) -> dict[str, Any]:
    original_env = os.environ.get("VIDAUDIT_CACHE_DIR")
    modules_to_reload = ["lib.common_utils", "lib.heatmap", "lib.anchor_scores"]
    try:
        os.environ["VIDAUDIT_CACHE_DIR"] = str(cache_dir)
        for name in modules_to_reload:
            if name in sys.modules:
                importlib.reload(sys.modules[name])
        from lib.anchor_scores import compute_anchor_scores as _lib_compute_anchor_scores

        return dict(_lib_compute_anchor_scores(vid, meta) or {})
    finally:
        if original_env is None:
            os.environ.pop("VIDAUDIT_CACHE_DIR", None)
        else:
            os.environ["VIDAUDIT_CACHE_DIR"] = original_env
        for name in modules_to_reload:
            if name in sys.modules:
                importlib.reload(sys.modules[name])



def compute_anchor_scores(vid: str, meta: dict[str, Any]) -> dict[str, Any]:
    cache_dir = _ACTIVE_CACHE_DIR or DEFAULT_CACHE_DIR
    return _compute_anchor_scores_with_cache(cache_dir, vid, meta)



def _hermes_anchor_payload(result: CanonicalResult) -> dict[str, Any]:
    for step in result.steps:
        if str(step.key or "") == "heatmap_anchor":
            return dict(step.output or {})
    return {}



def _hermes_step_errors(result: CanonicalResult) -> list[tuple[str, str]]:
    errors: list[tuple[str, str]] = []
    for step in result.steps:
        if str(step.status or "") != "error":
            continue
        errors.append((str(step.key or "unknown"), str(step.error or "未知错误")))
    return errors



def _format_step_errors(errors: list[tuple[str, str]]) -> str:
    return "; ".join(f"{key}: {message}" for key, message in errors)



def _legacy_baseline_needs_refresh(metrics: dict[str, Any], *, is_text_vid: bool = False) -> bool:
    if is_text_vid or not LEGACY_VISUAL_PRE_PROMPT_PATH.exists():
        return False
    stages = metrics.get("stages") if isinstance(metrics.get("stages"), dict) else {}
    if not stages:
        return False
    if LEGACY_VISUAL_PRE_STAGE_KEY in stages:
        return False
    return any(stage_key in stages for stage_key in LEGACY_POST_VISUAL_PRE_STAGE_KEYS)



def _parse_utc_datetime(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=LEGACY_NAIVE_TIMESTAMP_TZ)
    return parsed.astimezone(timezone.utc)



def _latest_mtime(*paths: Path) -> float | None:
    mtimes = [path.stat().st_mtime for path in paths if path.exists()]
    return max(mtimes) if mtimes else None



def _hermes_shadow_result_failed(hermes_payload: dict[str, Any]) -> bool:
    if not isinstance(hermes_payload, dict) or not hermes_payload:
        return False
    if str(hermes_payload.get("status") or "").strip().lower() == "failed":
        return True
    if hermes_payload.get("total_score") is None:
        return True
    steps = hermes_payload.get("steps") if isinstance(hermes_payload.get("steps"), list) else []
    return any(
        isinstance(step, dict) and str(step.get("status") or "").strip().lower() == "error"
        for step in steps
    )



def _hermes_shadow_needs_refresh(
    legacy_summary: dict[str, Any],
    legacy_metrics: dict[str, Any],
    hermes_payload: dict[str, Any],
    *,
    channel: str,
    report_summary_path: Path,
    pipeline_metrics_path: Path,
    hermes_result_path: Path,
) -> bool:
    legacy_generated_at = _parse_utc_datetime(
        legacy_metrics.get("generated_at") or legacy_summary.get("generated_at")
    )
    hermes_created_at = _parse_utc_datetime(hermes_payload.get("created_at"))
    payload_says_stale = (
        legacy_generated_at is not None
        and hermes_created_at is not None
        and hermes_created_at < legacy_generated_at
    )

    newest_legacy_mtime = _latest_mtime(report_summary_path, pipeline_metrics_path)
    hermes_mtime = _latest_mtime(hermes_result_path)
    file_mtime_says_stale = (
        newest_legacy_mtime is not None
        and hermes_mtime is not None
        and hermes_mtime < newest_legacy_mtime
    )

    runtime_dependency_mtime = _latest_mtime(*_hermes_runtime_dependency_paths(channel))
    runtime_dependency_says_stale = (
        runtime_dependency_mtime is not None
        and hermes_mtime is not None
        and hermes_mtime < runtime_dependency_mtime
    )
    failed_result_says_refresh = _hermes_shadow_result_failed(hermes_payload)
    return payload_says_stale or file_mtime_says_stale or runtime_dependency_says_stale or failed_result_says_refresh



def _ensure_legacy_baseline(vid: str, cache_dir: Path) -> tuple[bool, str]:
    report_summary_path = cache_dir / f"{vid}.report_summary.json"
    pipeline_metrics_path = cache_dir / f"{vid}.pipeline_metrics.json"
    existing_metrics = _read_json(pipeline_metrics_path) if pipeline_metrics_path.exists() else {}
    baseline_ready = report_summary_path.exists() and pipeline_metrics_path.exists()
    baseline_stale = _legacy_baseline_needs_refresh(existing_metrics, is_text_vid=vid.startswith("txt_"))
    if baseline_ready and not baseline_stale:
        return True, ""

    command = [
        sys.executable,
        str(BASE_DIR / "pipeline.py"),
        vid,
        "--distill-scoring-mode",
        "with_ops",
        "--cover-mode",
        "v10_5",
    ]
    env = dict(os.environ)
    env["VIDAUDIT_CACHE_DIR"] = str(cache_dir)
    result = subprocess.run(
        command,
        cwd=BASE_DIR,
        env=env,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        output = (result.stderr or result.stdout or "").strip()
        return False, f"legacy baseline 补跑失败: {output[:300]}"
    if not report_summary_path.exists() or not pipeline_metrics_path.exists():
        return False, "legacy baseline 补跑后仍缺少 report_summary.json 或 pipeline_metrics.json"
    return True, ""



def _ensure_hermes_shadow_result(
    vid: str,
    channel: str,
    meta: dict[str, Any],
    cache_dir: Path,
    *,
    cover_mode: str | None = "v10_5",
    force: bool = False,
) -> tuple[bool, str]:
    shadow_result_path = cache_dir / vid / "hermes_shadow" / "hermes_result.json"
    previous_mtime = shadow_result_path.stat().st_mtime if shadow_result_path.exists() else None
    if shadow_result_path.exists() and not force:
        return True, ""

    command = [
        sys.executable,
        "-c",
        (
            "import json, sys;"
            "from pathlib import Path;"
            "from hermes.shadow_eval import run_shadow_analysis;"
            "result = run_shadow_analysis("
            "sys.argv[1], sys.argv[2], meta=json.loads(sys.argv[4]), cache_dir=Path(sys.argv[3]), cover_mode=(sys.argv[5] or None)"
            ");"
            "print(json.dumps(result, ensure_ascii=False))"
        ),
        vid,
        channel,
        str(cache_dir),
        json.dumps(meta or {}, ensure_ascii=False),
        str(cover_mode or ""),
    ]
    env = dict(os.environ)
    env["VIDAUDIT_CACHE_DIR"] = str(cache_dir)
    result = subprocess.run(
        command,
        cwd=BASE_DIR,
        env=env,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        output = (result.stderr or result.stdout or "").strip()
        return False, f"Hermes shadow 补跑失败: {output[:300]}"
    if not shadow_result_path.exists():
        output = (result.stdout or result.stderr or "").strip()
        return False, f"Hermes shadow 补跑后仍缺少 hermes_result.json: {output[:300]}"
    if force and previous_mtime is not None and shadow_result_path.stat().st_mtime <= previous_mtime:
        output = (result.stdout or result.stderr or "").strip()
        return False, f"Hermes shadow 补跑后仍未刷新 hermes_result.json: {output[:300]}"
    return True, ""



def build_eval_row(
    item: dict[str, Any],
    *,
    cache_dir: Path,
    rerun_legacy_when_missing: bool = True,
    rerun_hermes_when_missing: bool = True,
) -> dict[str, Any]:
    global _ACTIVE_CACHE_DIR

    vid = str(item.get("vid") or "").strip()
    row = {
        "vid": vid,
        "title": str(item.get("title") or ""),
        "channel": str(item.get("channel") or CHANNEL_DEFAULT),
        "published_at": str(item.get("published_at") or ""),
        "upload_date": str(item.get("upload_date") or ""),
        "kind": str(item.get("kind") or "video"),
        "view_count": safe_float(item.get("view_count") or item.get("views")) or 0,
        "status": "failed",
        "legacy_score": None,
        "hermes_score": None,
        "score_mae": None,
        "dimension_diffs": {},
        "dimension_avg_diff": None,
        "legacy_duration_sec": None,
        "hermes_duration_sec": None,
        "duration_ratio": None,
        "anchor_consistent": False,
        "failure_reason": "",
    }
    if not vid:
        row["failure_reason"] = "holdout 条目缺少 vid"
        return row

    report_summary_path = cache_dir / f"{vid}.report_summary.json"
    pipeline_metrics_path = cache_dir / f"{vid}.pipeline_metrics.json"
    meta_path = cache_dir / f"{vid}.meta.json"
    hermes_result_path = cache_dir / vid / "hermes_shadow" / "hermes_result.json"

    legacy_metrics = _read_json(pipeline_metrics_path) if pipeline_metrics_path.exists() else {}
    legacy_missing = not report_summary_path.exists() or not pipeline_metrics_path.exists()
    legacy_stale = _legacy_baseline_needs_refresh(legacy_metrics, is_text_vid=vid.startswith("txt_"))
    if rerun_legacy_when_missing and (legacy_missing or legacy_stale):
        ok, error = _ensure_legacy_baseline(vid, cache_dir)
        if not ok:
            row["failure_reason"] = error
            return row
        legacy_metrics = _read_json(pipeline_metrics_path) if pipeline_metrics_path.exists() else {}

    if not report_summary_path.exists():
        row["failure_reason"] = "缺少 legacy report_summary.json"
        return row

    legacy_summary = _read_json(report_summary_path)
    legacy_metrics = _read_json(pipeline_metrics_path) if pipeline_metrics_path.exists() else {}
    meta = _read_json(meta_path) if meta_path.exists() else {}

    row["legacy_score"] = _legacy_score(legacy_summary)
    row["legacy_duration_sec"] = _legacy_duration_sec(legacy_summary, legacy_metrics)
    if not row["title"]:
        row["title"] = str(meta.get("title_zh") or meta.get("title") or vid)
    if not row["channel"]:
        row["channel"] = str(meta.get("channel") or CHANNEL_DEFAULT)
    if not row["upload_date"]:
        row["upload_date"] = str(meta.get("upload_date") or "")
    if not row["view_count"]:
        row["view_count"] = safe_float(meta.get("view_count")) or 0

    channel = str(row["channel"] or CHANNEL_DEFAULT).strip().lower()
    hermes_payload = _read_json(hermes_result_path) if hermes_result_path.exists() else {}
    hermes_missing = not hermes_result_path.exists()
    hermes_stale = (not hermes_missing) and _hermes_shadow_needs_refresh(
        legacy_summary,
        legacy_metrics,
        hermes_payload,
        channel=channel,
        report_summary_path=report_summary_path,
        pipeline_metrics_path=pipeline_metrics_path,
        hermes_result_path=hermes_result_path,
    )
    if rerun_hermes_when_missing and (hermes_missing or hermes_stale):
        ok, error = _ensure_hermes_shadow_result(
            vid,
            channel,
            meta,
            cache_dir,
            cover_mode="v10_5",
            force=hermes_stale,
        )
        if not ok:
            row["failure_reason"] = error
            return row
        hermes_payload = _read_json(hermes_result_path) if hermes_result_path.exists() else {}

    if not hermes_result_path.exists():
        row["failure_reason"] = "缺少 Hermes shadow 结果"
        return row

    try:
        hermes_result = CanonicalResult.from_dict(hermes_payload)
    except Exception as exc:
        row["failure_reason"] = f"Hermes 结果解析失败: {exc}"
        return row

    row["hermes_score"] = safe_float(hermes_result.total_score or hermes_result.legacy_compat.final_score)
    row["hermes_duration_sec"] = _hermes_duration_sec(hermes_result)
    if row["legacy_duration_sec"] not in (None, 0):
        row["duration_ratio"] = round(float(row["hermes_duration_sec"] or 0) / float(row["legacy_duration_sec"]), 3)

    legacy_scores = _legacy_dim_scores(legacy_summary)
    hermes_scores = _hermes_dim_scores(hermes_result)
    row["dimension_diffs"] = _dimension_diffs(legacy_scores, hermes_scores)
    if row["dimension_diffs"]:
        row["dimension_avg_diff"] = round(sum(row["dimension_diffs"].values()) / len(row["dimension_diffs"]), 3)

    if row["legacy_score"] is not None and row["hermes_score"] is not None:
        row["score_mae"] = round(abs(float(row["hermes_score"]) - float(row["legacy_score"])), 2)

    try:
        _ACTIVE_CACHE_DIR = cache_dir
        legacy_anchors = compute_anchor_scores(vid, meta)
    except Exception:
        legacy_anchors = {}
    finally:
        _ACTIVE_CACHE_DIR = None

    hermes_anchors = _hermes_anchor_payload(hermes_result)
    row["anchor_consistent"] = bool(legacy_anchors) and bool(hermes_anchors) and _normalize_anchor_payload(legacy_anchors) == _normalize_anchor_payload(hermes_anchors)

    step_errors = _hermes_step_errors(hermes_result)
    if step_errors:
        row["failure_reason"] = _format_step_errors(step_errors)
        return row

    row["status"] = "ok"
    return row



def _timestamp_slug(generated_at: str) -> str:
    parsed = datetime.fromisoformat(generated_at.replace("Z", "+00:00"))
    return parsed.astimezone(timezone.utc).strftime("%Y%m%d_%H%M%S")



def build_summary(
    rows: list[dict[str, Any]],
    *,
    channel: str,
    holdout_path: Path,
    cache_dir: Path,
    output_dir: Path,
    limit: int,
    generated_at: str,
) -> dict[str, Any]:
    score_mae_values = [float(row["score_mae"]) for row in rows if row.get("score_mae") is not None]
    dim_avg_values = [float(row["dimension_avg_diff"]) for row in rows if row.get("dimension_avg_diff") is not None]
    failure_count = sum(1 for row in rows if row.get("status") != "ok")
    anchor_true_count = sum(1 for row in rows if row.get("anchor_consistent"))
    legacy_duration_total = sum(float(row.get("legacy_duration_sec") or 0) for row in rows)
    hermes_duration_total = sum(float(row.get("hermes_duration_sec") or 0) for row in rows)

    score_mae_mean = _round(_mean(score_mae_values), 3)
    dimension_avg_diff_mean = _round(_mean(dim_avg_values), 3)
    anchor_consistency_rate = _round(anchor_true_count / len(rows), 3) if rows else None
    failure_rate = _round(failure_count / len(rows), 3) if rows else None
    duration_ratio = _round(hermes_duration_total / legacy_duration_total, 3) if legacy_duration_total > 0 else None

    checks = {
        "score_mae_passed": score_mae_mean is not None and score_mae_mean <= THRESHOLDS["score_mae"],
        "dimension_consistency_passed": dimension_avg_diff_mean is not None and dimension_avg_diff_mean <= THRESHOLDS["dimension_avg_diff"],
        "anchor_consistency_passed": anchor_consistency_rate is not None and anchor_consistency_rate >= THRESHOLDS["anchor_consistency_rate"],
        "failure_rate_passed": failure_rate is not None and failure_rate <= THRESHOLDS["failure_rate"],
        "duration_ratio_passed": duration_ratio is not None and duration_ratio <= THRESHOLDS["duration_ratio"],
    }
    checks["all_passed"] = all(checks.values())

    slug = _timestamp_slug(generated_at)
    return {
        "channel": channel,
        "generated_at": generated_at,
        "holdout_path": str(holdout_path),
        "cache_dir": str(cache_dir),
        "row_count": len(rows),
        "limit": limit,
        "score_mae_mean": score_mae_mean,
        "dimension_avg_diff_mean": dimension_avg_diff_mean,
        "anchor_consistency_rate": anchor_consistency_rate,
        "failure_rate": failure_rate,
        "duration_ratio": duration_ratio,
        "failed_vids": [row["vid"] for row in rows if row.get("status") != "ok"],
        "thresholds": dict(THRESHOLDS),
        "checks": checks,
        "output_markdown_path": str(output_dir / f"hermes_vs_pipeline_{slug}.md"),
        "output_json_path": str(output_dir / f"hermes_vs_pipeline_{slug}.json"),
        "source": {
            "holdout": str(holdout_path),
            "youtube_channel_id": RSS_CHANNEL_ID,
        },
    }



def _format_number(value: Any, digits: int = 3) -> str:
    number = safe_float(value)
    if number is None:
        return "—"
    if digits == 0:
        return str(int(round(number)))
    text = f"{number:.{digits}f}".rstrip("0").rstrip(".")
    return text if text else "0"



def render_markdown(summary: dict[str, Any], rows: list[dict[str, Any]]) -> str:
    checks = summary.get("checks") or {}
    threshold_lines = [
        f"- 评分 MAE ≤ {THRESHOLDS['score_mae']}",
        f"- 维度平均差 ≤ {THRESHOLDS['dimension_avg_diff']}",
        f"- 热力图锚点一致率 = {THRESHOLDS['anchor_consistency_rate']:.0%}",
        f"- 失败率 ≤ {THRESHOLDS['failure_rate']:.0%}",
        f"- Hermes 总耗时 ≤ 老 pipeline × {THRESHOLDS['duration_ratio']}",
    ]
    verdict = "通过" if checks.get("all_passed") else "未通过"
    lines = [
        f"# Hermes vs Pipeline Holdout 评测（{summary.get('channel') or CHANNEL_DEFAULT}）",
        "",
        f"- 生成时间：{summary.get('generated_at')}",
        f"- 样本数：{summary.get('row_count')}",
        f"- 结论：**{verdict}**",
        f"- Holdout：`{summary.get('holdout_path')}`",
        f"- Cache：`{summary.get('cache_dir')}`",
        "",
        "## 指标总览",
        "",
        f"- 评分 MAE：{_format_number(summary.get('score_mae_mean'))}",
        f"- 维度平均差：{_format_number(summary.get('dimension_avg_diff_mean'))}",
        f"- 热力图锚点一致率：{_format_number((summary.get('anchor_consistency_rate') or 0) * 100, 1)}%",
        f"- 失败率：{_format_number((summary.get('failure_rate') or 0) * 100, 1)}%",
        f"- 耗时比：{_format_number(summary.get('duration_ratio'))}",
        "",
        "## 达标线",
        "",
        *threshold_lines,
        "",
        "## 检查结果",
        "",
        f"- 评分 MAE：{'PASS' if checks.get('score_mae_passed') else 'FAIL'}",
        f"- 维度一致性：{'PASS' if checks.get('dimension_consistency_passed') else 'FAIL'}",
        f"- 热力图锚点一致性：{'PASS' if checks.get('anchor_consistency_passed') else 'FAIL'}",
        f"- 失败率：{'PASS' if checks.get('failure_rate_passed') else 'FAIL'}",
        f"- 耗时比：{'PASS' if checks.get('duration_ratio_passed') else 'FAIL'}",
        "",
        "## 逐条明细",
        "",
        "| vid | 类型 | 老总分 | Hermes 总分 | 维度平均差 | 老耗时(s) | Hermes 耗时(s) | 耗时比 | 锚点一致 | 失败原因 |",
        "|---|---|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    for row in rows:
        lines.append(
            "| "
            + " | ".join(
                [
                    row.get("vid") or "—",
                    row.get("kind") or "—",
                    _format_number(row.get("legacy_score"), 2),
                    _format_number(row.get("hermes_score"), 2),
                    _format_number(row.get("dimension_avg_diff"), 3),
                    _format_number(row.get("legacy_duration_sec"), 3),
                    _format_number(row.get("hermes_duration_sec"), 3),
                    _format_number(row.get("duration_ratio"), 3),
                    "是" if row.get("anchor_consistent") else "否",
                    (row.get("failure_reason") or "—").replace("\n", " "),
                ]
            )
            + " |"
        )

    failed_rows = [row for row in rows if row.get("status") != "ok"]
    if failed_rows:
        lines.extend(["", "## 失败样本", ""])
        for row in failed_rows:
            lines.append(f"- `{row['vid']}`：{row.get('failure_reason') or '未知失败'}")

    return "\n".join(lines) + "\n"



def write_report_bundle(summary: dict[str, Any], rows: list[dict[str, Any]]) -> tuple[Path, Path]:
    output_dir = Path(summary["output_json_path"]).parent
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = Path(summary["output_json_path"])
    md_path = Path(summary["output_markdown_path"])
    payload = {
        "summary": summary,
        "rows": rows,
    }
    atomic_write_json(json_path, payload)
    md_path.write_text(render_markdown(summary, rows), encoding="utf-8")
    return md_path, json_path



def load_holdout_items(holdout_path: Path, *, channel: str, limit: int | None = None) -> list[dict[str, Any]]:
    payload = json.loads(holdout_path.read_text(encoding="utf-8"))
    if isinstance(payload, dict):
        items = payload.get("items") or []
    elif isinstance(payload, list):
        items = payload
    else:
        items = []
    normalized_channel = str(channel or CHANNEL_DEFAULT).strip().lower()
    filtered = []
    for item in items:
        if not isinstance(item, dict):
            continue
        item_channel = str(item.get("channel") or normalized_channel).strip().lower()
        if item_channel != normalized_channel:
            continue
        next_item = dict(item)
        next_item["channel"] = item_channel
        filtered.append(next_item)
    if limit is not None:
        return filtered[: max(int(limit), 0)]
    return filtered



def resolve_cache_dir(explicit: str | None = None) -> Path:
    if explicit:
        return Path(explicit).expanduser().resolve()
    return DEFAULT_CACHE_DIR.resolve()



def main() -> int:
    parser = argparse.ArgumentParser(description="Hermes vs Pipeline holdout 评测")
    parser.add_argument("--channel", default=CHANNEL_DEFAULT, help="要评测的频道，默认 maizen")
    parser.add_argument("--limit", type=int, default=15, help="最多评测多少条 holdout，默认 15")
    parser.add_argument("--holdout", default=str(_HOLDOUT_DEFAULT), help="holdout JSON 路径")
    parser.add_argument("--cache-dir", default="", help="显式指定 .sub_cache 目录")
    parser.add_argument("--output-dir", default=str(_OUTPUT_DEFAULT), help="评测报告输出目录")
    parser.add_argument("--no-rerun-legacy-missing", dest="rerun_legacy_missing", action="store_false", help="缺老 baseline 时不要自动补跑")
    parser.add_argument("--no-rerun-hermes-missing", dest="rerun_hermes_missing", action="store_false", help="缺 Hermes shadow 结果时不要自动补跑")
    parser.set_defaults(rerun_legacy_missing=True, rerun_hermes_missing=True)
    args = parser.parse_args()

    holdout_path = Path(args.holdout).expanduser().resolve()
    cache_dir = resolve_cache_dir(args.cache_dir)
    output_dir = Path(args.output_dir).expanduser().resolve()
    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")

    items = load_holdout_items(holdout_path, channel=args.channel, limit=args.limit)
    if not items:
        print(f"❌ holdout 为空：{holdout_path}", flush=True)
        return 1

    rows = [
        build_eval_row(
            item,
            cache_dir=cache_dir,
            rerun_legacy_when_missing=bool(args.rerun_legacy_missing),
            rerun_hermes_when_missing=bool(args.rerun_hermes_missing),
        )
        for item in items
    ]
    summary = build_summary(
        rows,
        channel=args.channel,
        holdout_path=holdout_path,
        cache_dir=cache_dir,
        output_dir=output_dir,
        limit=args.limit,
        generated_at=generated_at,
    )
    md_path, json_path = write_report_bundle(summary, rows)

    print(f"评测完成：{md_path}", flush=True)
    print(f"原始数据：{json_path}", flush=True)
    print(f"评分 MAE：{_format_number(summary.get('score_mae_mean'))}", flush=True)
    print(f"维度平均差：{_format_number(summary.get('dimension_avg_diff_mean'))}", flush=True)
    print(f"锚点一致率：{_format_number((summary.get('anchor_consistency_rate') or 0) * 100, 1)}%", flush=True)
    print(f"失败率：{_format_number((summary.get('failure_rate') or 0) * 100, 1)}%", flush=True)
    print(f"耗时比：{_format_number(summary.get('duration_ratio'))}", flush=True)

    return 0 if summary.get("checks", {}).get("all_passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
