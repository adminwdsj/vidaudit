from __future__ import annotations

import importlib.util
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
