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


def test_auto_discovery_once_enqueues_learning_tasks(monkeypatch, tmp_path):
    cache_dir = tmp_path / "cache"
    reports_dir = tmp_path / "reports"
    config_path = tmp_path / "discovery_keywords.json"
    cache_dir.mkdir(parents=True)
    reports_dir.mkdir(parents=True)

    fixture_path = tmp_path / "discovery_fixture.json"
    fixture_path.write_text(
        json.dumps(
            {
                "candidates": [
                    {
                        "video_id": "abc123def45",
                        "video_url": "https://www.youtube.com/watch?v=abc123def45",
                        "title": "发现的视频",
                        "channel_title": "发现频道",
                        "published_at": "2026-04-01T00:00:00Z",
                        "duration_sec": 600,
                        "view_count": 123456,
                        "daily_views": 1234.5,
                        "discovery_score": 1234.5,
                        "selected_for_learning": True,
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    monkeypatch.setenv("VIDAUDIT_CACHE_DIR", str(cache_dir))
    monkeypatch.setenv("REPORTS_DIR", str(reports_dir))
    monkeypatch.setenv("DISCOVERY_CONFIG_FILE", str(config_path))
    monkeypatch.setenv("VIDAUDIT_DB_PATH", str(tmp_path / "audit.db"))
    monkeypatch.setenv("VIDAUDIT_DISCOVERY_FIXTURE", str(fixture_path))
    monkeypatch.setenv("VIDAUDIT_ENV_FILE", str(tmp_path / "empty.env"))

    module = _load_module(ROOT / "serve_settings.py", "auto_discovery_watchdog_test")
    module._save_discovery_config(
        {
            "enabled": True,
            "queries": ["minecraft for kids"],
            "daily_limit": 5,
            "select_top_n": 1,
            "enqueue_learning": True,
        }
    )

    result = module._run_auto_discovery_once()
    tasks = module._list_tasks(20)

    assert result["discovered_count"] == 1
    assert result["queued_learning_tasks"]
    assert tasks[0]["task_kind"] == "learning"
    assert tasks[0]["source_type"] == "youtube_keyword_discovery"
    assert module._load_discovery_state()["queued_today"] >= 1
