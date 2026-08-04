from __future__ import annotations

import importlib.util
import json
import threading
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


def test_completed_task_public_fields_refresh_stale_artifact_summary(monkeypatch, tmp_path):
    module = _load_module(ROOT / "serve_settings.py", "serve_settings_task_completed_artifacts_test")

    monkeypatch.setattr(module, "CACHE_DIR", tmp_path)
    vid = "completed_text"
    (tmp_path / f"{vid}.report.md").write_text("# report\n", encoding="utf-8")
    (tmp_path / f"{vid}.report_summary.json").write_text("{}\n", encoding="utf-8")
    (tmp_path / f"{vid}.meta.json").write_text("{}\n", encoding="utf-8")
    (tmp_path / f"{vid}.pipeline_metrics.json").write_text("{}\n", encoding="utf-8")
    task = {
        "task_id": "task-completed",
        "vid": vid,
        "type": "text",
        "status": "completed",
        "stage": "completed",
        "progress": 100,
        "error": "",
        "artifact_summary": {
            "report_ready": False,
            "summary_ready": False,
            "meta_ready": False,
            "pipeline_metrics_ready": False,
            "translation_metrics_ready": False,
            "stage_results": [],
        },
    }

    public = module._build_task_public_fields(task)

    assert public["artifact_summary"]["report_ready"] is True
    assert public["artifact_summary"]["summary_ready"] is True
    assert public["artifact_summary"]["meta_ready"] is True
    assert public["artifact_incomplete"] is False
    assert public["can_retry_pipeline"] is False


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



def test_record_task_request_updates_summary_and_public_fields(monkeypatch, tmp_path):
    monkeypatch.setenv("VIDAUDIT_CACHE_DIR", str(tmp_path / "cache"))
    module = _load_module(ROOT / "serve_settings.py", "serve_settings_task_requests_test")

    cache_dir = tmp_path / "cache"
    task_requests_dir = cache_dir / "task_requests"
    cache_dir.mkdir(parents=True, exist_ok=True)
    task_requests_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(module, "CACHE_DIR", cache_dir)
    monkeypatch.setattr(module, "TASKS_FILE", cache_dir / "tasks.json")
    monkeypatch.setattr(module, "TASK_REQUESTS_DIR", task_requests_dir)

    task = {
        "task_id": "task-requests",
        "vid": "demo_vid",
        "title": "Demo task",
        "type": "video",
        "status": "running",
        "stage": "step-01-06-scoring",
        "progress": 80,
        "error": "",
        "artifact_summary": {
            "report_ready": False,
            "summary_ready": False,
            "meta_ready": True,
            "pipeline_metrics_ready": True,
            "translation_metrics_ready": True,
            "stage_results": [],
        },
    }
    task.update(module._build_task_public_fields(task))

    with module._task_lock:
        module._task_loaded = True
        module._tasks = [task]
        module._task_map = {task["task_id"]: task}

    running_payload = module._record_task_request(
        task["task_id"],
        {
            "request_id": "req-1",
            "status": "running",
            "stage": "step-01-06-scoring",
            "started_at": "2026-04-05T10:00:00Z",
            "updated_at": "2026-04-05T10:00:01Z",
            "system_prompt": "system prompt",
            "user_prompt": "user prompt",
        },
        task=task,
    )

    assert running_payload is not None
    assert running_payload["summary"] == {"total": 1, "running": 1, "completed": 0, "failed": 0}

    public_after_running = module._get_task(task["task_id"])
    assert public_after_running is not None
    assert public_after_running["request_summary"] == {"total": 1, "running": 1, "completed": 0, "failed": 0}
    assert public_after_running["has_request_details"] is True
    assert public_after_running["last_request_at"] == "2026-04-05T10:00:01Z"

    completed_payload = module._record_task_request(
        task["task_id"],
        {
            "request_id": "req-1",
            "status": "completed",
            "stage": "step-01-06-scoring",
            "started_at": "2026-04-05T10:00:00Z",
            "updated_at": "2026-04-05T10:00:06Z",
            "finished_at": "2026-04-05T10:00:06Z",
            "response_text": "done",
        },
        task=task,
    )

    assert completed_payload is not None
    assert completed_payload["summary"] == {"total": 1, "running": 0, "completed": 1, "failed": 0}

    stored_payload = module._get_task_requests(task["task_id"], task)
    assert stored_payload["summary"] == {"total": 1, "running": 0, "completed": 1, "failed": 0}
    assert len(stored_payload["requests"]) == 1
    assert stored_payload["requests"][0]["response_text"] == "done"



