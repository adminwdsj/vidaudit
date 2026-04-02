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


def test_learning_feature_extractor_reads_cache_and_market_signal(monkeypatch, tmp_path):
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir(parents=True)
    db_path = tmp_path / "audit.db"

    monkeypatch.setenv("VIDAUDIT_CACHE_DIR", str(cache_dir))
    monkeypatch.setenv("VIDAUDIT_DB_PATH", str(db_path))

    vid = "demo_vid"
    (cache_dir / f"{vid}.report.md").write_text("## 一句话结论\n\n这是一句总结。\n", encoding="utf-8")
    (cache_dir / f"{vid}.report_summary.json").write_text(
        json.dumps(
            {
                "vid": vid,
                "score": "A",
                "weighted": 7.8,
                "scores": {"G1": 7, "G2": 7, "B1": 8, "L1": 7, "R1": 8, "M1": 7, "M2": 6},
                "attempt_id": "att-1",
                "task_id": "task-1",
                "attempt_no": 1,
                "prompt_fingerprint": "pfp",
                "config_snapshot_hash": "cfg",
                "model_settings_hash": "mdl",
                "score_version": "score_v7",
                "predictions": {"channel_rank": "前 20%"},
                "pipeline_models": {"architecture": "triangle_v2"},
                "content_kind": "video",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (cache_dir / f"{vid}.meta.json").write_text(json.dumps({"title": "Demo", "channel": "Chan"}, ensure_ascii=False), encoding="utf-8")
    (cache_dir / f"{vid}.pipeline_metrics.json").write_text(
        json.dumps({"stages": {"step_01_03_cover": {"sec": 1.2, "tokens": 123}}}, ensure_ascii=False),
        encoding="utf-8",
    )
    (cache_dir / f"{vid}.step-01-03-cover.md").write_text("封面阶段输出", encoding="utf-8")

    db_module = _load_module(ROOT / "lib" / "db.py", "learning_db_test")
    db_module.upsert_task(
        {
            "task_id": "task-1",
            "vid": vid,
            "title": "Demo",
            "type": "video",
            "status": "completed",
            "stage": "completed",
            "progress": 100,
            "logs": [],
            "artifact_summary": {},
            "created_at": "2026-04-02T00:00:00Z",
            "updated_at": "2026-04-02T00:00:05Z",
            "current_attempt_id": "att-1",
            "active_attempt_id": "att-1",
            "attempt_count": 1,
        }
    )
    db_module.upsert_attempt(
        attempt_id="att-1",
        task_id="task-1",
        vid=vid,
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
    db_module.set_active_version(
        content_id=vid,
        task_id="task-1",
        attempt_id="att-1",
        vid=vid,
        activated_at="2026-04-02T00:00:05Z",
        artifact_refs=[],
        prompt_fingerprint="pfp",
        config_snapshot_hash="cfg",
        score_version="score_v7",
    )
    db_module.store_market_signal_rows(
        [
            {
                "content_id": vid,
                "source": "youtube",
                "window": "7d",
                "captured_at": "2026-04-02T00:00:00Z",
                "ctr": 0.12,
                "completion_rate": 0.45,
            }
        ]
    )

    module = _load_module(ROOT / "services" / "learning" / "feature_extractor.py", "learning_feature_extractor_test")
    payload = module.build_feature_payload(vid, market_window="7")
    extracted = module.extract_active_attempts(limit=10, market_window="7d")

    assert payload["score"] == "A"
    assert payload["market_signal"]["ctr"] == 0.12
    assert payload["stage_presence"]["step_01_03_cover"] is True
    assert "l1_signal" in payload
    assert extracted and extracted[0]["attempt_id"] == "att-1"
