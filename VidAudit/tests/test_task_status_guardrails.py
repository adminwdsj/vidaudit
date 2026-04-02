from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_module(path: Path, module_name: str):
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载模块: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_task_public_fields_mark_incomplete_completed_as_pipeline_retry(monkeypatch, tmp_path):
    module = _load_module(ROOT / "serve_settings.py", "serve_settings_task_guardrails_test")

    monkeypatch.setattr(module, "CACHE_DIR", tmp_path)
    task = {
        "task_id": "task-1",
        "vid": "demo_vid",
        "type": "video",
        "status": "completed",
        "stage": "completed",
        "progress": 100,
        "error": "",
        "artifact_summary": {
            "report_ready": True,
            "summary_ready": False,
            "meta_ready": True,
            "pipeline_metrics_ready": True,
            "translation_metrics_ready": True,
            "stage_results": [],
        },
    }

    public = module._build_task_public_fields(task)

    assert public["can_retry_pipeline"] is True
    assert public["can_retry_sync"] is False
    assert public["artifact_summary"]["summary_ready"] is False


def test_task_public_fields_failed_sync_allows_retry_sync_and_pipeline(monkeypatch, tmp_path):
    module = _load_module(ROOT / "serve_settings.py", "serve_settings_task_sync_retry_test")

    monkeypatch.setattr(module, "CACHE_DIR", tmp_path)
    task = {
        "task_id": "task-sync",
        "vid": "demo_vid",
        "type": "video",
        "status": "failed",
        "stage": "sync_assets",
        "progress": 99,
        "error": "同步后缺少摘要: demo_vid.report_summary.json",
        "artifact_summary": {
            "report_ready": True,
            "summary_ready": True,
            "meta_ready": True,
            "stage_results": [{"stage": "step-01-03-cover", "path": "/x", "size": 1}],
        },
    }

    public = module._build_task_public_fields(task)

    assert public["can_retry_sync"] is True
    assert public["can_retry_pipeline"] is True



def test_task_public_fields_expose_failed_stage_and_incomplete_flag(monkeypatch, tmp_path):
    module = _load_module(ROOT / "serve_settings.py", "serve_settings_task_failed_stage_test")

    monkeypatch.setattr(module, "CACHE_DIR", tmp_path)
    task = {
        "task_id": "task-2",
        "vid": "demo_vid",
        "status": "failed",
        "stage": "step-01-03-cover",
        "failed_stage": "step-01-03-cover",
        "progress": 95,
        "error": "封面分析失败[v10_5]: 429 upstream timeout",
        "error_code": "pipeline_failed",
        "artifact_summary": {
            "report_ready": False,
            "summary_ready": False,
            "meta_ready": True,
            "pipeline_metrics_ready": True,
            "translation_metrics_ready": True,
            "stage_results": [],
        },
    }

    public = module._build_task_public_fields(task)

    assert public["failed_stage"] == "step-01-03-cover"
    assert public["artifact_incomplete"] is True
    assert public["can_retry_sync"] is False



def test_verify_synced_report_requires_summary_and_meta(monkeypatch, tmp_path):
    module = _load_module(ROOT / "serve_settings.py", "serve_settings_task_verify_test")

    reports_dir = tmp_path / "reports"
    reports_dir.mkdir(parents=True)
    monkeypatch.setattr(module, "REPORTS_DIR", reports_dir)

    vid = "demo_vid"
    (reports_dir / f"{vid}.report.md").write_text("# report\n", encoding="utf-8")

    try:
        module._verify_synced_report_bundle(vid, task_type="video")
    except RuntimeError as exc:
        assert "同步后缺少摘要" in str(exc)
    else:
        raise AssertionError("缺少 report_summary.json 时不应通过完成校验")



def test_pipeline_retryable_marks_chinese_timeout_as_transient():
    source = (ROOT / "pipeline.py").read_text(encoding="utf-8")
    assert '"重试循环总耗时超过"' in source
