from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from VidAudit.hermes.contracts import SkillPipelineStep
from VidAudit.hermes.skill_registry import load_skill
from VidAudit.hermes.step_executor import run_engine_step, run_llm_step

ROOT = Path(__file__).resolve().parent.parent


def test_run_llm_step_uses_stage_key_candidates_without_hardcoding_model(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: dict[str, object] = {}
    skill = load_skill("maizen")
    step = next(item for item in skill.pipeline if item.step == "diagnosis")

    monkeypatch.setattr(
        "VidAudit.hermes.step_executor.load_prompt",
        lambda step_name, model=None: f"default prompt for {step_name} / {model}",
    )
    monkeypatch.setattr(
        "VidAudit.hermes.step_executor.get_stage_candidates",
        lambda stage_key: [
            {
                "stage": stage_key,
                "model": "qwen3.6-plus",
                "base_url": "https://example.invalid",
                "api_key": "demo-key",
                "endpoint": "demo-endpoint",
            }
        ],
    )
    monkeypatch.setattr(
        "VidAudit.hermes.step_executor._build_user_prompt",
        lambda step_key, context: f"user prompt for {step_key} / {context['vid']}",
    )

    def fake_llm_chat(model: str, system_prompt: str, user_prompt: str, **kwargs):
        calls["model"] = model
        calls["system_prompt"] = system_prompt
        calls["user_prompt"] = user_prompt
        calls["kwargs"] = kwargs
        return "diagnosis body", 1.25, {"_used_model": model, "total_tokens": 123}

    monkeypatch.setattr("VidAudit.hermes.step_executor.llm_chat", fake_llm_chat)

    result = run_llm_step(
        step,
        {
            "vid": "demo_vid",
            "meta": {"channel": "maizen"},
            "story_out": "story block",
            "data_out": "data block",
            "cover_out": "cover block",
            "premise_out": "premise block",
            "visual_pre": "visual pre block",
            "anchors": {"G1": {"anchor": 7.0}},
        },
        skill,
    )

    assert result.key == "diagnosis"
    assert result.role == "diagnosis"
    assert result.status == "ok"
    assert result.model_used == "qwen3.6-plus"
    assert result.raw_text == "diagnosis body"
    assert result.output == {"text": "diagnosis body"}
    assert result.duration_ms == 1250
    assert calls["model"] == "qwen3.6-plus"
    kwargs = calls["kwargs"]
    assert kwargs["candidates"][0]["stage"] == "diagnosis"
    assert kwargs["request_meta"]["stage"] == "diagnosis"
    assert kwargs["temperature"] == 0.2
    assert kwargs["timeout"] > 0
    assert "base_url" not in kwargs
    assert "api_key" not in kwargs


def test_run_llm_step_prefers_skill_prompt_ref(monkeypatch: pytest.MonkeyPatch) -> None:
    skill = load_skill("maizen")
    step = next(item for item in skill.pipeline if item.step == "scoring")
    prompt_path = ROOT / "skills" / "maizen" / "prompts" / "scoring.md"

    monkeypatch.setattr(
        "VidAudit.hermes.step_executor.get_stage_candidates",
        lambda stage_key: [{"stage": stage_key, "model": "MiMo-V2-Omni"}],
    )
    monkeypatch.setattr(
        "VidAudit.hermes.step_executor._build_user_prompt",
        lambda step_key, context: "scoring user prompt",
    )

    captured: dict[str, object] = {}

    def fake_llm_chat(model: str, system_prompt: str, user_prompt: str, **kwargs):
        captured["system_prompt"] = system_prompt
        return "score text", 0.5, {"_used_model": model}

    monkeypatch.setattr("VidAudit.hermes.step_executor.llm_chat", fake_llm_chat)

    result = run_llm_step(step, {"vid": "demo_vid", "meta": {}}, skill)

    assert result.status == "ok"
    assert str(captured["system_prompt"]).startswith(prompt_path.read_text(encoding="utf-8")[:30])


def test_run_llm_step_translate_uses_legacy_subtitle_loader(monkeypatch: pytest.MonkeyPatch) -> None:
    skill = load_skill("maizen")
    step = next(item for item in skill.pipeline if item.step == "translate")
    calls: dict[str, object] = {}

    monkeypatch.setattr(
        "VidAudit.hermes.step_executor.run_translate_step",
        lambda context: (
            "已准备好的中文字幕",
            "zh",
            Path("/tmp/demo.zh.txt"),
            "MiMo-V2-Omni",
            321,
        ),
    )

    def should_not_run(*args, **kwargs):
        raise AssertionError("translate step 不应走通用 llm_chat")

    monkeypatch.setattr("VidAudit.hermes.step_executor.llm_chat", should_not_run)
    monkeypatch.setattr(
        "VidAudit.hermes.step_executor.load_prompt",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("translate step 不应读取通用 prompt")),
    )

    result = run_llm_step(step, {"vid": "demo_vid", "meta": {}}, skill)

    assert result.key == "translate"
    assert result.role == "translate"
    assert result.status == "ok"
    assert result.model_used == "MiMo-V2-Omni"
    assert result.duration_ms == 321
    assert result.output == {
        "text": "已准备好的中文字幕",
        "kind": "zh",
        "path": "/tmp/demo.zh.txt",
    }
    assert result.raw_text == "已准备好的中文字幕"


