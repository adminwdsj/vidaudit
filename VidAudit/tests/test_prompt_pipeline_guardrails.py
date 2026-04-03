from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT / "audit-web-astro"
PROMPT_FINGERPRINT_SCRIPT = ROOT / "scripts" / "prompt_fingerprint.py"
REGRESSION_CHECK_SCRIPT = ROOT / "scripts" / "regression_check.py"
SERVE_SETTINGS_PATH = ROOT / "serve_settings.py"
PIPELINE_PATH = ROOT / "pipeline.py"
TEXT_SCORING_PROMPT = ROOT / "prompts" / "step-01-06-scoring" / "common_text.md"
VIDEO_SCORING_PROMPT = ROOT / "prompts" / "step-01-06-scoring" / "common.md"
DISTILLER_PROMPT = ROOT / "prompts" / "step-03-01-distill" / "distiller.md"

sys.path.insert(0, str(ROOT))

from lib.translate_subtitles import _model_prompt_dir


def _load_module(path: Path, module_name: str, extra_sys_path: Path | None = None):
    if extra_sys_path is not None:
        sys.path.insert(0, str(extra_sys_path))
    try:
        spec = importlib.util.spec_from_file_location(module_name, path)
        if spec is None or spec.loader is None:
            raise RuntimeError(f"无法加载模块: {path}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        if extra_sys_path is not None:
            try:
                sys.path.remove(str(extra_sys_path))
            except ValueError:
                pass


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


def test_text_scoring_prompt_uses_v7_dimensions_and_additive_formula():
    prompt = TEXT_SCORING_PROMPT.read_text(encoding="utf-8")

    assert "台词引导力(L1)" in prompt
    assert "底盘分 = B1×0.6 + L1×0.4" in prompt
    assert "节奏修正" in prompt
    assert "爆发加成" in prompt
    assert "S≥8.2 | A≥7.2 | B≥5.5 | C≥3.5" in prompt
    assert "情绪穿透力(d7)" not in prompt
    assert "情绪拉扯×承诺兑现(d4)" not in prompt
    assert "节奏因子 = 0.82 + R1 × 0.025" not in prompt
    assert "爆发系数 = 1.0 + max(0, M1-5)×0.025 + max(0, M2-5)×0.025" not in prompt


def test_regression_check_requires_v7_scores_for_text_sample():
    module = _load_module(
        REGRESSION_CHECK_SCRIPT,
        "regression_check_text_v7_test",
        extra_sys_path=REGRESSION_CHECK_SCRIPT.parent,
    )
    summary = {
        "score": "S",
        "architecture": "triangle_v2",
        "weighted": 8.08,
        "predictions": {},
        "scores": {
            "G1": 8.0,
            "G2": 9.0,
            "B1": 8.0,
            "L1": None,
            "R1": 7.0,
            "M1": 8.0,
            "M2": 7.0,
            "final_score": 8.08,
            "grade": "S",
        },
    }

    errors = module._check_summary({"kind": "text", "vid": "txt_case", "label": "文本样本"}, summary)

    assert "scores.L1 缺失" in errors
    assert "predictions.channel_rank 缺失" not in errors


def test_video_scoring_prompt_uses_additive_formula_and_new_thresholds():
    prompt = VIDEO_SCORING_PROMPT.read_text(encoding="utf-8")

    assert "七维统一评分" in prompt
    assert "节奏修正" in prompt
    assert "爆发加成" in prompt
    assert "S≥8.2 | A≥7.2 | B≥5.5 | C≥3.5" in prompt
    assert "节奏因子 = 0.82 + R1 × 0.025" not in prompt
    assert "爆发系数 = 1.0 + max(0, M1-5) × 0.025 + max(0, M2-5) × 0.025" not in prompt


def test_distiller_prompt_tracks_l1_in_scoring_fields():
    prompt = DISTILLER_PROMPT.read_text(encoding="utf-8")

    assert "G1/G2/B1/L1/R1/M1/M2/final_score/grade" in prompt
    assert "G1/G2/B1/R1/M1/M2/final_score/grade" not in prompt
    assert "G1/G2/B1/L1/R1/M1/M2/final_score/weighted/d2/d3/d6" in prompt
    assert "七维评分" in prompt
    assert "行数固定 7 行" in prompt
    assert "钩子、秒懂、内容回报、台词引导、节奏、沉浸、传播" in prompt


def test_pipeline_distill_score_lines_include_l1():
    source = PIPELINE_PATH.read_text(encoding="utf-8")
    assert 'for key in ["G1", "G2", "B1", "L1", "R1", "M1", "M2"]:' in source


def test_pipeline_scoring_context_uses_single_v7_source():
    source = PIPELINE_PATH.read_text(encoding="utf-8")
    assert 'v7 = compute_score_v7(scores) if scores else {"final_score": None, "grade": ""}' in source
    assert '"rhythm_factor": None' in source
    assert '"burst_factor": None' in source


def test_pipeline_default_parallel_is_at_least_five(monkeypatch):
    module = _load_module(PIPELINE_PATH, "pipeline_default_parallel_test", extra_sys_path=ROOT)
    captured = {}

    def fake_parse_args(self):
        parallel_action = next(action for action in self._actions if action.dest == "parallel")
        captured["default"] = parallel_action.default
        raise RuntimeError("stop-after-parse")

    monkeypatch.setattr(module.argparse.ArgumentParser, "parse_args", fake_parse_args)

    with pytest.raises(RuntimeError, match="stop-after-parse"):
        module.main()

    assert captured["default"] >= 5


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


def test_serve_settings_ytdlp_daily_check_persists_once_per_day(monkeypatch, tmp_path):
    monkeypatch.setenv("VIDAUDIT_CACHE_DIR", str(tmp_path / "cache"))
    module = _load_module(SERVE_SETTINGS_PATH, "serve_settings_ytdlp_daily_check_test")

    calls = {"local": 0, "latest": 0}

    def fake_local():
        calls["local"] += 1
        return "2026.03.03"

    def fake_latest():
        calls["latest"] += 1
        return "2026.03.13"

    monkeypatch.setattr(module, "_get_local_ytdlp_version", fake_local)
    monkeypatch.setattr(module, "_get_latest_ytdlp_version", fake_latest)

    first = module.maybe_check_ytdlp_update_once_per_day()
    second = module.maybe_check_ytdlp_update_once_per_day()

    assert calls == {"local": 1, "latest": 1}
    assert first["checked_on"] == second["checked_on"]
    assert first["local_version"] == "2026.03.03"
    assert first["latest_version"] == "2026.03.13"
    assert first["update_available"] is True

    saved = json.loads(module.YT_DLP_CHECK_PATH.read_text(encoding="utf-8"))
    assert saved["local_version"] == "2026.03.03"
    assert saved["latest_version"] == "2026.03.13"
    assert saved["update_available"] is True


def test_serve_settings_ytdlp_watchdog_starts_only_once(monkeypatch, tmp_path):
    monkeypatch.setenv("VIDAUDIT_CACHE_DIR", str(tmp_path / "cache"))
    module = _load_module(SERVE_SETTINGS_PATH, "serve_settings_ytdlp_watchdog_test")

    started = []

    class DummyThread:
        def __init__(self, target=None, name=None, daemon=None):
            self.target = target
            self.name = name
            self.daemon = daemon
            self._alive = False

        def start(self):
            started.append({"name": self.name, "daemon": self.daemon, "target": self.target})
            self._alive = True

        def is_alive(self):
            return self._alive

    monkeypatch.setattr(module.threading, "Thread", DummyThread)
    module._ytdlp_watchdog_thread = None

    module._ensure_ytdlp_watchdog()
    module._ensure_ytdlp_watchdog()

    assert len(started) == 1
    assert started[0]["name"] == "ytdlp-version-watchdog"
    assert started[0]["daemon"] is True
    assert started[0]["target"] == module._ytdlp_version_watchdog_loop
