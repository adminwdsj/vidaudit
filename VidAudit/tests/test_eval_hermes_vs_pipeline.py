from __future__ import annotations

import importlib.util
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from VidAudit.hermes.contracts import CanonicalResult, CanonicalStep, DimScore, LegacyCompatBlock


BASE_DIR = Path(__file__).resolve().parent.parent
SCRIPT_PATH = BASE_DIR / "scripts" / "eval_hermes_vs_pipeline.py"
SHADOW_EVAL_PATH = BASE_DIR / "hermes" / "shadow_eval.py"
MODEL_SETTINGS_PATH = BASE_DIR / "model-settings.json"
DIMENSION_KEYS = ["G1", "G2", "B1", "L1", "R1", "M1", "M2"]


def _load_module(path: Path, module_name: str):
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载模块: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _build_hermes_result(
    *,
    anchors: dict,
    created_at: str = "2026-04-12T12:00:00Z",
    score_overrides: dict[str, float] | None = None,
    total_score: float = 6.97,
    grade: str = "B+",
) -> CanonicalResult:
    scores = {
        "G1": 7.2,
        "G2": 6.9,
        "B1": 6.8,
        "L1": 6.4,
        "R1": 6.5,
        "M1": 7.4,
        "M2": 7.1,
    }
    if score_overrides:
        scores.update(score_overrides)
    dimensions = {
        key: DimScore(score=value, evidence=f"{key}证据", comment=f"{key}点评")
        for key, value in scores.items()
    }
    steps = [
        CanonicalStep("translate", "translate", "ok", "translate-model", 1000, {"text": "字幕"}, "字幕", None),
        CanonicalStep("heatmap_anchor", "engine", "ok", "lib.anchor_scores.compute_anchor_scores", 20, anchors, None, None),
        CanonicalStep("scoring", "scoring", "ok", "scoring-model", 1800, {"text": "评分正文", "scores": scores}, "评分正文", None),
        CanonicalStep("distill", "distill", "ok", "distill-model", 2200, {"markdown": "## 主编顾问\n\n建议压短中段。"}, "## 主编顾问", None),
    ]
    return CanonicalResult(
        vid="demo_vid",
        skill_id="maizen",
        skill_version="0.1.0",
        channel="maizen",
        created_at=created_at,
        steps=steps,
        dimensions=dimensions,
        total_score=total_score,
        grade=grade,
        distill_markdown="## 主编顾问\n\n建议压短中段。",
        legacy_compat=LegacyCompatBlock(
            G1=scores["G1"],
            G2=scores["G2"],
            B1=scores["B1"],
            L1=scores["L1"],
            R1=scores["R1"],
            M1=scores["M1"],
            M2=scores["M2"],
            final_score=6.97,
            grade="B+",
            score_rows=[
                {"dim": key, "score": value, "evidence": f"{key}证据", "comment": f"{key}点评"}
                for key, value in scores.items()
            ],
        ),
    )