def test_run_llm_step_marks_fallback_status_when_candidate_switches(monkeypatch: pytest.MonkeyPatch) -> None:
    skill = load_skill("maizen")
    step = next(item for item in skill.pipeline if item.step == "diagnosis")

    monkeypatch.setattr(
        "VidAudit.hermes.step_executor.get_stage_candidates",
        lambda stage_key: [
            {"stage": stage_key, "model": "primary-model"},
            {"stage": stage_key, "model": "backup-model"},
        ],
    )
    monkeypatch.setattr(
        "VidAudit.hermes.step_executor._build_user_prompt",
        lambda step_key, context: "diagnosis user prompt",
    )
    monkeypatch.setattr(
        "VidAudit.hermes.step_executor.load_prompt",
        lambda step_name, model=None: "diagnosis prompt",
    )

    def fake_llm_chat(model: str, system_prompt: str, user_prompt: str, **kwargs):
        return "fallback diagnosis", 0.6, {
            "_used_model": "backup-model",
            "_candidate_index": 1,
        }

    monkeypatch.setattr("VidAudit.hermes.step_executor.llm_chat", fake_llm_chat)

    result = run_llm_step(step, {"vid": "demo_vid", "meta": {}}, skill)

    assert result.status == "fallback"
    assert result.model_used == "backup-model"


def test_run_engine_step_imports_and_executes_whitelisted_function(monkeypatch: pytest.MonkeyPatch) -> None:
    step = SkillPipelineStep(
        step="heatmap_anchor",
        role="engine",
        engine="lib.anchor_scores.compute_anchor_scores",
    )

    def fake_import_module(module_name: str):
        assert module_name == "lib.anchor_scores"
        return SimpleNamespace(
            compute_anchor_scores=lambda vid, meta: {"G1": {"anchor": 7.4}, "mode": "video"}
        )

    monkeypatch.setattr("VidAudit.hermes.step_executor.importlib.import_module", fake_import_module)

    result = run_engine_step(step, {"vid": "demo_vid", "meta": {"duration": 123}})

    assert result.key == "heatmap_anchor"
    assert result.role == "engine"
    assert result.status == "ok"
    assert result.model_used == "engine:lib.anchor_scores.compute_anchor_scores"
    assert result.output == {"G1": {"anchor": 7.4}, "mode": "video"}
    assert result.duration_ms >= 0


def test_run_llm_step_cover_uses_legacy_cover_entry(monkeypatch: pytest.MonkeyPatch) -> None:
    skill = load_skill("maizen")
    step = next(item for item in skill.pipeline if item.step == "cover")
    captured: dict[str, object] = {}

    monkeypatch.setattr(
        "VidAudit.hermes.step_executor.get_stage_candidates",
        lambda stage_key: [{"stage": stage_key, "model": "Gemini-3-Flash"}],
    )

    def fake_step_cover(
        vid: str,
        meta: dict,
        *,
        cover_candidates: list[dict],
        metrics_sink: dict | None = None,
        subtitle_first_30s: str | None = None,
        cover_mode: str = "v10_5",
        compare_sink: dict | None = None,
    ) -> str:
        captured["vid"] = vid
        captured["meta"] = dict(meta)
        captured["cover_candidates"] = list(cover_candidates)
        captured["subtitle_first_30s"] = subtitle_first_30s
        captured["cover_mode"] = cover_mode
        if metrics_sink is not None:
            metrics_sink["step_01_03_cover_v10_5"] = {
                "sec": 0.42,
                "used_model": "Gemini-3-Flash",
                "candidate_index": 0,
            }
        return "cover markdown"

    monkeypatch.setattr("VidAudit.hermes.step_executor.step_cover", fake_step_cover)
    monkeypatch.setattr(
        "VidAudit.hermes.step_executor.llm_chat",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("cover step 不应走通用 llm_chat")),
    )
    monkeypatch.setattr(
        "VidAudit.hermes.step_executor.load_prompt",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("cover step 不应读取通用 prompt")),
    )

    result = run_llm_step(
        step,
        {
            "vid": "demo_vid",
            "meta": {"channel": "maizen"},
            "sub_text": "opening subtitle block",
            "cover_mode": "v10_5",
        },
        skill,
    )

    assert captured["vid"] == "demo_vid"
    assert captured["subtitle_first_30s"] == "opening subtitle block"
    assert captured["cover_mode"] == "v10_5"
    assert captured["cover_candidates"] == [{"stage": "cover", "model": "Gemini-3-Flash"}]
    assert result.key == "cover"
    assert result.role == "cover"
    assert result.status == "ok"
    assert result.model_used == "Gemini-3-Flash"
    assert result.duration_ms == 420
    assert result.output == {"text": "cover markdown"}
    assert result.raw_text == "cover markdown"


def test_run_llm_step_scene_tag_skips_non_text_video(monkeypatch: pytest.MonkeyPatch) -> None:
    skill = load_skill("maizen")
    step = next(item for item in skill.pipeline if item.step == "scene_tag")

    monkeypatch.setattr(
        "VidAudit.hermes.step_executor.llm_chat",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("普通视频的 scene_tag 不应走 llm_chat")),
    )
    monkeypatch.setattr(
        "VidAudit.hermes.step_executor.load_prompt",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("普通视频的 scene_tag 不应读取 prompt")),
    )

    result = run_llm_step(
        step,
        {
            "vid": "demo_vid",
            "meta": {"channel": "maizen", "duration": 25},
            "sub_text": "[00:00] hello world",
        },
        skill,
    )

    assert result.key == "scene_tag"
    assert result.role == "scene_tag"
    assert result.status == "skipped"
    assert result.model_used == "scene_tag:skipped"
    assert result.duration_ms == 0
    assert result.output == {"text": "[00:00] hello world"}
    assert result.raw_text == "[00:00] hello world"



def test_run_engine_step_rejects_non_whitelisted_target() -> None:
    step = SkillPipelineStep(
        step="heatmap_anchor",
        role="engine",
        engine="os.system",
    )

    with pytest.raises(ValueError, match="os.system"):
        run_engine_step(step, {"vid": "demo_vid", "meta": {}})
