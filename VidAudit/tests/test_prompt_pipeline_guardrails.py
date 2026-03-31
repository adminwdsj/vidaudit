from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT / "audit-web-astro"
PROMPT_FINGERPRINT_SCRIPT = ROOT / "scripts" / "prompt_fingerprint.py"
SERVE_SETTINGS_PATH = ROOT / "serve_settings.py"

sys.path.insert(0, str(ROOT))

from lib.translate_subtitles import _model_prompt_dir


def _load_module(path: Path, module_name: str):
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载模块: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _render_markdown(md: str, *, hide_overview_score_table: bool) -> str:
    script = f"""
import {{ renderMarkdown }} from './src/lib/markdown.ts';
const html = renderMarkdown({json.dumps(md)}, {{ hideOverviewScoreTable: {str(hide_overview_score_table).lower()} }});
console.log(html);
"""
    result = subprocess.run(
        ["node", "--experimental-strip-types", "--input-type=module", "-e", script],
        cwd=FRONTEND_DIR,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout


def test_detail_markdown_hides_legacy_overview_table_when_top_score_cards_exist():
    md = """## 总评总览

一句话总结。

| 维度 | 分数 | 证据/内容 | 点评 |
|---|---|---|---|
| 钩子 | 8 | 证据 | 点评 |
"""

    html = _render_markdown(md, hide_overview_score_table=True)

    assert "一句话总结" in html
    assert "<table" not in html
    assert "ov-dims-wrap" not in html


def test_translate_prompt_current_gemini_model_uses_gemini_template_family():
    assert _model_prompt_dir("Gemini-3-Flash-F").name == "gemini-3.0-pro"
    assert _model_prompt_dir("Gemini-3-Flash").name == "gemini-3.0-pro"


def test_prompt_fingerprint_only_tracks_active_prompt_files():
    module = _load_module(PROMPT_FINGERPRINT_SCRIPT, "prompt_fingerprint_test")

    rels = [path.relative_to(module.BASE).as_posix() for path in module._iter_prompt_files()]

    assert "prompts/cover/analyst_generic_v10.md" in rels
    assert "prompts/cover/analyst_generic_v10_5.md" in rels
    assert "prompts/cover/diagnosis_generic_v11.md" in rels
    assert "prompts/translate/gemini-3.0-pro/system.md" in rels
    assert "prompts/step-01-03-cover/common.md" not in rels
    assert "prompts/cover/analyst_generic_v9.md" not in rels
    assert "prompts/cover/training_analysis.md" not in rels


def test_serve_settings_public_prompt_list_hides_placeholder_and_archived(monkeypatch, tmp_path):
    monkeypatch.setenv("VIDAUDIT_CACHE_DIR", str(tmp_path / "cache"))
    module = _load_module(SERVE_SETTINGS_PATH, "serve_settings_prompt_list_test")

    rels = [path.relative_to(module.PROMPTS_DIR).as_posix() for path in module._iter_public_prompt_files()]

    assert "cover/analyst_generic_v10.md" in rels
    assert "cover/analyst_generic_v10_5.md" in rels
    assert "translate/gemini-3.0-pro/system.md" in rels
    assert "step-01-03-cover/common.md" not in rels
    assert "cover/analyst_generic_v9.md" not in rels
    assert "cover/training_analysis.md" not in rels


def test_serve_settings_forces_latest_cover_mode_for_new_submissions(monkeypatch, tmp_path):
    monkeypatch.setenv("VIDAUDIT_CACHE_DIR", str(tmp_path / "cache"))
    module = _load_module(SERVE_SETTINGS_PATH, "serve_settings_cover_mode_test")

    assert module._resolve_submission_cover_mode(None) == module.DEFAULT_COVER_MODE
    assert module._resolve_submission_cover_mode("v10") == module.DEFAULT_COVER_MODE
    assert module._resolve_submission_cover_mode("v11a") == module.DEFAULT_COVER_MODE
    assert module._resolve_submission_cover_mode("v11b") == module.DEFAULT_COVER_MODE


def test_serve_settings_can_backfill_bench50_history_idempotently(monkeypatch, tmp_path):
    monkeypatch.setenv("VIDAUDIT_CACHE_DIR", str(tmp_path / "cache"))
    module = _load_module(SERVE_SETTINGS_PATH, "serve_settings_bench50_backfill_test")

    first = module._backfill_bench50_tasks()
    second = module._backfill_bench50_tasks()

    assert first["created"] == 100
    assert first["skipped"] == 0
    assert second["created"] == 0
    assert second["skipped"] == 100

    tasks = json.loads(module.TASKS_FILE.read_text(encoding="utf-8"))
    assert len(tasks) == 100
    assert {task["status"] for task in tasks} == {"completed"}
    assert {task["task_kind"] for task in tasks} == {"benchmark"}
    assert {task["source_type"] for task in tasks} == {"bench50_cover_archive", "bench50_step3_archive"}