def _write_legacy_files(cache_dir: Path, *, include_visual_pre_stage: bool = True) -> None:
    summary_payload = {
        "vid": "demo_vid",
        "weighted": 7.2,
        "score": "A",
        "scores": {
            "G1": 7.0,
            "G2": 7.0,
            "B1": 6.8,
            "L1": 6.6,
            "R1": 6.5,
            "M1": 7.5,
            "M2": 7.0,
            "final_score": 7.2,
            "weighted": 7.2,
            "grade": "A",
        },
        "total_sec": 421.425,
    }
    stages = {
        "step_01_05_diagnosis": {"sec": 20.0},
        "step_01_06_scoring": {"sec": 30.0},
    }
    if include_visual_pre_stage:
        stages["step_01_04_visual_precheck"] = {"sec": 10.0}
    metrics_payload = {
        "vid": "demo_vid",
        "generated_at": "2026-04-12T11:59:00Z",
        "total_sec": 421.425,
        "stages": stages,
    }
    meta_payload = {
        "title": "Demo title",
        "channel": "Maizen",
        "duration": 840,
        "view_count": 123456,
        "upload_date": "20260410",
    }
    (cache_dir / "demo_vid.report_summary.json").write_text(
        json.dumps(summary_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (cache_dir / "demo_vid.pipeline_metrics.json").write_text(
        json.dumps(metrics_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (cache_dir / "demo_vid.meta.json").write_text(
        json.dumps(meta_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def test_build_eval_row_reads_legacy_and_hermes_outputs(tmp_path) -> None:
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir(parents=True)
    _write_legacy_files(cache_dir)
    anchors = {
        "G1": {"anchor": 7.0, "reason": "开场够强", "adjustable": 1.5},
        "B1": {"anchor": 6.0, "reason": "中段回报一般", "adjustable": 1.5},
        "R1": {"anchor": 6.5, "reason": "节奏基本稳", "adjustable": 1.5},
        "confidence": 0.85,
        "mode": "video",
    }
    hermes_result = _build_hermes_result(anchors=anchors)
    shadow_dir = cache_dir / "demo_vid" / "hermes_shadow"
    shadow_dir.mkdir(parents=True)
    (shadow_dir / "hermes_result.json").write_text(
        json.dumps(hermes_result.to_dict(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    module = _load_module(SCRIPT_PATH, "eval_hermes_vs_pipeline_test_row")
    module.compute_anchor_scores = lambda vid, meta: anchors

    row = module.build_eval_row(
        {
            "vid": "demo_vid",
            "channel": "maizen",
            "title": "Demo title",
            "published_at": "2026-04-10T23:39:50+00:00",
            "upload_date": "20260410",
            "kind": "video",
        },
        cache_dir=cache_dir,
        rerun_legacy_when_missing=False,
    )

    assert row["status"] == "ok"
    assert row["legacy_score"] == 7.2
    assert row["hermes_score"] == 6.97
    assert row["score_mae"] == 0.23
    assert row["dimension_avg_diff"] == 0.1
    assert row["legacy_duration_sec"] == 421.425
    assert row["hermes_duration_sec"] == 5.02
    assert row["duration_ratio"] == 0.012
    assert row["anchor_consistent"] is True
    assert row["dimension_diffs"]["G1"] == 0.2
    assert row["dimension_diffs"]["L1"] == 0.2
    assert row["failure_reason"] == ""


def test_build_eval_row_marks_missing_shadow_as_failure(tmp_path) -> None:
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir(parents=True)
    _write_legacy_files(cache_dir)

    module = _load_module(SCRIPT_PATH, "eval_hermes_vs_pipeline_test_missing")
    row = module.build_eval_row(
        {
            "vid": "demo_vid",
            "channel": "maizen",
            "title": "Demo title",
            "published_at": "2026-04-10T23:39:50+00:00",
            "upload_date": "20260410",
            "kind": "video",
        },
        cache_dir=cache_dir,
        rerun_legacy_when_missing=False,
        rerun_hermes_when_missing=False,
    )

    assert row["status"] == "failed"
    assert row["legacy_score"] == 7.2
    assert row["hermes_score"] is None
    assert row["anchor_consistent"] is False
    assert "缺少 Hermes shadow 结果" in row["failure_reason"]


def test_build_eval_row_bootstraps_missing_legacy_and_shadow_outputs(tmp_path) -> None:
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir(parents=True)
    anchors = {
        "G1": {"anchor": 7.0, "reason": "开场够强", "adjustable": 1.5},
        "B1": {"anchor": 6.0, "reason": "中段回报一般", "adjustable": 1.5},
        "R1": {"anchor": 6.5, "reason": "节奏基本稳", "adjustable": 1.5},
        "confidence": 0.85,
        "mode": "video",
    }
    hermes_result = _build_hermes_result(anchors=anchors)

    module = _load_module(SCRIPT_PATH, "eval_hermes_vs_pipeline_test_bootstrap")

    def _fake_ensure_legacy(vid: str, target_cache_dir: Path):
        assert vid == "demo_vid"
        assert target_cache_dir == cache_dir
        _write_legacy_files(target_cache_dir)
        return True, ""

    def _fake_ensure_hermes(vid: str, channel: str, meta: dict, target_cache_dir: Path, *, cover_mode=None, force=False):
        assert vid == "demo_vid"
        assert channel == "maizen"
        assert target_cache_dir == cache_dir
        shadow_dir = target_cache_dir / vid / "hermes_shadow"
        shadow_dir.mkdir(parents=True, exist_ok=True)
        (shadow_dir / "hermes_result.json").write_text(
            json.dumps(hermes_result.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return True, ""

    module._ensure_legacy_baseline = _fake_ensure_legacy
    module._ensure_hermes_shadow_result = _fake_ensure_hermes
    module.compute_anchor_scores = lambda vid, meta: anchors

    row = module.build_eval_row(
        {
            "vid": "demo_vid",
            "channel": "maizen",
            "title": "Demo title",
            "published_at": "2026-04-10T23:39:50+00:00",
            "upload_date": "20260410",
            "kind": "video",
        },
        cache_dir=cache_dir,
        rerun_legacy_when_missing=True,
        rerun_hermes_when_missing=True,
    )

    assert row["status"] == "ok"
    assert row["legacy_score"] == 7.2
    assert row["hermes_score"] == 6.97
    assert row["anchor_consistent"] is True
    assert row["failure_reason"] == ""


def test_build_eval_row_rebuilds_stale_legacy_baseline_missing_visual_pre_stage(tmp_path) -> None:
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir(parents=True)
    _write_legacy_files(cache_dir, include_visual_pre_stage=False)

    anchors = {
        "G1": {"anchor": 7.0, "reason": "开场够强", "adjustable": 1.5},
        "B1": {"anchor": 6.0, "reason": "中段回报一般", "adjustable": 1.5},
        "R1": {"anchor": 6.5, "reason": "节奏基本稳", "adjustable": 1.5},
        "confidence": 0.85,
        "mode": "video",
    }
    hermes_result = _build_hermes_result(anchors=anchors)
    shadow_dir = cache_dir / "demo_vid" / "hermes_shadow"
    shadow_dir.mkdir(parents=True, exist_ok=True)
    (shadow_dir / "hermes_result.json").write_text(
        json.dumps(hermes_result.to_dict(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    module = _load_module(SCRIPT_PATH, "eval_hermes_vs_pipeline_test_stale_legacy")
    module.compute_anchor_scores = lambda vid, meta: anchors

    rebuild_calls: list[str] = []

    def _fake_ensure_legacy(vid: str, target_cache_dir: Path):
        rebuild_calls.append(vid)
        _write_legacy_files(target_cache_dir, include_visual_pre_stage=True)
        return True, ""

    module._ensure_legacy_baseline = _fake_ensure_legacy

    row = module.build_eval_row(
        {
            "vid": "demo_vid",
            "channel": "maizen",
            "title": "Demo title",
            "published_at": "2026-04-10T23:39:50+00:00",
            "upload_date": "20260410",
            "kind": "video",
        },
        cache_dir=cache_dir,
        rerun_legacy_when_missing=True,
        rerun_hermes_when_missing=False,
    )

    assert rebuild_calls == ["demo_vid"]
    assert row["status"] == "ok"
    assert row["legacy_score"] == 7.2
    assert row["hermes_score"] == 6.97
    refreshed_metrics = json.loads((cache_dir / "demo_vid.pipeline_metrics.json").read_text(encoding="utf-8"))
    assert "step_01_04_visual_precheck" in refreshed_metrics["stages"]


def test_ensure_legacy_baseline_rebuilds_when_visual_pre_stage_missing(tmp_path, monkeypatch) -> None:
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir(parents=True)
    _write_legacy_files(cache_dir, include_visual_pre_stage=False)

    module = _load_module(SCRIPT_PATH, "eval_hermes_vs_pipeline_test_ensure_refresh")

    def _fake_subprocess_run(command, cwd, env, capture_output, text):
        _write_legacy_files(cache_dir, include_visual_pre_stage=True)

        class _Result:
            returncode = 0
            stdout = "ok"
            stderr = ""

        return _Result()

    monkeypatch.setattr(module.subprocess, "run", _fake_subprocess_run)

    ok, error = module._ensure_legacy_baseline("demo_vid", cache_dir)

    assert ok is True
    assert error == ""
    refreshed_metrics = json.loads((cache_dir / "demo_vid.pipeline_metrics.json").read_text(encoding="utf-8"))
    assert "step_01_04_visual_precheck" in refreshed_metrics["stages"]


def test_build_eval_row_rebuilds_stale_hermes_shadow_after_legacy_refresh(tmp_path) -> None:
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir(parents=True)
    _write_legacy_files(cache_dir, include_visual_pre_stage=False)

    anchors = {
        "G1": {"anchor": 7.0, "reason": "开场够强", "adjustable": 1.5},
        "B1": {"anchor": 6.0, "reason": "中段回报一般", "adjustable": 1.5},
        "R1": {"anchor": 6.5, "reason": "节奏基本稳", "adjustable": 1.5},
        "confidence": 0.85,
        "mode": "video",
    }
    stale_hermes_result = _build_hermes_result(
        anchors=anchors,
        created_at="2026-04-12T12:00:00Z",
        score_overrides={"R1": 3.0},
        total_score=6.47,
    )
    fresh_hermes_result = _build_hermes_result(
        anchors=anchors,
        created_at="2026-04-12T12:10:00Z",
        score_overrides={"R1": 6.5},
        total_score=6.97,
    )
    shadow_dir = cache_dir / "demo_vid" / "hermes_shadow"
    shadow_dir.mkdir(parents=True, exist_ok=True)
    (shadow_dir / "hermes_result.json").write_text(
        json.dumps(stale_hermes_result.to_dict(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    module = _load_module(SCRIPT_PATH, "eval_hermes_vs_pipeline_test_stale_hermes")
    module.compute_anchor_scores = lambda vid, meta: anchors

    rebuild_legacy_calls: list[str] = []
    rebuild_hermes_calls: list[str] = []

    def _fake_ensure_legacy(vid: str, target_cache_dir: Path):
        rebuild_legacy_calls.append(vid)
        _write_legacy_files(target_cache_dir, include_visual_pre_stage=True)
        return True, ""

    def _fake_ensure_hermes(vid: str, channel: str, meta: dict, target_cache_dir: Path, *, cover_mode=None, force=False):
        rebuild_hermes_calls.append(vid)
        target_shadow_dir = target_cache_dir / vid / "hermes_shadow"
        target_shadow_dir.mkdir(parents=True, exist_ok=True)
        (target_shadow_dir / "hermes_result.json").write_text(
            json.dumps(fresh_hermes_result.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return True, ""

    module._ensure_legacy_baseline = _fake_ensure_legacy
    module._ensure_hermes_shadow_result = _fake_ensure_hermes

    row = module.build_eval_row(
        {
            "vid": "demo_vid",
            "channel": "maizen",
            "title": "Demo title",
            "published_at": "2026-04-10T23:39:50+00:00",
            "upload_date": "20260410",
            "kind": "video",
        },
        cache_dir=cache_dir,
        rerun_legacy_when_missing=True,
        rerun_hermes_when_missing=True,
    )

    assert rebuild_legacy_calls == ["demo_vid"]
    assert rebuild_hermes_calls == ["demo_vid"]
    assert row["status"] == "ok"
    assert row["hermes_score"] == 6.97
    assert row["dimension_diffs"]["R1"] == 0.0


def test_build_eval_row_rebuilds_stale_hermes_shadow_when_runtime_dependencies_change(tmp_path) -> None:
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir(parents=True)
    _write_legacy_files(cache_dir)

    anchors = {
        "G1": {"anchor": 7.0, "reason": "开场够强", "adjustable": 1.5},
        "B1": {"anchor": 6.0, "reason": "中段回报一般", "adjustable": 1.5},
        "R1": {"anchor": 6.5, "reason": "节奏基本稳", "adjustable": 1.5},
        "confidence": 0.85,
        "mode": "video",
    }
    stale_hermes_result = _build_hermes_result(
        anchors=anchors,
        created_at="2026-04-12T12:00:00Z",
        score_overrides={"R1": 3.0},
        total_score=6.47,
    )
    fresh_hermes_result = _build_hermes_result(
        anchors=anchors,
        created_at="2026-04-12T12:10:00Z",
        score_overrides={"R1": 6.5},
        total_score=7.11,
    )
    shadow_dir = cache_dir / "demo_vid" / "hermes_shadow"
    shadow_dir.mkdir(parents=True, exist_ok=True)
    shadow_result_path = shadow_dir / "hermes_result.json"
    shadow_result_path.write_text(
        json.dumps(stale_hermes_result.to_dict(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    runtime_dependency = tmp_path / "runtime_dependency.py"
    runtime_dependency.write_text("# newer runtime dependency\n", encoding="utf-8")
    newer_mtime = shadow_result_path.stat().st_mtime + 5
    os.utime(runtime_dependency, (newer_mtime, newer_mtime))

    module = _load_module(SCRIPT_PATH, "eval_hermes_vs_pipeline_test_runtime_dependency_refresh")
    module.compute_anchor_scores = lambda vid, meta: anchors
    module._hermes_runtime_dependency_paths = lambda channel: [runtime_dependency]

    rebuild_hermes_calls: list[tuple[str, bool]] = []

    def _fake_ensure_hermes(vid: str, channel: str, meta: dict, target_cache_dir: Path, *, cover_mode=None, force=False):
        rebuild_hermes_calls.append((vid, force))
        target_shadow_dir = target_cache_dir / vid / "hermes_shadow"
        target_shadow_dir.mkdir(parents=True, exist_ok=True)
        (target_shadow_dir / "hermes_result.json").write_text(
            json.dumps(fresh_hermes_result.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return True, ""

    module._ensure_hermes_shadow_result = _fake_ensure_hermes

    row = module.build_eval_row(
        {
            "vid": "demo_vid",
            "channel": "maizen",
            "title": "Demo title",
            "published_at": "2026-04-10T23:39:50+00:00",
            "upload_date": "20260410",
            "kind": "video",
        },
        cache_dir=cache_dir,
        rerun_legacy_when_missing=False,
        rerun_hermes_when_missing=True,
    )

    assert rebuild_hermes_calls == [("demo_vid", True)]
    assert row["status"] == "ok"
    assert row["hermes_score"] == 7.11
    assert row["dimension_diffs"]["R1"] == 0.0


def test_build_eval_row_rebuilds_failed_hermes_shadow_even_when_file_is_fresh(tmp_path) -> None:
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir(parents=True)
    _write_legacy_files(cache_dir)

    anchors = {
        "G1": {"anchor": 7.0, "reason": "开场够强", "adjustable": 1.5},
        "B1": {"anchor": 6.0, "reason": "中段回报一般", "adjustable": 1.5},
        "R1": {"anchor": 6.5, "reason": "节奏基本稳", "adjustable": 1.5},
        "confidence": 0.85,
        "mode": "video",
    }
    failed_hermes_result = _build_hermes_result(
        anchors=anchors,
        created_at="2026-04-12T12:10:00Z",
        total_score=None,
        grade="",
    )
    failed_hermes_result.steps[2] = CanonicalStep(
        "scoring",
        "scoring",
        "error",
        "",
        0,
        {},
        None,
        "HTTP Error 500: Internal Server Error",
    )
    failed_hermes_result.steps[3] = CanonicalStep(
        "distill",
        "distill",
        "skipped",
        "",
        0,
        {},
        None,
        "上游缺失: scoring_out",
    )
    for key in DIMENSION_KEYS:
        failed_hermes_result.dimensions[key] = DimScore(score=None, evidence=None, comment=None)
    failed_hermes_result.legacy_compat = LegacyCompatBlock(
        G1=None,
        G2=None,
        B1=None,
        L1=None,
        R1=None,
        M1=None,
        M2=None,
        final_score=None,
        grade=None,
        score_rows=[
            {"dim": key, "score": None, "evidence": None, "comment": None}
            for key in DIMENSION_KEYS
        ],
    )
    shadow_dir = cache_dir / "demo_vid" / "hermes_shadow"
    shadow_dir.mkdir(parents=True, exist_ok=True)
    (shadow_dir / "hermes_result.json").write_text(
        json.dumps(failed_hermes_result.to_dict(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    fresh_hermes_result = _build_hermes_result(
        anchors=anchors,
        created_at="2026-04-12T12:12:00Z",
        total_score=7.11,
    )

    module = _load_module(SCRIPT_PATH, "eval_hermes_vs_pipeline_test_failed_shadow_refresh")
    module.compute_anchor_scores = lambda vid, meta: anchors

    rebuild_hermes_calls: list[tuple[str, bool]] = []

    def _fake_ensure_hermes(vid: str, channel: str, meta: dict, target_cache_dir: Path, *, cover_mode=None, force=False):
        rebuild_hermes_calls.append((vid, force))
        target_shadow_dir = target_cache_dir / vid / "hermes_shadow"
        target_shadow_dir.mkdir(parents=True, exist_ok=True)
        (target_shadow_dir / "hermes_result.json").write_text(
            json.dumps(fresh_hermes_result.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return True, ""

    module._ensure_hermes_shadow_result = _fake_ensure_hermes

    row = module.build_eval_row(
        {
            "vid": "demo_vid",
            "channel": "maizen",
            "title": "Demo title",
            "published_at": "2026-04-10T23:39:50+00:00",
            "upload_date": "20260410",
            "kind": "video",
        },
        cache_dir=cache_dir,
        rerun_legacy_when_missing=False,
        rerun_hermes_when_missing=True,
    )

    assert rebuild_hermes_calls == [("demo_vid", True)]
    assert row["status"] == "ok"
    assert row["hermes_score"] == 7.11
    assert row["failure_reason"] == ""


def test_ensure_hermes_shadow_result_force_failure_keeps_existing_result(tmp_path, monkeypatch) -> None:
    cache_dir = tmp_path / "cache"
    shadow_dir = cache_dir / "demo_vid" / "hermes_shadow"
    shadow_dir.mkdir(parents=True)
    shadow_result_path = shadow_dir / "hermes_result.json"
    existing_payload = {"created_at": "2026-04-12T12:00:00Z", "total_score": 6.47}
    shadow_result_path.write_text(json.dumps(existing_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    module = _load_module(SCRIPT_PATH, "eval_hermes_vs_pipeline_test_preserve_force_failure")

    def _fake_subprocess_run(command, cwd, env, capture_output, text):
        class _Result:
            returncode = 1
            stdout = ""
            stderr = "network boom"

        return _Result()

    monkeypatch.setattr(module.subprocess, "run", _fake_subprocess_run)

    ok, error = module._ensure_hermes_shadow_result(
        "demo_vid",
        "maizen",
        {},
        cache_dir,
        cover_mode="v10_5",
        force=True,
    )

    assert ok is False
    assert "Hermes shadow 补跑失败" in error
    assert shadow_result_path.exists()
    assert json.loads(shadow_result_path.read_text(encoding="utf-8")) == existing_payload


def test_ensure_hermes_shadow_result_force_success_without_refresh_fails_and_keeps_old_file(tmp_path, monkeypatch) -> None:
    cache_dir = tmp_path / "cache"
    shadow_dir = cache_dir / "demo_vid" / "hermes_shadow"
    shadow_dir.mkdir(parents=True)
    shadow_result_path = shadow_dir / "hermes_shadow" / ".."
    shadow_result_path = shadow_dir / "hermes_result.json"
    existing_payload = {"created_at": "2026-04-12T12:00:00Z", "total_score": 6.47}
    shadow_result_path.write_text(json.dumps(existing_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    module = _load_module(SCRIPT_PATH, "eval_hermes_vs_pipeline_test_require_refresh")

    def _fake_subprocess_run(command, cwd, env, capture_output, text):
        class _Result:
            returncode = 0
            stdout = "ok"
            stderr = ""

        return _Result()

    monkeypatch.setattr(module.subprocess, "run", _fake_subprocess_run)

    ok, error = module._ensure_hermes_shadow_result(
        "demo_vid",
        "maizen",
        {},
        cache_dir,
        cover_mode="v10_5",
        force=True,
    )

    assert ok is False
    assert "仍未刷新 hermes_result.json" in error
    assert shadow_result_path.exists()
    assert json.loads(shadow_result_path.read_text(encoding="utf-8")) == existing_payload


def test_build_eval_row_marks_hermes_step_errors_as_failure(tmp_path) -> None:
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir(parents=True)
    _write_legacy_files(cache_dir)
    anchors = {
        "G1": {"anchor": 7.0, "reason": "开场够强", "adjustable": 1.5},
        "B1": {"anchor": 6.0, "reason": "中段回报一般", "adjustable": 1.5},
        "R1": {"anchor": 6.5, "reason": "节奏基本稳", "adjustable": 1.5},
        "confidence": 0.85,
        "mode": "video",
    }
    hermes_result = _build_hermes_result(anchors=anchors)
    hermes_result.steps.insert(
        1,
        CanonicalStep("premise", "premise", "error", "", 0, {}, None, "upstream failed"),
    )
    shadow_dir = cache_dir / "demo_vid" / "hermes_shadow"
    shadow_dir.mkdir(parents=True)
    (shadow_dir / "hermes_result.json").write_text(
        json.dumps(hermes_result.to_dict(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    module = _load_module(SCRIPT_PATH, "eval_hermes_vs_pipeline_test_step_errors")
    module.compute_anchor_scores = lambda vid, meta: anchors

    row = module.build_eval_row(
        {
            "vid": "demo_vid",
            "channel": "maizen",
            "title": "Demo title",
            "published_at": "2026-04-10T23:39:50+00:00",
            "upload_date": "20260410",
            "kind": "video",
        },
        cache_dir=cache_dir,
        rerun_legacy_when_missing=False,
        rerun_hermes_when_missing=False,
    )

    assert row["status"] == "failed"
    assert row["hermes_score"] == 6.97
    assert "premise" in row["failure_reason"]
    assert "upstream failed" in row["failure_reason"]


def test_run_shadow_analysis_marks_step_errors_as_failed(tmp_path) -> None:
    module = _load_module(SHADOW_EVAL_PATH, "VidAudit.hermes.shadow_eval_test_step_errors")

    anchors = {
        "G1": {"anchor": 7.0, "reason": "开场够强", "adjustable": 1.5},
        "B1": {"anchor": 6.0, "reason": "中段回报一般", "adjustable": 1.5},
        "R1": {"anchor": 6.5, "reason": "节奏基本稳", "adjustable": 1.5},
        "confidence": 0.85,
        "mode": "video",
    }
    hermes_result = _build_hermes_result(anchors=anchors, total_score=7.25, grade="A")
    hermes_result.steps.insert(
        1,
        CanonicalStep("story", "story", "error", "", 0, {}, None, "HTTP 502"),
    )

    class _FakeRunner:
        def __init__(self, **kwargs):
            pass

        def run(self):
            return hermes_result

    class _FakeSkill:
        meta = {"id": "maizen"}

    module.find_skill_for_channel = lambda channel: _FakeSkill()
    module.HermesRunner = _FakeRunner

    payload = module.run_shadow_analysis(
        "demo_vid",
        "maizen",
        meta={"title": "Demo title"},
        cache_dir=tmp_path / "cache",
        cover_mode="v10_5",
    )

    assert payload["status"] == "failed"
    assert payload["hermes_score"] == 7.25
    assert "story" in payload["error"]
    assert "HTTP 502" in payload["error"]


def test_build_summary_computes_thresholds_and_output_paths(tmp_path) -> None:
    module = _load_module(SCRIPT_PATH, "eval_hermes_vs_pipeline_test_summary")
    output_dir = tmp_path / "bench_compare"
    holdout_path = tmp_path / "hermes_holdout.json"
    holdout_path.write_text("[]", encoding="utf-8")

    rows = [
        {
            "vid": "demo_vid_1",
            "status": "ok",
            "score_mae": 0.23,
            "dimension_avg_diff": 0.1,
            "anchor_consistent": True,
            "legacy_duration_sec": 400.0,
            "hermes_duration_sec": 320.0,
            "failure_reason": "",
        },
        {
            "vid": "demo_vid_2",
            "status": "failed",
            "score_mae": None,
            "dimension_avg_diff": None,
            "anchor_consistent": False,
            "legacy_duration_sec": 500.0,
            "hermes_duration_sec": 0.0,
            "failure_reason": "缺少 Hermes shadow 结果",
        },
    ]

    summary = module.build_summary(
        rows,
        channel="maizen",
        holdout_path=holdout_path,
        cache_dir=tmp_path / "cache",
        output_dir=output_dir,
        limit=15,
        generated_at="2026-04-12T12:30:00Z",
    )

    assert summary["channel"] == "maizen"
    assert summary["row_count"] == 2
    assert summary["score_mae_mean"] == 0.23
    assert summary["dimension_avg_diff_mean"] == 0.1
    assert summary["anchor_consistency_rate"] == 0.5
    assert summary["failure_rate"] == 0.5
    assert summary["duration_ratio"] == 0.356
    assert summary["checks"]["score_mae_passed"] is True
    assert summary["checks"]["dimension_consistency_passed"] is True
    assert summary["checks"]["anchor_consistency_passed"] is False
    assert summary["checks"]["failure_rate_passed"] is False
    assert summary["checks"]["duration_ratio_passed"] is True
    assert summary["checks"]["all_passed"] is False
    assert summary["output_markdown_path"].startswith(str(output_dir))
    assert summary["output_json_path"].startswith(str(output_dir))
    assert summary["output_markdown_path"].endswith(".md")
    assert summary["output_json_path"].endswith(".json")


def test_hermes_runtime_dependency_paths_include_model_settings() -> None:
    module = _load_module(SCRIPT_PATH, "eval_hermes_vs_pipeline_test_model_settings_dependency")

    dependency_paths = module._hermes_runtime_dependency_paths("maizen")

    assert MODEL_SETTINGS_PATH in dependency_paths


def test_parse_utc_datetime_treats_naive_timestamp_as_local_time() -> None:
    module = _load_module(SCRIPT_PATH, "eval_hermes_vs_pipeline_test_parse_local_naive")

    parsed = module._parse_utc_datetime("2026-04-15T00:09:40.227863")
    expected = datetime(2026, 4, 15, 0, 9, 40, 227863, tzinfo=timezone(timedelta(hours=8))).astimezone(timezone.utc)

    assert parsed == expected


def test_hermes_shadow_needs_refresh_does_not_misjudge_same_generation_when_legacy_timestamp_is_naive(tmp_path) -> None:
    module = _load_module(SCRIPT_PATH, "eval_hermes_vs_pipeline_test_same_generation_naive_legacy")
    module._hermes_runtime_dependency_paths = lambda _channel: []

    report_summary_path = tmp_path / "demo_vid.report_summary.json"
    pipeline_metrics_path = tmp_path / "demo_vid.pipeline_metrics.json"
    hermes_result_path = tmp_path / "demo_vid.hermes_result.json"

    report_summary_path.write_text("{}", encoding="utf-8")
    pipeline_metrics_path.write_text("{}", encoding="utf-8")
    hermes_result_path.write_text("{}", encoding="utf-8")

    hermes_result_path.touch()
    os.utime(hermes_result_path, (1_000_000, 1_000_000))
    report_summary_path.touch()
    os.utime(report_summary_path, (900_000, 900_000))
    pipeline_metrics_path.touch()
    os.utime(pipeline_metrics_path, (900_000, 900_000))

    needs_refresh = module._hermes_shadow_needs_refresh(
        {"generated_at": "2026-04-15T00:09:40.227863"},
        {"generated_at": "2026-04-15T00:09:40.223853"},
        {"created_at": "2026-04-14T17:49:37Z", "total_score": 7.0, "steps": [], "status": "ok"},
        channel="maizen",
        report_summary_path=report_summary_path,
        pipeline_metrics_path=pipeline_metrics_path,
        hermes_result_path=hermes_result_path,
    )

    assert needs_refresh is False


def test_hermes_shadow_needs_refresh_when_model_settings_change(tmp_path) -> None:
    module = _load_module(SCRIPT_PATH, "eval_hermes_vs_pipeline_test_model_settings_refresh")

    report_summary_path = tmp_path / "demo_vid.report_summary.json"
    pipeline_metrics_path = tmp_path / "demo_vid.pipeline_metrics.json"
    hermes_result_path = tmp_path / "demo_vid.hermes_result.json"

    report_summary_path.write_text("{}", encoding="utf-8")
    pipeline_metrics_path.write_text("{}", encoding="utf-8")
    hermes_result_path.write_text("{}", encoding="utf-8")

    hermes_result_path.touch()
    os.utime(hermes_result_path, (1_000_000, 1_000_000))
    report_summary_path.touch()
    os.utime(report_summary_path, (900_000, 900_000))
    pipeline_metrics_path.touch()
    os.utime(pipeline_metrics_path, (900_000, 900_000))

    original_stat = MODEL_SETTINGS_PATH.stat()
    try:
        MODEL_SETTINGS_PATH.touch()
        os.utime(MODEL_SETTINGS_PATH, (1_100_000, 1_100_000))
        needs_refresh = module._hermes_shadow_needs_refresh(
            {},
            {},
            {"created_at": "2026-04-12T12:00:00Z", "total_score": 7.0, "steps": [], "status": "ok"},
            channel="maizen",
            report_summary_path=report_summary_path,
            pipeline_metrics_path=pipeline_metrics_path,
            hermes_result_path=hermes_result_path,
        )
    finally:
        os.utime(MODEL_SETTINGS_PATH, (original_stat.st_atime, original_stat.st_mtime))

    assert needs_refresh is True
