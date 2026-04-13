from __future__ import annotations

import json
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


def _run_script(script_name: str, cache_dir: Path, reports_dir: Path) -> subprocess.CompletedProcess[str]:
    script = BASE_DIR / "scripts" / script_name
    env = os.environ.copy()
    env["VIDAUDIT_CACHE_DIR"] = str(cache_dir)
    env["REPORTS_DIR"] = str(reports_dir)
    return subprocess.run(
        [sys.executable, str(script)],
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


def test_vision_probe_script_supports_dry_run(tmp_path):
    image_path = tmp_path / "probe.png"
    image_path.write_bytes(b"\x89PNG\r\n\x1a\nprobe")

    script = BASE_DIR / "scripts" / "vision_probe.py"
    result = subprocess.run(
        [sys.executable, str(script), "--image", str(image_path), "--model", "MiMo-V2-Omni", "--dry-run"],
        cwd=BASE_DIR,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr or result.stdout
    payload = json.loads(result.stdout)
    assert payload["dry_run"] is True
    assert payload["image"]["source"] == str(image_path)
    assert payload["requests"][0]["model"] == "MiMo-V2-Omni"
    assert payload["requests"][0]["image_kind"] == "data_url"
