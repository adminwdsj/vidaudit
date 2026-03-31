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
