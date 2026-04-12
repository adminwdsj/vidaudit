from __future__ import annotations

import os
import shutil
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from lib.common_utils import CACHE_DIR, atomic_write_json
from pipeline import run_pipeline

from .legacy_adapter import canonical_to_report_md, canonical_to_report_summary
from .runner import HermesPrerequisiteStepError, HermesRunner
from .shadow_eval import run_shadow_analysis
from .skill_registry import find_skill_for_channel

STAGE_OUTPUT_FILES = {
    "premise": ".step-00-09-premise.md",
    "story": ".step-01-01-story.md",
    "data": ".step-01-02-data.md",
    "cover": ".step-01-03-cover.md",
    "visual_pre": ".step-01-04-visual-precheck.md",
    "diagnosis": ".step-01-05-diagnosis.md",
    "scoring": ".step-01-06-scoring.md",
    "distill": ".step-03-01-distill.md",
}



def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")



def _normalize_channel(value: str | None) -> str:
    return str(value or "").strip().lower()



def _normalize_mode(value: str | None) -> str:
    mode = str(value or "off").strip().lower()
    return mode if mode in {"off", "shadow", "canary"} else "off"



def _pilot_channels_from_env(raw: str | None) -> set[str]:
    values = {
        _normalize_channel(item)
        for item in str(raw or "maizen").split(",")
        if _normalize_channel(item)
    }
    return values or {"maizen"}



def _should_use_hermes(*, channel: str, skill) -> bool:
    if skill is None:
        return False
    pilot_channels = _pilot_channels_from_env(os.environ.get("HERMES_PILOT_CHANNELS", "maizen"))
    return _normalize_channel(channel) in pilot_channels



def _build_shadow_kwargs(
    *,
    vid: str,
    channel: str,
    meta: dict[str, Any],
    cover_mode: str | None,
) -> dict[str, Any]:
    return {
        "vid": vid,
        "channel": channel,
        "meta": dict(meta or {}),
        "cache_dir": CACHE_DIR,
        "cover_mode": cover_mode,
    }



def _start_shadow_thread(**kwargs: Any) -> threading.Thread:
    worker = threading.Thread(target=run_shadow_analysis, kwargs=kwargs, daemon=True, name=f"hermes-shadow-{kwargs.get('vid') or 'unknown'}")
    worker.start()
    return worker



def _write_stage_outputs(cache_dir: Path, vid: str, result) -> None:
    steps_by_key = {str(step.key or ""): step for step in result.steps}
    for step_key, suffix in STAGE_OUTPUT_FILES.items():
        step = steps_by_key.get(step_key)
        if not step:
            continue
        output = dict(step.output or {})
        text = str(output.get("markdown") or output.get("text") or step.raw_text or "").strip()
        if not text:
            continue
        (cache_dir / f"{vid}{suffix}").write_text(text + "\n", encoding="utf-8")



def _write_pipeline_metrics(cache_dir: Path, vid: str, result) -> None:
    stage_metrics = {}
    for step in result.steps:
        stage_metrics[str(step.key or "")] = {
            "duration_ms": int(step.duration_ms or 0),
            "status": str(step.status or ""),
            "model_used": str(step.model_used or ""),
        }
    atomic_write_json(
        cache_dir / f"{vid}.pipeline_metrics.json",
        {
            "vid": vid,
            "generated_at": _now_iso(),
            "total_sec": round(sum(max(0, int(step.duration_ms or 0)) for step in result.steps) / 1000, 3),
            "stages": stage_metrics,
        },
    )



def _materialize_hermes_outputs(cache_dir: Path, vid: str, result) -> dict[str, Any]:
    report_md = canonical_to_report_md(result)
    report_summary = canonical_to_report_summary(result)

    (cache_dir / f"{vid}.report.md").write_text(report_md, encoding="utf-8")
    atomic_write_json(cache_dir / f"{vid}.report_summary.json", report_summary)
    _write_stage_outputs(cache_dir, vid, result)
    _write_pipeline_metrics(cache_dir, vid, result)

    return {
        "vid": vid,
        "architecture": str(report_summary.get("architecture") or "hermes_m0"),
        "report_path": str(cache_dir / f"{vid}.report.md"),
        "summary_path": str(cache_dir / f"{vid}.report_summary.json"),
        "score": report_summary.get("weighted"),
    }



def _backup_legacy_outputs(cache_dir: Path, vid: str) -> Path:
    backup_dir = cache_dir / vid / ".legacy_backup"
    backup_dir.mkdir(parents=True, exist_ok=True)
    for path in cache_dir.glob(f"{vid}.*"):
        if path.is_file():
            shutil.copy2(path, backup_dir / path.name)
    return backup_dir



def _run_canary_analysis(
    vid: str,
    channel: str,
    meta: dict[str, Any],
    *,
    cover_mode: str | None = None,
    distill_scoring_mode: str | None = None,
    legacy_runner=None,
    **legacy_kwargs: Any,
) -> dict[str, Any]:
    skill = find_skill_for_channel(channel)
    legacy_call = legacy_runner or run_pipeline
    if skill is None:
        return legacy_call(vid, **legacy_kwargs)

    include_scoring = str(distill_scoring_mode or "with_ops").strip().lower() != "no_ops"
    try:
        runner = HermesRunner(
            skill=skill,
            vid=vid,
            channel=channel,
            work_dir=CACHE_DIR / vid / "hermes_canary",
            extra_context={
                "cover_mode": cover_mode,
                "include_scoring": include_scoring,
                "meta": dict(meta or {}),
            },
        )
        result = runner.run()
        return _materialize_hermes_outputs(CACHE_DIR, vid, result)
    except HermesPrerequisiteStepError:
        legacy_result = legacy_call(vid, **legacy_kwargs)
        _backup_legacy_outputs(CACHE_DIR, vid)
        return legacy_result
    except Exception:
        legacy_result = legacy_call(vid, **legacy_kwargs)
        _backup_legacy_outputs(CACHE_DIR, vid)
        return legacy_result



def run_analysis(
    vid: str,
    channel: str,
    meta: dict[str, Any] | None,
    *,
    legacy_runner=None,
    **legacy_kwargs: Any,
) -> dict[str, Any]:
    normalized_channel = _normalize_channel(channel or (meta or {}).get("channel") or (meta or {}).get("uploader"))
    skill = find_skill_for_channel(normalized_channel) if normalized_channel else None
    legacy_call = legacy_runner or run_pipeline
    if not _should_use_hermes(channel=normalized_channel, skill=skill):
        return legacy_call(vid, **legacy_kwargs)

    mode = _normalize_mode(os.environ.get("HERMES_MODE", "off"))
    if mode == "off":
        return legacy_call(vid, **legacy_kwargs)

    if mode == "shadow":
        legacy_result = legacy_call(vid, **legacy_kwargs)
        _start_shadow_thread(
            **_build_shadow_kwargs(
                vid=vid,
                channel=normalized_channel,
                meta=dict(meta or {}),
                cover_mode=legacy_kwargs.get("cover_mode"),
            )
        )
        return legacy_result

    if mode == "canary":
        return _run_canary_analysis(
            vid,
            normalized_channel,
            dict(meta or {}),
            cover_mode=legacy_kwargs.get("cover_mode"),
            distill_scoring_mode=legacy_kwargs.get("distill_scoring_mode"),
            legacy_runner=legacy_call,
            **legacy_kwargs,
        )

    return run_pipeline(vid, **legacy_kwargs)


__all__ = ["run_analysis"]
