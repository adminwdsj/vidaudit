from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent



def _load_module(path: Path, module_name: str):
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载模块: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module



def test_run_task_pipeline_routes_video_to_dispatcher_and_text_to_legacy(monkeypatch, tmp_path):
    monkeypatch.setenv("VIDAUDIT_CACHE_DIR", str(tmp_path / "cache"))
    module = _load_module(ROOT / "serve_settings.py", "serve_settings_hermes_dispatch_test")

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

    dispatch_calls = []
    legacy_calls = []

    monkeypatch.setattr(
        module,
        "run_analysis",
        lambda vid, channel, meta, **kwargs: dispatch_calls.append(
            {"vid": vid, "channel": channel, "meta": dict(meta or {}), "kwargs": dict(kwargs)}
        )
        or {"vid": vid, "architecture": "hermes_m0"},
        raising=False,
    )
    monkeypatch.setattr(
        module,
        "run_pipeline",
        lambda vid, **kwargs: legacy_calls.append({"vid": vid, "kwargs": dict(kwargs)})
        or {"vid": vid, "architecture": "triangle_v2"},
    )

    video_task = module._create_task(vid="video_vid", task_type="video", title="Video task", source_type="paste")
    text_task = module._create_task(vid="txt_demo", task_type="text", title="Text task", source_type="paste")

    module._run_task_pipeline(video_task["task_id"])
    module._run_task_pipeline(text_task["task_id"])

    assert [item["vid"] for item in dispatch_calls] == ["video_vid"]
    assert [item["vid"] for item in legacy_calls] == ["txt_demo"]
