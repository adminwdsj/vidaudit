from __future__ import annotations

import importlib.util
import os
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_module(path: Path, module_name: str):
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载模块: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_db_control_plane_schema_and_active_version(monkeypatch, tmp_path):
    db_path = tmp_path / "audit.db"
    monkeypatch.setenv("VIDAUDIT_DB_PATH", str(db_path))
    module = _load_module(ROOT / "lib" / "db.py", "db_control_plane_test")

    conn = module.get_connection()
    try:
        table_names = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
    finally:
        conn.close()

    assert {"tasks", "attempts", "stage_runs", "artifact_refs", "active_versions", "market_signals", "feature_snapshots", "learning_proposals", "evaluation_runs"}.issubset(table_names)

    module.upsert_task(
        {
            "task_id": "task-1",
            "vid": "demo_vid",
            "title": "Demo",
            "type": "video",
            "status": "running",
            "stage": "step-01-03-cover",
            "progress": 50,
            "logs": ["demo"],
            "artifact_summary": {},
            "created_at": "2026-04-02T00:00:00Z",
            "updated_at": "2026-04-02T00:00:01Z",
            "current_attempt_id": "att-1",
            "active_attempt_id": "",
            "attempt_count": 1,
        }
    )
    module.upsert_attempt(
        attempt_id="att-1",
        task_id="task-1",
        vid="demo_vid",
        attempt_no=1,
        trigger_type="initial",
        status="completed",
        report_schema_version="1.1.0",
        score_version="score_v7",
        prompt_fingerprint="pfp",
        config_snapshot_hash="cfg",
        model_settings_hash="mdl",
        started_at="2026-04-02T00:00:00Z",
        finished_at="2026-04-02T00:00:05Z",
    )
    module.replace_stage_runs(
        attempt_id="att-1",
        task_id="task-1",
        vid="demo_vid",
        stages={
            "step_01_03_cover": {
                "sec": 1.2,
                "tokens": 123,
                "used_model": "Gemini-3-Flash",
                "used_endpoint": "mcfan",
            }
        },
    )
    module.replace_artifact_refs(
        attempt_id="att-1",
        task_id="task-1",
        vid="demo_vid",
        artifacts=[
            {
                "artifact_id": "art-1",
                "kind": "report",
                "stage_name": "",
                "rel_path": "attempts/task-1/att-1/demo_vid.report.md",
                "file_name": "demo_vid.report.md",
                "content_hash": "hash",
                "size_bytes": 12,
                "storage_tier": "warm",
                "retention_class": "attempt_archive",
                "is_active": True,
            }
        ],
    )
    module.set_active_version(
        content_id="demo_vid",
        task_id="task-1",
        attempt_id="att-1",
        vid="demo_vid",
        activated_at="2026-04-02T00:00:06Z",
        artifact_refs=[
            {
                "kind": "report",
                "rel_path": "attempts/task-1/att-1/demo_vid.report.md",
                "file_name": "demo_vid.report.md",
            }
        ],
        prompt_fingerprint="pfp",
        config_snapshot_hash="cfg",
        score_version="score_v7",
    )

    active = module.get_active_version("demo_vid")
    attempts = module.list_attempts(only_active=True)
    artifacts = module.list_artifact_refs(attempt_id="att-1")

    assert active is not None
    assert active["attempt_id"] == "att-1"
    assert attempts and attempts[0]["attempt_id"] == "att-1"
    assert artifacts and artifacts[0]["kind"] == "report"
