from __future__ import annotations

import importlib.util
import threading
import time
from pathlib import Path


def _load_module(path: Path, module_name: str):
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载模块: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_serve_settings_reads_reports_dir_from_env_file(monkeypatch, tmp_path):
    base_dir = Path(__file__).resolve().parent.parent
    reports_dir = tmp_path / "reports"
    env_file = tmp_path / ".env"
    reports_dir.mkdir(parents=True)
    env_file.write_text(f"REPORTS_DIR={reports_dir}\n", encoding="utf-8")

    monkeypatch.delenv("REPORTS_DIR", raising=False)
    monkeypatch.setenv("VIDAUDIT_ENV_FILE", str(env_file))

    module = _load_module(base_dir / "serve_settings.py", "serve_settings_test")
    resolved = module._resolve_path_env("REPORTS_DIR", Path("/tmp/default-reports"))

    assert resolved == reports_dir


def test_run_task_pipeline_keeps_logs_isolated_between_tasks(monkeypatch, tmp_path):
    base_dir = Path(__file__).resolve().parent.parent
    monkeypatch.setenv("VIDAUDIT_CACHE_DIR", str(tmp_path / "cache"))
    module = _load_module(base_dir / "serve_settings.py", "serve_settings_log_isolation_test")

    task_a = module._create_task(vid="vid_a", task_type="video", title="Task A")
    task_b = module._create_task(vid="vid_b", task_type="video", title="Task B")

    started = threading.Barrier(2)
    release = threading.Event()

    def fake_run_pipeline(vid: str, **kwargs):
        print(f"pipeline-start-{vid}", flush=True)
        started.wait(timeout=2)
        release.wait(timeout=2)
        print(f"pipeline-end-{vid}", flush=True)
        return {"vid": vid}

    monkeypatch.setattr(module, "run_pipeline", fake_run_pipeline)
    monkeypatch.setattr(module, "_sync_frontend_assets_for_vid", lambda vid: None)
    monkeypatch.setattr(module, "_verify_synced_report_exists", lambda vid: None)

    t1 = threading.Thread(target=module._run_task_pipeline, args=(task_a["task_id"],), daemon=True)
    t2 = threading.Thread(target=module._run_task_pipeline, args=(task_b["task_id"],), daemon=True)
    t1.start()
    t2.start()

    for _ in range(20):
        snap_a = module._get_task(task_a["task_id"])
        snap_b = module._get_task(task_b["task_id"])
        logs_a = snap_a.get("logs") or []
        logs_b = snap_b.get("logs") or []
        if any("pipeline-start-vid_a" in line for line in logs_a) and any("pipeline-start-vid_b" in line for line in logs_b):
            break
        time.sleep(0.05)

    release.set()
    t1.join(timeout=2)
    t2.join(timeout=2)

    final_a = module._get_task(task_a["task_id"])
    final_b = module._get_task(task_b["task_id"])
    logs_a = final_a.get("logs") or []
    logs_b = final_b.get("logs") or []

    assert any("pipeline-start-vid_a" in line for line in logs_a)
    assert any("pipeline-end-vid_a" in line for line in logs_a)
    assert not any("pipeline-start-vid_b" in line for line in logs_a)
    assert not any("pipeline-end-vid_b" in line for line in logs_a)

    assert any("pipeline-start-vid_b" in line for line in logs_b)
    assert any("pipeline-end-vid_b" in line for line in logs_b)
    assert not any("pipeline-start-vid_a" in line for line in logs_b)
    assert not any("pipeline-end-vid_a" in line for line in logs_b)


def test_create_task_persists_immediately(monkeypatch, tmp_path):
    base_dir = Path(__file__).resolve().parent.parent
    monkeypatch.setenv("VIDAUDIT_CACHE_DIR", str(tmp_path / "cache"))
    module = _load_module(base_dir / "serve_settings.py", "serve_settings_create_persist_test")

    calls: list[object] = []

    def fake_persist(force: bool = False):
        calls.append(force)

    monkeypatch.setattr(module, "_persist_tasks_locked", fake_persist)
    module._create_task(vid="persist_vid", task_type="video", title="Persist")

    assert calls == [True]


def test_append_task_log_does_not_force_full_disk_write_each_time(monkeypatch, tmp_path):
    base_dir = Path(__file__).resolve().parent.parent
    monkeypatch.setenv("VIDAUDIT_CACHE_DIR", str(tmp_path / "cache"))
    module = _load_module(base_dir / "serve_settings.py", "serve_settings_log_persist_test")

    task = module._create_task(vid="log_vid", task_type="video", title="Log Task")
    calls: list[object] = []

    def fake_persist(force: bool = False):
        calls.append(force)

    monkeypatch.setattr(module, "_persist_tasks_locked", fake_persist)
    module._append_task_log(task["task_id"], "line 1")
    module._append_task_log(task["task_id"], "line 2")

    assert calls == [False, False]
