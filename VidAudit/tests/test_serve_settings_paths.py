from __future__ import annotations

import importlib.util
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


def test_serve_settings_forces_utf8_charset_for_report_text_assets():
    base_dir = Path(__file__).resolve().parent.parent
    module = _load_module(base_dir / "serve_settings.py", "serve_settings_charset_test")
    handler = module.Handler.__new__(module.Handler)

    assert module.Handler.guess_type(handler, "/tmp/demo.report.md") == "text/markdown; charset=utf-8"
    assert module.Handler.guess_type(handler, "/tmp/demo.zh.txt") == "text/plain; charset=utf-8"
    assert module.Handler.guess_type(handler, "/tmp/demo.report_summary.json") == "application/json; charset=utf-8"



def test_astro_preview_forces_utf8_charset_for_report_text_assets():
    base_dir = Path(__file__).resolve().parent.parent
    package_json = (base_dir / "audit-web-astro" / "package.json").read_text(encoding="utf-8")

    assert '"preview": "PORT=4321 STATIC_WEB_DIR=audit-web-astro/dist python3 ../serve_settings.py"' in package_json
