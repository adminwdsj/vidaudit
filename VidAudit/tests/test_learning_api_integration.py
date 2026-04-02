from __future__ import annotations

import importlib.util
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_module(path: Path, module_name: str):
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载模块: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _request_json(method: str, url: str, payload: dict | None = None) -> tuple[int, dict]:
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            return resp.status, body
    except urllib.error.HTTPError as exc:
        body = json.loads(exc.read().decode("utf-8"))
        return exc.code, body


def _prepare_active_attempt(tmp_path: Path) -> tuple[Path, Path, Path]:
    cache_dir = tmp_path / "cache"
    reports_dir = tmp_path / "reports"
    db_path = tmp_path / "audit.db"
    cache_dir.mkdir(parents=True)
    reports_dir.mkdir(parents=True)

    vid = "demo_vid"
    (cache_dir / f"{vid}.report.md").write_text("## 一句话结论\n\n这是一句总结。\n", encoding="utf-8")
    (cache_dir / f"{vid}.report_summary.json").write_text(
        json.dumps(
            {
                "vid": vid,
                "score": "A",
                "weighted": 8.3,
                "scores": {"G1": 7, "G2": 7, "B1": 8, "L1": 8, "R1": 8, "M1": 7, "M2": 7},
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
    (reports_dir / f"{vid}.report.md").write_text("## 一句话结论\n\n这是一句总结。\n", encoding="utf-8")
    (reports_dir / f"{vid}.report_summary.json").write_text('{"score":"A"}', encoding="utf-8")
    (reports_dir / f"{vid}.meta.json").write_text('{"title":"Demo"}', encoding="utf-8")
    (reports_dir / f"{vid}.step-01-03-cover.md").write_text("封面阶段输出", encoding="utf-8")

    os.environ["VIDAUDIT_DB_PATH"] = str(db_path)
    db_module = _load_module(ROOT / "lib" / "db.py", "learning_api_db_test")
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
    return cache_dir, reports_dir, db_path


def test_learning_api_market_signals_and_shadow_cycle(tmp_path):
    cache_dir, reports_dir, db_path = _prepare_active_attempt(tmp_path)
    sample_path = tmp_path / "l1_gold_samples.json"
    sample_path.write_text(
        json.dumps(
            {
                "samples": [
                    {
                        "id": "sample_high",
                        "band": "high",
                        "mode": "video",
                        "title": "高分例子",
                        "excerpt": "哦不，房子炸了！快去补墙！",
                        "rationale": "纯听也能知道画面和下一步动作。",
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    port = _free_port()
    env = dict(os.environ)
    env["PORT"] = str(port)
    env["VIDAUDIT_CACHE_DIR"] = str(cache_dir)
    env["REPORTS_DIR"] = str(reports_dir)
    env["VIDAUDIT_DB_PATH"] = str(db_path)
    env["DISCOVERY_CONFIG_FILE"] = str(tmp_path / "discovery_keywords.json")
    env["L1_GOLD_SAMPLES_FILE"] = str(sample_path)
    env["VIDAUDIT_ENV_FILE"] = str(tmp_path / "empty.env")
    env.pop("AUDIT_BEARER_TOKEN", None)

    proc = subprocess.Popen(
        [sys.executable, str(ROOT / "serve_settings.py")],
        cwd=ROOT,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        base = f"http://127.0.0.1:{port}"
        for _ in range(50):
            try:
                status, _ = _request_json("GET", f"{base}/api/tasks?limit=1")
                if status == 200:
                    break
            except Exception:
                time.sleep(0.1)
        else:
            raise AssertionError(proc.stdout.read() if proc.stdout else "server not ready")

        status, payload = _request_json(
            "POST",
            f"{base}/api/learning/market-signals/import",
            {
                "rows": [
                    {
                        "content_id": "demo_vid",
                        "source": "yt",
                        "window": "7",
                        "captured_at": "2026-04-02T00:00:00Z",
                        "ctr": 12,
                        "completion_rate": 20,
                    }
                ]
            },
        )
        assert status == 200
        assert payload["inserted"] == 1
        assert payload["accepted"] == 1
        assert payload["rejected"] == 0

        status, payload = _request_json("GET", f"{base}/api/learning/market-signals?content_id=demo_vid&window=7d&source=youtube")
        assert status == 200
        assert payload["rows"][0]["content_id"] == "demo_vid"
        assert payload["rows"][0]["source"] == "youtube"
        assert payload["rows"][0]["window"] == "7d"
        assert abs(payload["rows"][0]["ctr"] - 0.12) < 1e-9

        status, payload = _request_json("POST", f"{base}/api/learning/shadow-cycle", {"limit": 5, "market_window": "7"})
        assert status == 200
        assert payload["market_window"] == "7d"
        assert payload["extracted_count"] >= 1

        status, payload = _request_json("GET", f"{base}/api/learning/proposals?status=draft&proposal_kind=l1_gold_mismatch")
        assert status == 200
        assert payload["proposals"]
        proposal_id = payload["proposals"][0]["proposal_id"]

        status, payload = _request_json(
            "POST",
            f"{base}/api/learning/proposals/{proposal_id}/review",
            {"status": "accepted", "note": "人工确认这条提案成立"},
        )
        assert status == 200
        assert payload["proposal"]["status"] == "accepted"

        status, payload = _request_json("GET", f"{base}/api/learning/features?kind=report_features")
        assert status == 200
        assert payload["snapshots"]

        status, payload = _request_json("POST", f"{base}/api/learning/l1-gold/sync")
        assert status == 200
        assert payload["count"] == 1

        status, payload = _request_json("GET", f"{base}/api/learning/l1-gold?limit=10")
        assert status == 200
        assert payload["samples"]
        assert payload["samples"][0]["id"] == "sample_high"

        status, payload = _request_json("GET", f"{base}/api/discovery/config")
        assert status == 200
        assert "config" in payload

        status, payload = _request_json(
            "POST",
            f"{base}/api/discovery/config",
            {
                "enabled": True,
                "queries": ["minecraft for kids"],
                "daily_limit": 5,
                "select_top_n": 1,
                "enqueue_learning": True,
            },
        )
        assert status == 200
        assert payload["config"]["enabled"] is True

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
        proc.terminate()
        proc.wait(timeout=10)

        env["VIDAUDIT_DISCOVERY_FIXTURE"] = str(fixture_path)
        proc = subprocess.Popen(
            [sys.executable, str(ROOT / "serve_settings.py")],
            cwd=ROOT,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        for _ in range(50):
            try:
                status, _ = _request_json("GET", f"{base}/api/tasks?limit=1")
                if status == 200:
                    break
            except Exception:
                time.sleep(0.1)
        else:
            raise AssertionError(proc.stdout.read() if proc.stdout else "server not ready")

        status, payload = _request_json("POST", f"{base}/api/discovery/run-once")
        assert status == 200
        assert payload["status"] == "completed"
        assert payload["discovered_count"] == 1

        status, payload = _request_json(
            "POST",
            f"{base}/api/discovery/keyword-run",
            {
                "queries": ["minecraft for kids"],
                "select_top_n": 1,
                "enqueue_learning": True,
            },
        )
        assert status == 200
        assert payload["discovered_count"] == 1
        assert payload["selected"]

        run_id = payload["discovery_run_id"]
        status, payload = _request_json("GET", f"{base}/api/discovery/runs?limit=10")
        assert status == 200
        assert payload["runs"]

        status, payload = _request_json("GET", f"{base}/api/discovery/candidates?discovery_run_id={run_id}&selected_only=1")
        assert status == 200
        assert payload["candidates"]

        status, payload = _request_json("GET", f"{base}/api/learning/attempts?active_only=1")
        assert status == 200
        assert payload["attempts"][0]["attempt_id"] == "att-1"
    finally:
        proc.terminate()
        proc.wait(timeout=10)
