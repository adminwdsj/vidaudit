from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent
CACHE_MARKDOWN = """## 总评总览

一句话。

## 好桥段

### 反转钩子
- 情绪：反转
- 模式：身份误导
"""


def _prepare_cache(tmp_path: Path) -> tuple[Path, Path]:
    cache_dir = tmp_path / "cache"
    reports_dir = tmp_path / "reports"
    cache_dir.mkdir(parents=True)
    reports_dir.mkdir(parents=True)
    (cache_dir / "demo.report.md").write_text(CACHE_MARKDOWN, encoding="utf-8")
    (cache_dir / "demo.meta.json").write_text('{"title": "Demo"}', encoding="utf-8")
    (cache_dir / "demo.report_summary.json").write_text('{"score": "A", "report_schema_version": "2.0.0"}', encoding="utf-8")
    return cache_dir, reports_dir


def _run_script(script_name: str, cache_dir: Path, reports_dir: Path, extra_args: list[str] | None = None, extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    script = BASE_DIR / "scripts" / script_name
    env = os.environ.copy()
    env["VIDAUDIT_CACHE_DIR"] = str(cache_dir)
    env["REPORTS_DIR"] = str(reports_dir)
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [sys.executable, str(script), *(extra_args or [])],
        cwd=BASE_DIR,
        env=env,
        capture_output=True,
        text=True,
    )


def test_build_frontend_assets_script_entrypoint_imports_cleanly(tmp_path):
    cache_dir, reports_dir = _prepare_cache(tmp_path)

    result = _run_script("build_frontend_assets.py", cache_dir, reports_dir)

    assert result.returncode == 0, result.stderr or result.stdout
    assert "patterns build failed" not in (result.stdout + result.stderr)
    assert (reports_dir / "manifest.json").exists()


def test_build_patterns_db_script_entrypoint_imports_cleanly(tmp_path):
    cache_dir, reports_dir = _prepare_cache(tmp_path)

    result = _run_script("build_patterns_db.py", cache_dir, reports_dir)

    assert result.returncode == 0, result.stderr or result.stdout
    assert (reports_dir / "patterns.json").exists()


def test_extract_learning_features_script_entrypoint_imports_cleanly(tmp_path):
    cache_dir, reports_dir = _prepare_cache(tmp_path)
    db_path = tmp_path / "audit.db"

    result = _run_script(
        "extract_learning_features.py",
        cache_dir,
        reports_dir,
        extra_args=["--limit", "1"],
        extra_env={"VIDAUDIT_DB_PATH": str(db_path)},
    )

    assert result.returncode == 0, result.stderr or result.stdout
    assert '"count"' in result.stdout


def test_run_learning_governance_script_help_works(tmp_path):
    cache_dir, reports_dir = _prepare_cache(tmp_path)

    result = _run_script("run_learning_governance.py", cache_dir, reports_dir, extra_args=["--help"])

    assert result.returncode == 0, result.stderr or result.stdout
    assert "学习副链第一版治理门禁" in result.stdout


def test_import_market_signals_script_entrypoint_imports_cleanly(tmp_path):
    cache_dir, reports_dir = _prepare_cache(tmp_path)
    db_path = tmp_path / "audit.db"
    payload_path = tmp_path / "signals.json"
    payload_path.write_text('[{"content_id":"demo","source":"yt","window":"7","captured_at":"2026-04-02T00:00:00Z","ctr":12}]', encoding="utf-8")

    result = _run_script(
        "import_market_signals.py",
        cache_dir,
        reports_dir,
        extra_args=[str(payload_path)],
        extra_env={"VIDAUDIT_DB_PATH": str(db_path)},
    )

    assert result.returncode == 0, result.stderr or result.stdout
    assert '"inserted": 1' in result.stdout


def test_run_learning_shadow_cycle_script_help_works(tmp_path):
    cache_dir, reports_dir = _prepare_cache(tmp_path)

    result = _run_script("run_learning_shadow_cycle.py", cache_dir, reports_dir, extra_args=["--help"])

    assert result.returncode == 0, result.stderr or result.stdout
    assert "影子周期" in result.stdout


def test_run_keyword_discovery_script_help_works(tmp_path):
    cache_dir, reports_dir = _prepare_cache(tmp_path)

    result = _run_script("run_keyword_discovery.py", cache_dir, reports_dir, extra_args=["--help"])

    assert result.returncode == 0, result.stderr or result.stdout
    assert "关键词发现 YouTube 候选视频" in result.stdout


def test_run_auto_discovery_once_script_imports_cleanly(tmp_path):
    cache_dir, reports_dir = _prepare_cache(tmp_path)
    env_file = tmp_path / "discovery.env"
    env_file.write_text("", encoding="utf-8")

    result = _run_script(
        "run_auto_discovery_once.py",
        cache_dir,
        reports_dir,
        extra_env={"VIDAUDIT_ENV_FILE": str(env_file)},
    )

    assert result.returncode == 0, result.stderr or result.stdout
    assert '"status": "disabled"' in result.stdout


def test_sync_l1_gold_samples_script_imports_cleanly(tmp_path):
    cache_dir, reports_dir = _prepare_cache(tmp_path)
    db_path = tmp_path / "audit.db"
    sample_path = tmp_path / "l1_gold_samples.json"
    sample_path.write_text('{"samples": [{"id": "sample_high", "band": "high", "mode": "video", "title": "高分例子", "excerpt": "哦不，房子炸了！快去补墙！", "rationale": "纯听也能知道画面和下一步动作。"}]}', encoding="utf-8")

    result = _run_script(
      "sync_l1_gold_samples.py",
      cache_dir,
      reports_dir,
      extra_env={"VIDAUDIT_DB_PATH": str(db_path), "L1_GOLD_SAMPLES_FILE": str(sample_path)},
    )

    assert result.returncode == 0, result.stderr or result.stdout
    assert '"count": 1' in result.stdout
