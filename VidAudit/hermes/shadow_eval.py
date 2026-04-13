from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

from lib.common_utils import CACHE_DIR, safe_float

from .contracts import CanonicalResult, DimScore
from .runner import HermesRunner
from .skill_registry import find_skill_for_channel

_SHADOW_LOG_LOCK = threading.Lock()
DIMENSION_KEYS = ["G1", "G2", "B1", "L1", "R1", "M1", "M2"]



def _shadow_root(cache_dir: Path, vid: str) -> Path:
    return cache_dir / vid / "hermes_shadow"



def _shadow_log_path(cache_dir: Path) -> Path:
    return cache_dir / "hermes_shadow_log.jsonl"



def _load_legacy_summary(cache_dir: Path, vid: str) -> dict[str, Any]:
    summary_path = cache_dir / f"{vid}.report_summary.json"
    if not summary_path.exists():
        return {}
    try:
        payload = json.loads(summary_path.read_text(encoding="utf-8"))
    except Exception:
        return {}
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



def _compute_dim_mae(legacy_scores: dict[str, float | None], hermes_scores: dict[str, float | None]) -> dict[str, float]:
    mae: dict[str, float] = {}
    for key in DIMENSION_KEYS:
        legacy = legacy_scores.get(key)
        hermes = hermes_scores.get(key)
        if legacy is None or hermes is None:
            continue
        mae[key] = round(abs(float(hermes) - float(legacy)), 3)
    return mae



def _append_shadow_log(cache_dir: Path, payload: dict[str, Any]) -> None:
    log_path = _shadow_log_path(cache_dir)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(payload, ensure_ascii=False)
    with _SHADOW_LOG_LOCK:
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")



def _result_step_errors(result: CanonicalResult) -> list[tuple[str, str]]:
    errors: list[tuple[str, str]] = []
    for step in result.steps:
        if str(step.status or "") != "error":
            continue
        errors.append((str(step.key or "unknown"), str(step.error or "未知错误")))
    return errors



def _format_step_errors(errors: list[tuple[str, str]]) -> str:
    return "; ".join(f"{key}: {message}" for key, message in errors)



def run_shadow_analysis(
    vid: str,
    channel: str,
    *,
    meta: dict[str, Any] | None = None,
    cache_dir: Path | None = None,
    cover_mode: str | None = None,
) -> dict[str, Any]:
    resolved_cache_dir = Path(cache_dir or CACHE_DIR)
    normalized_channel = str(channel or "").strip().lower()
    skill = find_skill_for_channel(normalized_channel)
    if skill is None:
        return {"vid": vid, "channel": normalized_channel, "status": "skipped", "reason": "skill_not_found"}

    started = time.perf_counter()
    legacy_summary = _load_legacy_summary(resolved_cache_dir, vid)
    shadow_dir = _shadow_root(resolved_cache_dir, vid)

    try:
        runner = HermesRunner(
            skill=skill,
            vid=vid,
            channel=normalized_channel,
            work_dir=shadow_dir,
            extra_context={
                "cover_mode": cover_mode,
                "meta": dict(meta or {}),
            },
        )
        result = runner.run()
        legacy_scores = _legacy_dim_scores(legacy_summary)
        hermes_scores = _hermes_dim_scores(result)
        step_errors = _result_step_errors(result)
        payload = {
            "vid": vid,
            "skill": str(skill.meta.get("id") or ""),
            "hermes_score": safe_float(result.total_score),
            "legacy_score": _legacy_score(legacy_summary),
            "mae_dim": _compute_dim_mae(legacy_scores, hermes_scores),
            "duration_ms": max(0, int(round((time.perf_counter() - started) * 1000))),
            "status": "failed" if step_errors else "ok",
        }
        if step_errors:
            payload["error"] = _format_step_errors(step_errors)
        _append_shadow_log(resolved_cache_dir, payload)
        return payload
    except Exception as exc:
        payload = {
            "vid": vid,
            "skill": str(skill.meta.get("id") or ""),
            "hermes_score": None,
            "legacy_score": _legacy_score(legacy_summary),
            "mae_dim": {},
            "duration_ms": max(0, int(round((time.perf_counter() - started) * 1000))),
            "status": "failed",
            "error": str(exc),
        }
        _append_shadow_log(resolved_cache_dir, payload)
        return payload


__all__ = ["run_shadow_analysis"]
