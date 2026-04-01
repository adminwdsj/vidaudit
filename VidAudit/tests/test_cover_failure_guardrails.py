from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _load_module(path: Path, module_name: str):
    sys.path.insert(0, str(ROOT))
    try:
        spec = importlib.util.spec_from_file_location(module_name, path)
        if spec is None or spec.loader is None:
            raise RuntimeError(f"无法加载模块: {path}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)
        return module
    finally:
        try:
            sys.path.remove(str(ROOT))
        except ValueError:
            pass


def test_cover_stage_failure_raises_and_records_failure_metric(monkeypatch):
    module = _load_module(ROOT / "lib" / "cover_analysis.py", "cover_analysis_failure_guardrails_test")

    monkeypatch.setattr(module, "resolve_cover_prompt_for_video", lambda *args, **kwargs: ("system", "generic", "analyst_generic_v10_5"))
    monkeypatch.setattr(module, "build_cover_benchmark_block", lambda **kwargs: "")
    monkeypatch.setattr(module, "_format_structural_metrics_for_cover", lambda *args, **kwargs: "")
    monkeypatch.setattr(module, "llm_chat_vision", lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("429 upstream timeout")))

    metrics: dict[str, dict] = {}
    cover_candidates = [
        {
            "model": "Gemini-3-Flash",
            "endpoint": "mcfan",
            "base_url": "https://api.mcfan.tv/v1",
            "api_key": "test-key",
            "candidate_index": 0,
        }
    ]

    with pytest.raises(RuntimeError, match=r"封面分析失败\[v10_5\]: 429 upstream timeout"):
        module._run_cover_single_stage(
            vid="Pe9O9dJ0deM",
            meta={"title": "JJ Created a Scanner To Find Mikey’s Secrets", "channel": "Maizen", "duration": 1021},
            cover_candidates=cover_candidates,
            metrics_sink=metrics,
            subtitle_first_30s="opening subtitles",
            cover_mode="v10_5",
        )

    assert metrics["step_01_03_cover_v10_5"]["failed"] is True
    assert metrics["step_01_03_cover_v10_5"]["error"] == "429 upstream timeout"
    assert metrics["step_01_03_cover_v10_5"]["attempted_model"] == "Gemini-3-Flash"



def test_pipeline_resolves_cover_model_refs_from_cover_mode_specific_metric():
    module = _load_module(ROOT / "pipeline.py", "pipeline_cover_metric_guardrails_test")

    configured_ref, used_ref = module._resolve_cover_model_refs(
        {
            "step_01_03_cover_v10_5": {
                "used_model": "Gemini-3-Flash",
                "used_endpoint": "mcfan",
            }
        },
        "v10_5",
    )

    assert configured_ref == "Gemini-3-Flash@mcfan"
    assert used_ref == "Gemini-3-Flash@mcfan"
