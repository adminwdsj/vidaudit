from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from lib.common_utils import BASE_DIR, load_env_value, safe_read_text
from lib.db import (
    get_active_version,
    latest_market_signal_map,
    list_artifact_refs,
    list_attempts,
    upsert_feature_snapshot,
    upsert_learning_sample,
)
from services.learning.market_signals import _normalize_window
from pipeline import STAGE_RESULT_KEYS

_FEATURE_VERSION = "learning_features_v1"


def _cache_dir() -> Path:
    override = os.environ.get("VIDAUDIT_CACHE_DIR", "").strip() or load_env_value("VIDAUDIT_CACHE_DIR", default="")
    return Path(override) if override else (BASE_DIR / "docs" / ".sub_cache")


def _read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _stage_result_texts(vid: str) -> dict[str, str]:
    cache_dir = _cache_dir()
    results: dict[str, str] = {}
    for key in STAGE_RESULT_KEYS:
        path = cache_dir / f"{vid}.{key.replace('_', '-')}.md"
        text = safe_read_text(path).strip()
        if text:
            results[key] = text
    return results


def _l1_signal_snapshot(subtitle_text: str) -> dict:
    text = str(subtitle_text or "")
    action_markers = ["哦不", "快", "赶紧", "让我们", "我们得", "看看", "出事", "来了", "忘了", "只剩", "快跑", "怎么办"]
    explanation_markers = ["这里我们", "再把", "然后把", "其实", "等会儿", "先把", "我刚才", "这个地方", "接下来我们来", "现在我们"]
    action_hits = sum(text.count(marker) for marker in action_markers)
    explanation_hits = sum(text.count(marker) for marker in explanation_markers)
    heuristic_score = action_hits - explanation_hits
    return {
        "action_hits": action_hits,
        "explanation_hits": explanation_hits,
        "heuristic_score": heuristic_score,
        "excerpt": text[:600],
    }


def build_feature_payload(vid: str, *, market_window: str = "") -> dict:
    cache_dir = _cache_dir()
    summary = _read_json(cache_dir / f"{vid}.report_summary.json")
    meta = _read_json(cache_dir / f"{vid}.meta.json")
    pipeline_metrics = _read_json(cache_dir / f"{vid}.pipeline_metrics.json")
    translation_metrics = _read_json(cache_dir / f"{vid}.translation_metrics.json")
    report_text = safe_read_text(cache_dir / f"{vid}.report.md")
    subtitle_text = safe_read_text(cache_dir / f"{vid}.zh.txt") or safe_read_text(cache_dir / f"{vid}.default-only.txt")
    stages = _stage_result_texts(vid)
    normalized_window = _normalize_window(market_window) if market_window else ""
    market = latest_market_signal_map(window=normalized_window).get(vid, {})

    report_lines = [line.strip() for line in report_text.splitlines() if line.strip()]
    headings = [line.lstrip('#').strip() for line in report_lines if line.startswith('#')]
    stage_lengths = {key: len(text) for key, text in stages.items()}

    return {
        "feature_version": _FEATURE_VERSION,
        "vid": vid,
        "content_kind": summary.get("content_kind") or meta.get("content_kind") or ("text" if vid.startswith("txt_") else "video"),
        "task_kind": summary.get("task_kind") or meta.get("task_kind") or "business",
        "visibility": summary.get("visibility") or meta.get("visibility") or "default",
        "source_type": summary.get("source_type") or meta.get("source_type") or "",
        "title": meta.get("title") or "",
        "title_zh": summary.get("title_zh") or meta.get("title_zh") or "",
        "channel": meta.get("channel") or "",
        "text_length": summary.get("text_length") or meta.get("text_length") or 0,
        "score": summary.get("score") or "",
        "weighted": summary.get("weighted"),
        "scores": summary.get("scores") or {},
        "predictions": summary.get("predictions") or {},
        "audit_verdict": summary.get("audit_verdict") or {},
        "audit_label": summary.get("audit_label") or "",
        "audit_changed": bool(summary.get("audit_changed")),
        "highlight_cal_supplemented": bool(summary.get("highlight_cal_supplemented") or summary.get("step3_7_supplemented")),
        "pipeline_models": summary.get("pipeline_models") or {},
        "pipeline_used_models": summary.get("pipeline_used_models") or {},
        "cover_mode": summary.get("cover_mode") or meta.get("cover_mode") or "",
        "report_schema_version": summary.get("report_schema_version") or "",
        "attempt_id": summary.get("attempt_id") or "",
        "task_id": summary.get("task_id") or "",
        "attempt_no": summary.get("attempt_no"),
        "prompt_fingerprint": summary.get("prompt_fingerprint") or "",
        "config_snapshot_hash": summary.get("config_snapshot_hash") or "",
        "model_settings_hash": summary.get("model_settings_hash") or "",
        "score_version": summary.get("score_version") or "",
        "total_sec": summary.get("total_sec") or pipeline_metrics.get("total_sec"),
        "pipeline_stage_metrics": pipeline_metrics.get("stages") or {},
        "translation_metrics": translation_metrics,
        "stage_lengths": stage_lengths,
        "stage_presence": {key: key in stages for key in STAGE_RESULT_KEYS},
        "report_stats": {
            "line_count": len(report_lines),
            "char_count": len(report_text),
            "heading_count": len(headings),
            "headings": headings[:20],
        },
        "subtitle_excerpt": subtitle_text[:600],
        "l1_signal": _l1_signal_snapshot(subtitle_text),
        "market_signal": market,
    }


