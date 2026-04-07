from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path


def _load_module(path: Path, module_name: str):
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载模块: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def test_build_frontend_assets_supports_external_reports_dir(monkeypatch, tmp_path):
    base_dir = Path(__file__).resolve().parent.parent
    cache_dir = tmp_path / "cache"
    reports_dir = tmp_path / "reports"
    cache_dir.mkdir(parents=True)
    reports_dir.mkdir(parents=True)

    vid = "demo_vid"
    (cache_dir / f"{vid}.report.md").write_text("## 总评总览\n\n一句话。\n", encoding="utf-8")
    (cache_dir / f"{vid}.meta.json").write_text('{"title": "Demo"}', encoding="utf-8")
    (cache_dir / f"{vid}.report_summary.json").write_text('{"score": "A", "report_schema_version": "2.0.0"}', encoding="utf-8")

    monkeypatch.setenv("VIDAUDIT_CACHE_DIR", str(cache_dir))
    monkeypatch.setenv("REPORTS_DIR", str(reports_dir))

    module = _load_module(base_dir / "scripts" / "build_frontend_assets.py", "build_frontend_assets_test")

    assert Path(module.CACHE_SRC) == cache_dir
    assert Path(module.REPORTS_DST) == reports_dir

    module.sync_reports()

    assert (reports_dir / f"{vid}.report.md").exists()
    assert (reports_dir / f"{vid}.report_summary.json").exists()
    assert (reports_dir / "manifest.json").exists()
    assert (reports_dir / "patterns.json").exists()


def test_ingest_uses_external_cache_dir(monkeypatch, tmp_path):
    base_dir = Path(__file__).resolve().parent.parent
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir(parents=True)

    monkeypatch.setenv("VIDAUDIT_CACHE_DIR", str(cache_dir))
    sys.modules.pop("lib.common_utils", None)
    sys.modules.pop("common_utils", None)

    module = _load_module(base_dir / "ingest.py", "ingest_cache_dir_test")

    assert Path(module.CACHE_DIR) == cache_dir


def test_build_frontend_assets_reads_reports_dir_from_env_file(monkeypatch, tmp_path):
    base_dir = Path(__file__).resolve().parent.parent
    cache_dir = tmp_path / "cache"
    reports_dir = tmp_path / "reports"
    env_file = tmp_path / ".env"
    cache_dir.mkdir(parents=True)
    reports_dir.mkdir(parents=True)
    env_file.write_text(f"REPORTS_DIR={reports_dir}\n", encoding="utf-8")

    vid = "demo_env_vid"
    (cache_dir / f"{vid}.report.md").write_text("## 总评总览\n\n一句话。\n", encoding="utf-8")
    (cache_dir / f"{vid}.meta.json").write_text('{"title": "Demo Env"}', encoding="utf-8")
    (cache_dir / f"{vid}.report_summary.json").write_text('{"score": "A", "report_schema_version": "2.0.0"}', encoding="utf-8")

    monkeypatch.setenv("VIDAUDIT_CACHE_DIR", str(cache_dir))
    monkeypatch.delenv("REPORTS_DIR", raising=False)
    monkeypatch.setenv("VIDAUDIT_ENV_FILE", str(env_file))

    module = _load_module(base_dir / "scripts" / "build_frontend_assets.py", "build_frontend_assets_env_test")

    assert Path(module.REPORTS_DST) == reports_dir

    module.sync_reports()

    assert (reports_dir / f"{vid}.report.md").exists()
    assert (reports_dir / "manifest.json").exists()