def test_run_task_pipeline_isolates_logs_between_concurrent_tasks(monkeypatch, tmp_path):
    monkeypatch.setenv("VIDAUDIT_CACHE_DIR", str(tmp_path / "cache"))
    module = _load_module(ROOT / "serve_settings.py", "serve_settings_task_log_isolation_test")

    cache_dir = tmp_path / "cache"
    task_requests_dir = cache_dir / "task_requests"
    cache_dir.mkdir(parents=True, exist_ok=True)
    task_requests_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(module, "CACHE_DIR", cache_dir)
    monkeypatch.setattr(module, "TASKS_FILE", cache_dir / "tasks.json")
    monkeypatch.setattr(module, "TASK_REQUESTS_DIR", task_requests_dir)
    monkeypatch.setattr(module, "_broadcast_task_event", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(module, "_sync_frontend_assets_for_vid", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(module, "_verify_synced_report_bundle", lambda *_args, **_kwargs: None)

    task_a_ready = threading.Event()
    allow_task_a_print = threading.Event()

    def fake_run_pipeline(vid: str, **_kwargs):
        if vid == "vid_a":
            task_a_ready.set()
            assert allow_task_a_print.wait(timeout=2)
            print("task-log::vid_a")
            return

        assert task_a_ready.wait(timeout=2)
        print("task-log::vid_b")
        allow_task_a_print.set()

    monkeypatch.setattr(module, "run_pipeline", fake_run_pipeline)

    task_a = module._create_task(vid="vid_a", task_type="video", title="Task A")
    task_b = module._create_task(vid="vid_b", task_type="video", title="Task B")

    thread_a = threading.Thread(target=module._run_task_pipeline, args=(task_a["task_id"],))
    thread_b = threading.Thread(target=module._run_task_pipeline, args=(task_b["task_id"],))

    thread_a.start()
    assert task_a_ready.wait(timeout=2)
    thread_b.start()

    thread_a.join(timeout=5)
    thread_b.join(timeout=5)

    assert not thread_a.is_alive()
    assert not thread_b.is_alive()

    logs_a = module._get_task(task_a["task_id"])["logs"]
    logs_b = module._get_task(task_b["task_id"])["logs"]

    assert any("task-log::vid_a" in line for line in logs_a)
    assert any("task-log::vid_b" in line for line in logs_b)
    assert all("task-log::vid_b" not in line for line in logs_a)
    assert all("task-log::vid_a" not in line for line in logs_b)



def test_bulk_rerun_current_list_skips_active_vids_and_keeps_text_defaults(monkeypatch, tmp_path):
    monkeypatch.setenv("VIDAUDIT_CACHE_DIR", str(tmp_path / "cache"))
    module = _load_module(ROOT / "serve_settings.py", "serve_settings_bulk_rerun_test")

    reports_dir = tmp_path / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(module, "REPORTS_DIR", reports_dir)

    manifest = {
        "videos": [
            {"vid": "video_active", "title": "Active video"},
            {"vid": "txt_case_1", "title": "Text case", "content_kind": "text"},
            {"vid": "txt_case_1", "title": "Duplicate text", "content_kind": "text"},
            {"vid": "video_missing", "title": "Missing report"},
        ]
    }
    (reports_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    (reports_dir / "video_active.report.md").write_text("# active\n", encoding="utf-8")
    (reports_dir / "txt_case_1.report.md").write_text("# text\n", encoding="utf-8")

    active_task = {"task_id": "task-active", "vid": "video_active", "status": "running"}
    with module._task_lock:
        module._task_loaded = True
        module._tasks = [active_task]
        module._task_map = {active_task["task_id"]: active_task}

    created_calls: list[dict] = []
    created_by_id: dict[str, dict] = {}
    enqueued_task_ids: list[str] = []

    def fake_create_task(**kwargs):
        created_calls.append(dict(kwargs))
        task_id = f"created-{len(created_calls)}"
        task = {
            "task_id": task_id,
            "vid": kwargs["vid"],
            "title": kwargs["title"],
            "type": kwargs["task_type"],
            "status": "queued",
            "stage": "queued",
            "progress": 0,
            "error": "",
        }
        created_by_id[task_id] = task
        return task

    def fake_update_task(task_id: str, **changes):
        task = created_by_id[task_id]
        task.update(changes)
        return task

    monkeypatch.setattr(module, "_create_task", fake_create_task)
    monkeypatch.setattr(module, "_update_task", fake_update_task)
    monkeypatch.setattr(module, "_enqueue_task", lambda task_id: enqueued_task_ids.append(task_id))

    payload = module._bulk_rerun_current_list()

    assert payload["total"] == 2
    assert payload["created"] == 1
    assert payload["skipped"] == 1
    assert len(payload["tasks"]) == 1
    assert enqueued_task_ids == ["created-1"]
    assert created_calls == [
        {
            "vid": "txt_case_1",
            "task_type": "text",
            "title": "Text case",
            "source_type": "paste",
            "task_kind": "business",
            "visibility": "default",
            "created_by": "ops_bulk_rerun",
        }
    ]
    assert payload["tasks"][0]["line"] == "由 /ops 批量重跑创建，等待进入队列"
