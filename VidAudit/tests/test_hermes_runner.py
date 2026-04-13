from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path

import pytest

from VidAudit.hermes.contracts import CanonicalStep, SkillDefinition, SkillPipelineStep
from VidAudit.hermes.runner import HermesPrerequisiteStepError, HermesRunner


def _build_skill(*steps: SkillPipelineStep) -> SkillDefinition:
    return SkillDefinition(
        meta={
            "id": "maizen",
            "version": "0.1.0",
            "channel_match": {"channels": ["maizen"]},
            "description": "Maizen pilot skill",
            "status": "draft",
        },
        pipeline=list(steps),
        scoring={
            "dimensions": ["G1", "G2", "B1", "L1", "R1", "M1", "M2"],
            "owner": "backend",
            "formula": "score_v7",
        },
        legacy_compat={"enabled": True, "report_md_template": "default_v7"},
    )


def test_runner_executes_pipeline_in_order_and_writes_result(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    skill = _build_skill(
        SkillPipelineStep(step="translate", role="translate"),
        SkillPipelineStep(
            step="heatmap_anchor",
            role="engine",
            engine="lib.anchor_scores.compute_anchor_scores",
        ),
        SkillPipelineStep(step="data", role="data"),
    )
    runner = HermesRunner(skill=skill, vid="demo_vid", channel="maizen", work_dir=tmp_path)
    seen_contexts: dict[str, dict] = {}

    monkeypatch.setattr(
        "VidAudit.hermes.runner.load_metadata",
        lambda vid: {"channel": "maizen", "view_count": 123, "title": "Demo"},
    )

    def fake_run_llm_step(step: SkillPipelineStep, context: dict, _: SkillDefinition) -> CanonicalStep:
        seen_contexts[step.step] = dict(context)
        if step.step == "translate":
            return CanonicalStep(
                key="translate",
                role="translate",
                status="ok",
                model_used="translate-model",
                duration_ms=12,
                output={"text": "u4e2du6587u5b57u5e55", "kind": "zh", "path": "/tmp/demo.zh.txt"},
                raw_text="u4e2du6587u5b57u5e55",
                error=None,
            )
        return CanonicalStep(
            key=step.step,
            role=step.role or "",
            status="ok",
            model_used=f"{step.step}-model",
            duration_ms=34,
            output={"text": f"{step.step} output"},
            raw_text=f"{step.step} output",
            error=None,
        )

    def fake_run_engine_step(step: SkillPipelineStep, context: dict) -> CanonicalStep:
        seen_contexts[step.step] = dict(context)
        return CanonicalStep(
            key=step.step,
            role="engine",
            status="ok",
            model_used="engine:lib.anchor_scores.compute_anchor_scores",
            duration_ms=7,
            output={"mode": "video", "G1": {"anchor": 7.1}},
            raw_text=None,
            error=None,
        )

    monkeypatch.setattr("VidAudit.hermes.runner.run_llm_step", fake_run_llm_step)
    monkeypatch.setattr("VidAudit.hermes.runner.run_engine_step", fake_run_engine_step)

    result = runner.run()

    assert [step.key for step in result.steps] == ["translate", "heatmap_anchor", "data"]
    assert seen_contexts["heatmap_anchor"]["sub_text"] == "u4e2du6587u5b57u5e55"
    assert seen_contexts["data"]["anchors"] == {"mode": "video", "G1": {"anchor": 7.1}}
    assert (tmp_path / "hermes_result.json").exists()


def test_runner_executes_full_maizen_pipeline_order_and_context(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    skill = _build_skill(
        SkillPipelineStep(step="translate", role="translate"),
        SkillPipelineStep(step="scene_tag", role="scene_tag"),
        SkillPipelineStep(step="premise", role="premise"),
        SkillPipelineStep(step="heatmap_anchor", role="engine", engine="lib.anchor_scores.compute_anchor_scores"),
        SkillPipelineStep(step="story", role="story"),
        SkillPipelineStep(step="data", role="data"),
        SkillPipelineStep(step="cover", role="cover"),
        SkillPipelineStep(step="visual_pre", role="visual_pre"),
        SkillPipelineStep(step="diagnosis", role="diagnosis"),
        SkillPipelineStep(step="scoring", role="scoring"),
        SkillPipelineStep(step="distill", role="distill"),
    )
    runner = HermesRunner(skill=skill, vid="demo_vid", channel="maizen", work_dir=tmp_path)
    seen_contexts: dict[str, dict] = {}

    monkeypatch.setattr(
        "VidAudit.hermes.runner.load_metadata",
        lambda vid: {"channel": "maizen", "view_count": 123, "title": "Demo", "duration": 90},
    )

    outputs = {
        "translate": {"text": "中文字幕", "kind": "zh", "path": "/tmp/demo.zh.txt"},
        "scene_tag": {"text": "[S01] scene"},
        "premise": {"text": "premise body"},
        "story": {"text": "story body"},
        "data": {"text": "data body"},
        "cover": {"text": "cover body"},
        "visual_pre": {"text": "visual pre body"},
        "diagnosis": {"text": "diagnosis body"},
        "scoring": {
            "text": "scoring body",
            "scores": {"G1": 7.0, "G2": 7.0, "B1": 7.0, "L1": 7.0, "R1": 7.0, "M1": 7.0, "M2": 7.0},
        },
        "distill": {"text": "distill body", "markdown": "distill body"},
    }

    def fake_run_llm_step(step: SkillPipelineStep, context: dict, _: SkillDefinition) -> CanonicalStep:
        seen_contexts[step.step] = dict(context)
        payload = outputs[step.step]
        return CanonicalStep(
            key=step.step,
            role=step.role or "",
            status="ok",
            model_used=f"{step.step}-model",
            duration_ms=10,
            output=payload,
            raw_text=str(payload.get("text") or ""),
            error=None,
        )

    def fake_run_engine_step(step: SkillPipelineStep, context: dict) -> CanonicalStep:
        seen_contexts[step.step] = dict(context)
        return CanonicalStep(
            key=step.step,
            role="engine",
            status="ok",
            model_used="engine:lib.anchor_scores.compute_anchor_scores",
            duration_ms=8,
            output={"mode": "video", "G1": {"anchor": 7.2}},
            raw_text=None,
            error=None,
        )

    monkeypatch.setattr("VidAudit.hermes.runner.run_llm_step", fake_run_llm_step)
    monkeypatch.setattr("VidAudit.hermes.runner.run_engine_step", fake_run_engine_step)
    monkeypatch.setattr("VidAudit.hermes.runner.compute_score_v7", lambda scores: {"final_score": 7.0, "grade": "A"})

    result = runner.run()

    assert [step.key for step in result.steps] == [
        "translate",
        "scene_tag",
        "premise",
        "heatmap_anchor",
        "story",
        "data",
        "cover",
        "visual_pre",
        "diagnosis",
        "scoring",
        "distill",
    ]
    assert seen_contexts["scene_tag"]["sub_text"] == "中文字幕"
    assert seen_contexts["story"]["sub_text"] == "[S01] scene"
    assert seen_contexts["story"]["premise_out"] == "premise body"
    assert seen_contexts["data"]["anchors"] == {"mode": "video", "G1": {"anchor": 7.2}}
    assert seen_contexts["visual_pre"]["story_out"] == "story body"
    assert seen_contexts["visual_pre"]["data_out"] == "data body"
    assert seen_contexts["diagnosis"]["cover_out"] == "cover body"
    assert seen_contexts["diagnosis"]["visual_pre"] == "visual pre body"
    assert seen_contexts["scoring"]["diagnosis_out"] == "diagnosis body"
    assert seen_contexts["distill"]["scoring_out"] == "scoring body"
    assert result.total_score == 7.0
    assert result.grade == "A"


def test_runner_computes_total_score_and_grade_from_scoring_step(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    skill = _build_skill(
        SkillPipelineStep(step="scoring", role="scoring"),
        SkillPipelineStep(step="distill", role="distill"),
    )
    runner = HermesRunner(
        skill=skill, vid="demo_vid", channel="maizen", work_dir=tmp_path,
        extra_context={"story_out": "story body"},
    )
    captured_scores: dict[str, float] = {}

    monkeypatch.setattr(
        "VidAudit.hermes.runner.load_metadata",
        lambda vid: {"channel": "maizen", "view_count": 123, "title": "Demo"},
    )

    def fake_run_llm_step(step: SkillPipelineStep, context: dict, _: SkillDefinition) -> CanonicalStep:
        if step.step == "scoring":
            return CanonicalStep(
                key="scoring",
                role="scoring",
                status="ok",
                model_used="scoring-model",
                duration_ms=15,
                output={
                    "scores": {
                        "G1": 8.0,
                        "G2": 7.5,
                        "B1": 7.0,
                        "L1": 7.0,
                        "R1": 6.5,
                        "M1": 7.5,
                        "M2": 8.0,
                    },
                    "text": "scoring markdown",
                },
                raw_text="scoring markdown",
                error=None,
            )
        return CanonicalStep(
            key="distill",
            role="distill",
            status="ok",
            model_used="distill-model",
            duration_ms=20,
            output={"text": "distill body", "markdown": "distill body"},
            raw_text="distill body",
            error=None,
        )

    def fake_compute_score_v7(scores: dict) -> dict:
        captured_scores.update(scores)
        return {"final_score": 7.84, "grade": "A"}

    monkeypatch.setattr("VidAudit.hermes.runner.run_llm_step", fake_run_llm_step)
    monkeypatch.setattr("VidAudit.hermes.runner.compute_score_v7", fake_compute_score_v7)

    result = runner.run()

    assert captured_scores == {
        "G1": 8.0,
        "G2": 7.5,
        "B1": 7.0,
        "L1": 7.0,
        "R1": 6.5,
        "M1": 7.5,
        "M2": 8.0,
    }
    assert result.total_score == 7.84
    assert result.grade == "A"
    assert result.dimensions["G1"].score == 8.0
    assert result.legacy_compat.G1 == 8.0
    assert result.distill_markdown == "distill body"


def test_runner_keeps_going_after_non_prerequisite_step_error(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """data u62a5u9519u4f46u4e0du662f prerequisiteuff0cu540eu7eed cover u5e94u7167u5e38u8dd1u3002"""
    skill = _build_skill(
        SkillPipelineStep(step="data", role="data"),
        SkillPipelineStep(step="cover", role="cover"),
    )
    runner = HermesRunner(skill=skill, vid="demo_vid", channel="maizen", work_dir=tmp_path)

    monkeypatch.setattr(
        "VidAudit.hermes.runner.load_metadata",
        lambda vid: {"channel": "maizen", "view_count": 123, "title": "Demo"},
    )

    def fake_run_llm_step(step: SkillPipelineStep, context: dict, _: SkillDefinition) -> CanonicalStep:
        if step.step == "data":
            raise RuntimeError("data boom")
        return CanonicalStep(
            key="cover",
            role="cover",
            status="ok",
            model_used="cover-model",
            duration_ms=20,
            output={"text": "cover after error"},
            raw_text="cover after error",
            error=None,
        )

    monkeypatch.setattr("VidAudit.hermes.runner.run_llm_step", fake_run_llm_step)

    result = runner.run()

    assert [step.key for step in result.steps] == ["data", "cover"]
    assert result.steps[0].status == "error"
    assert result.steps[0].error == "data boom"
    assert result.steps[1].status == "ok"


def test_runner_raises_prerequisite_error_for_translate_step(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    skill = _build_skill(
        SkillPipelineStep(step="translate", role="translate"),
        SkillPipelineStep(step="distill", role="distill"),
    )
    runner = HermesRunner(skill=skill, vid="demo_vid", channel="maizen", work_dir=tmp_path)

    monkeypatch.setattr(
        "VidAudit.hermes.runner.load_metadata",
        lambda vid: {"channel": "maizen", "view_count": 123, "title": "Demo"},
    )

    def fake_run_llm_step(step: SkillPipelineStep, context: dict, _: SkillDefinition) -> CanonicalStep:
        raise RuntimeError("translate boom")

    monkeypatch.setattr("VidAudit.hermes.runner.run_llm_step", fake_run_llm_step)

    with pytest.raises(HermesPrerequisiteStepError, match="translate") as exc_info:
        runner.run()

    assert exc_info.value.failed_step.key == "translate"
    assert exc_info.value.failed_step.status == "error"
    assert exc_info.value.partial_steps[0].error == "translate boom"


def test_runner_skips_scene_tag_prerequisite_for_normal_video(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    skill = _build_skill(
        SkillPipelineStep(step="translate", role="translate"),
        SkillPipelineStep(step="scene_tag", role="scene_tag"),
        SkillPipelineStep(step="distill", role="distill"),
    )
    runner = HermesRunner(
        skill=skill, vid="demo_vid", channel="maizen", work_dir=tmp_path,
        extra_context={"scoring_out": "pre-filled"},
    )

    monkeypatch.setattr(
        "VidAudit.hermes.runner.load_metadata",
        lambda vid: {"channel": "maizen", "view_count": 123, "title": "Demo", "duration": 25},
    )

    def fake_run_llm_step(step: SkillPipelineStep, context: dict, _: SkillDefinition) -> CanonicalStep:
        if step.step == "translate":
            return CanonicalStep(
                key="translate",
                role="translate",
                status="ok",
                model_used="translate-model",
                duration_ms=12,
                output={"text": "中文字幕", "kind": "zh", "path": "/tmp/demo.zh.txt"},
                raw_text="中文字幕",
                error=None,
            )
        if step.step == "scene_tag":
            return CanonicalStep(
                key="scene_tag",
                role="scene_tag",
                status="skipped",
                model_used="scene_tag:skipped",
                duration_ms=0,
                output={"text": "中文字幕"},
                raw_text="中文字幕",
                error=None,
            )
        return CanonicalStep(
            key="distill",
            role="distill",
            status="ok",
            model_used="distill-model",
            duration_ms=20,
            output={"text": "distill body", "markdown": "distill body"},
            raw_text="distill body",
            error=None,
        )

    monkeypatch.setattr("VidAudit.hermes.runner.run_llm_step", fake_run_llm_step)

    result = runner.run()

    assert [step.key for step in result.steps] == ["translate", "scene_tag", "distill"]
    assert result.steps[1].status == "skipped"
    assert result.steps[2].status == "ok"



def test_runner_skips_downstream_steps_when_dependency_missing(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """premise 失败 → story/diagnosis/scoring/distill 全部 skip，不再调 LLM。"""
    skill = _build_skill(
        SkillPipelineStep(step="translate", role="translate"),
        SkillPipelineStep(step="premise", role="premise"),
        SkillPipelineStep(step="heatmap_anchor", role="engine", engine="lib.anchor_scores.compute_anchor_scores"),
        SkillPipelineStep(step="story", role="story"),
        SkillPipelineStep(step="data", role="data"),
        SkillPipelineStep(step="cover", role="cover"),
        SkillPipelineStep(step="visual_pre", role="visual_pre"),
        SkillPipelineStep(step="diagnosis", role="diagnosis"),
        SkillPipelineStep(step="scoring", role="scoring"),
        SkillPipelineStep(step="distill", role="distill"),
    )
    runner = HermesRunner(skill=skill, vid="demo_vid", channel="maizen", work_dir=tmp_path)
    llm_called_steps: list[str] = []

    monkeypatch.setattr(
        "VidAudit.hermes.runner.load_metadata",
        lambda vid: {"channel": "maizen", "view_count": 123, "title": "Demo"},
    )

    def fake_run_llm_step(step: SkillPipelineStep, context: dict, _: SkillDefinition) -> CanonicalStep:
        llm_called_steps.append(step.step)
        if step.step == "translate":
            return CanonicalStep(
                key="translate", role="translate", status="ok",
                model_used="t", duration_ms=10,
                output={"text": "字幕", "kind": "zh", "path": "/tmp/demo.zh.txt"},
                raw_text="字幕", error=None,
            )
        if step.step == "premise":
            raise RuntimeError("premise API 502")
        # data / cover / visual_pre 不依赖 premise，应该正常跑
        return CanonicalStep(
            key=step.step, role=step.role or "", status="ok",
            model_used=f"{step.step}-m", duration_ms=5,
            output={"text": f"{step.step} ok"},
            raw_text=f"{step.step} ok", error=None,
        )

    def fake_run_engine_step(step: SkillPipelineStep, context: dict) -> CanonicalStep:
        return CanonicalStep(
            key=step.step, role="engine", status="ok",
            model_used="engine:anchor", duration_ms=3,
            output={"mode": "video", "G1": {"anchor": 7.0}},
            raw_text=None, error=None,
        )

    monkeypatch.setattr("VidAudit.hermes.runner.run_llm_step", fake_run_llm_step)
    monkeypatch.setattr("VidAudit.hermes.runner.run_engine_step", fake_run_engine_step)

    result = runner.run()

    step_map = {s.key: s for s in result.steps}
    # premise 本身是 error
    assert step_map["premise"].status == "error"
    # story 依赖 premise_out → 应该被 skip
    assert step_map["story"].status == "skipped", "story 应该因缺少 premise_out 被 skip"
    # diagnosis 依赖 story_out → skip
    assert step_map["diagnosis"].status == "skipped"
    # scoring 依赖 story_out → skip
    assert step_map["scoring"].status == "skipped"
    # distill 依赖 scoring_out → skip
    assert step_map["distill"].status == "skipped"
    # data / cover / visual_pre 不依赖 premise，应该正常跑
    assert step_map["data"].status == "ok"
    assert step_map["cover"].status == "ok"
    assert step_map["visual_pre"].status == "ok"
    # story/diagnosis/scoring/distill 不应该调用 LLM
    assert "story" not in llm_called_steps
    assert "diagnosis" not in llm_called_steps
    assert "scoring" not in llm_called_steps
    assert "distill" not in llm_called_steps


def test_runner_real_scene_tag_step_writes_result_json(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir(parents=True)
    vid = "txt_demo_real_scene"
    subtitle_text = "[00:00] 兄弟出门冒险\n[00:12] 他们发现神秘房子\n"
    (cache_dir / f"{vid}.zh.txt").write_text(subtitle_text, encoding="utf-8")
    (cache_dir / f"{vid}.en.txt").write_text(subtitle_text, encoding="utf-8")
    (cache_dir / f"{vid}.meta.json").write_text(
        json.dumps(
            {
                "title": "Demo Maizen Video",
                "channel": "maizen",
                "uploader": "maizen",
                "duration": 95,
                "view_count": 3210,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (cache_dir / f"{vid}.title").write_text("Demo Maizen Video", encoding="utf-8")

    monkeypatch.setenv("VIDAUDIT_CACHE_DIR", str(cache_dir))

    for module_name in [
        "lib.common_utils",
        "lib.llm_client",
        "lib.pipeline_guard",
        "pipeline",
        "VidAudit.hermes.step_executor",
        "VidAudit.hermes.runner",
    ]:
        sys.modules.pop(module_name, None)

    llm_client = importlib.import_module("lib.llm_client")
    step_executor = importlib.import_module("VidAudit.hermes.step_executor")
    runner_module = importlib.import_module("VidAudit.hermes.runner")

    skill = _build_skill(
        SkillPipelineStep(step="translate", role="translate"),
        SkillPipelineStep(step="scene_tag", role="scene_tag"),
        SkillPipelineStep(step="distill", role="distill"),
    )
    runner = runner_module.HermesRunner(
        skill=skill,
        vid=vid,
        channel="maizen",
        work_dir=tmp_path / "out",
    )

    monkeypatch.setattr(
        runner_module,
        "load_metadata",
        lambda target_vid: llm_client.load_metadata(target_vid),
    )
    monkeypatch.setattr(
        step_executor,
        "load_prompt",
        lambda step_name, model=None: f"prompt::{step_name}::{model or 'default'}",
    )

    def fake_llm_chat(model: str, system_prompt: str, user_prompt: str, **kwargs):
        if kwargs.get("request_meta", {}).get("step") == "scene_tag":
            return "[S01] 开场\n[S02] 发现房子", 0.08, {"_used_model": model, "total_tokens": 66}
        return "distill body", 0.03, {"_used_model": model, "total_tokens": 12}

    monkeypatch.setattr(step_executor, "llm_chat", fake_llm_chat)

    result = runner.run()

    assert [step.key for step in result.steps] == ["translate", "scene_tag", "distill"]
    assert result.steps[0].status == "ok"
    assert result.steps[1].raw_text == "[S01] 开场\n[S02] 发现房子"
    output_path = tmp_path / "out" / "hermes_result.json"
    assert output_path.exists()
    payload = json.loads(output_path.read_text(encoding="utf-8"))
    assert payload["vid"] == vid
    assert payload["steps"][1]["key"] == "scene_tag"