def test_build_frontend_assets_strips_legacy_v7_fields(monkeypatch, tmp_path):
    base_dir = Path(__file__).resolve().parent.parent
    cache_dir = tmp_path / "cache"
    reports_dir = tmp_path / "reports"
    cache_dir.mkdir(parents=True)
    reports_dir.mkdir(parents=True)

    vid = "demo_legacy_vid"
    legacy_scores = {
        "G1": 5.5,
        "G2": 8.5,
        "B1": 6.2,
        "L1": 6.5,
        "R1": 4.0,
        "M1": 6.0,
        "M2": 8.5,
        "final_score": 6.47,
        "grade": "A",
        "weighted": 6.47,
        "final_score_v7": 6.59,
        "grade_v7": "A",
        "v7_base": 6.32,
        "v7_rhythm_adj": -0.4,
        "v7_burst": 0.675,
        "v7_ceiling": 10.0,
    }
    report_text = (
        f"<!--scores:{json.dumps(legacy_scores, ensure_ascii=False)}-->\n"
        "## 快速定位\n\n一句话。\n"
    )
    summary_payload = {
        "score": "A",
        "weighted": 6.47,
        "final_score_v7": 6.59,
        "grade_v7": "A",
        "scores": dict(legacy_scores),
        "report_schema_version": "2.0.0",
        "content_kind": "video",
    }

    (cache_dir / f"{vid}.report.md").write_text(report_text, encoding="utf-8")
    (cache_dir / f"{vid}.step-03-01-distill.md").write_text(report_text, encoding="utf-8")
    (cache_dir / f"{vid}.meta.json").write_text('{"title": "Legacy Demo"}', encoding="utf-8")
    (cache_dir / f"{vid}.report_summary.json").write_text(
        json.dumps(summary_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    monkeypatch.setenv("VIDAUDIT_CACHE_DIR", str(cache_dir))
    monkeypatch.setenv("REPORTS_DIR", str(reports_dir))

    module = _load_module(base_dir / "scripts" / "build_frontend_assets.py", "build_frontend_assets_legacy_test")
    module.sync_reports()

    synced_summary = json.loads((reports_dir / f"{vid}.report_summary.json").read_text(encoding="utf-8"))
    assert "final_score_v7" not in synced_summary
    assert "grade_v7" not in synced_summary
    assert "scores" in synced_summary
    assert "final_score_v7" not in synced_summary["scores"]
    assert "grade_v7" not in synced_summary["scores"]
    assert "v7_base" not in synced_summary["scores"]
    assert "v7_rhythm_adj" not in synced_summary["scores"]
    assert "v7_burst" not in synced_summary["scores"]
    assert "v7_ceiling" not in synced_summary["scores"]

    synced_report = (reports_dir / f"{vid}.report.md").read_text(encoding="utf-8")
    synced_distill = (reports_dir / f"{vid}.step-03-01-distill.md").read_text(encoding="utf-8")
    assert "final_score_v7" not in synced_report
    assert "grade_v7" not in synced_report
    assert "final_score_v7" not in synced_distill
    assert "grade_v7" not in synced_distill


def test_build_frontend_assets_cli_runs_from_project_root(tmp_path):
    base_dir = Path(__file__).resolve().parent.parent
    cache_dir = tmp_path / "cache"
    reports_dir = tmp_path / "reports"
    cache_dir.mkdir(parents=True)
    reports_dir.mkdir(parents=True)

    vid = "demo_cli_vid"
    (cache_dir / f"{vid}.report.md").write_text("## 快速定位\n\n一句话。\n", encoding="utf-8")
    (cache_dir / f"{vid}.meta.json").write_text('{"title": "CLI Demo"}', encoding="utf-8")
    (cache_dir / f"{vid}.report_summary.json").write_text('{"score": "A", "report_schema_version": "2.0.0"}', encoding="utf-8")

    env = dict(os.environ)
    env["VIDAUDIT_CACHE_DIR"] = str(cache_dir)
    env["REPORTS_DIR"] = str(reports_dir)

    result = subprocess.run(
        [sys.executable, str(base_dir / "scripts" / "build_frontend_assets.py")],
        cwd=base_dir,
        env=env,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert (reports_dir / f"{vid}.report.md").exists()
    assert (reports_dir / "manifest.json").exists()



def test_prompt_fingerprint_loads_saved_fingerprints_from_fallback_data_dir():
    base_dir = Path(__file__).resolve().parent.parent
    module = _load_module(base_dir / "scripts" / "prompt_fingerprint.py", "prompt_fingerprint_fallback_test")

    saved = module.load_saved_fingerprints()

    assert saved, "worktree 缺少本地 data 时，也应该能回退读取主仓 prompt_fingerprints 基线"



def test_regression_check_cli_uses_fallback_cache_and_baseline():
    base_dir = Path(__file__).resolve().parent.parent
    env = dict(os.environ)
    env.pop("VIDAUDIT_CACHE_DIR", None)
    env.pop("VIDAUDIT_DATA_DIR", None)

    result = subprocess.run(
        [sys.executable, str(base_dir / "scripts" / "regression_check.py")],
        cwd=base_dir,
        env=env,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "PASS -7AhPzV6yi8" in result.stdout



def test_score_drift_report_cli_uses_fallback_cache():
    base_dir = Path(__file__).resolve().parent.parent
    env = dict(os.environ)
    env.pop("VIDAUDIT_CACHE_DIR", None)

    result = subprocess.run(
        [sys.executable, str(base_dir / "scripts" / "score_drift_report.py")],
        cwd=base_dir,
        env=env,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "无可分析样本。" not in result.stdout
    assert "-7AhPzV6yi8" in result.stdout