def persist_feature_payload(*, attempt_id: str, task_id: str, vid: str, payload: dict, sample_class: str = "shadow") -> dict:
    base = f"{attempt_id or vid}:{_FEATURE_VERSION}"
    snapshot_id = hashlib.sha256(f"snapshot:{base}".encode("utf-8")).hexdigest()[:24]
    sample_id = hashlib.sha256(f"sample:{base}".encode("utf-8")).hexdigest()[:24]
    upsert_feature_snapshot(
        snapshot_id=snapshot_id,
        attempt_id=attempt_id,
        task_id=task_id,
        vid=vid,
        feature_kind="report_features",
        feature_version=_FEATURE_VERSION,
        payload=payload,
        source_rel_path=f"{vid}.report_summary.json",
    )
    upsert_learning_sample(
        sample_id=sample_id,
        attempt_id=attempt_id,
        task_id=task_id,
        vid=vid,
        sample_class=sample_class,
        source_label="shadow_learning",
        payload=payload,
    )
    return {
        "snapshot_id": snapshot_id,
        "sample_id": sample_id,
        "vid": vid,
        "attempt_id": attempt_id,
    }


def extract_for_attempt(attempt: dict, *, market_window: str = "") -> dict:
    vid = str(attempt.get("vid") or "").strip()
    payload = build_feature_payload(vid, market_window=market_window)
    return persist_feature_payload(
        attempt_id=str(attempt.get("attempt_id") or ""),
        task_id=str(attempt.get("task_id") or ""),
        vid=vid,
        payload=payload,
        sample_class="active_attempt" if attempt.get("is_active") else "shadow",
    )


def extract_active_attempts(limit: int = 100, *, market_window: str = "") -> list[dict]:
    attempts = list_attempts(only_active=True, limit=limit)
    results = []
    for attempt in attempts:
        results.append(extract_for_attempt(attempt, market_window=market_window))
    return results


def extract_attempt_by_id(attempt_id: str, *, market_window: str = "") -> dict | None:
    for attempt in list_attempts(limit=5000):
        if str(attempt.get("attempt_id") or "") == attempt_id:
            return extract_for_attempt(attempt, market_window=market_window)
    return None


def summarize_active_attempt(content_id: str, *, market_window: str = "") -> dict:
    active = get_active_version(content_id)
    if not active:
        return {}
    artifact_refs = list_artifact_refs(attempt_id=str(active.get("attempt_id") or ""))
    payload = build_feature_payload(str(active.get("vid") or content_id), market_window=market_window)
    return {
        "active_version": active,
        "artifact_refs": artifact_refs,
        "feature_payload": payload,
    }
