from __future__ import annotations

import importlib
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from lib.anchor_scores import format_anchor_scores
from lib.benchmark_store import format_benchmark_block, match_benchmarks
from lib.cover_analysis import step_cover
from lib.heatmap import build_heatmap_summary
from lib.llm_client import get_stage_candidates, llm_chat, load_prompt, load_title
from lib.pipeline_guard import load_analysis_text, resolve_analysis_settings, resolve_lang_mode
from pipeline import (
    DEFAULT_COVER_MODE,
    _build_data_user_msg,
    _build_diagnosis_user_msg,
    _build_premise_user_msg,
    _build_scene_tagger_user_msg,
    _build_scoring_user_msg,
    _build_story_user_msg,
    _build_visual_pre_user_msg,
    _extract_benchmark_dims,
    _extract_scoring_v7_context,
    _validate_distill_output,
    _validate_scoring_output,
)

from .contracts import CanonicalStep, SkillDefinition, SkillPipelineStep
from .skill_registry import ALLOWED_ENGINE_TARGETS

DEFAULT_PROMPT_STEPS = {
    "scene_tag": "step-00-05-scene-tag",
    "premise": "step-00-09-premise",
    "story": "step-01-01-story",
    "data": "step-01-02-data",
    "visual_pre": "step-01-04-visual-precheck",
    "diagnosis": "step-01-05-diagnosis",
    "scoring": "step-01-06-scoring",
    "distill": "step-03-01-distill",
}

LLM_ROLE_OPTIONS: dict[str, dict[str, Any]] = {
    "scene_tag": {"max_tokens": 4000, "temperature": 0.2, "timeout": 180},
    "premise": {"max_tokens": 1500, "temperature": 0.2, "timeout": 120},
    "story": {"max_tokens": 4000, "temperature": 0.2, "timeout": 240},
    "data": {"max_tokens": 3000, "temperature": 0.2, "timeout": 180},
    "visual_pre": {
        "max_tokens": 1500,
        "temperature": 0.2,
        "timeout": 180,
    },
    "diagnosis": {
        "max_tokens": 4000,
        "temperature": 0.2,
        "timeout": 240,
        "min_result_len": 600,
    },
    "scoring": {
        "max_tokens": 8000,
        "temperature": 0.2,
        "timeout": 300,
        "result_validator": _validate_scoring_output,
    },
    "distill": {
        "max_tokens": 8192,
        "temperature": 0.2,
        "timeout": 300,
        "min_result_len": 1600,
        "result_validator": _validate_distill_output,
    },
}


def llm_chat_by_stage(
    stage_key: str,
    system_prompt: str,
    user_prompt: str,
    *,
    candidates: list[dict[str, Any]] | None = None,
    **kwargs: Any,
) -> tuple[str, float, dict]:
    stage_candidates = candidates or get_stage_candidates(stage_key)
    if not stage_candidates:
        raise ValueError(f"stage 未配置可用候选链: {stage_key}")
    primary_model = str(stage_candidates[0].get("model") or "").strip()
    if not primary_model:
        raise ValueError(f"stage 主模型为空: {stage_key}")
    return llm_chat(
        primary_model,
        system_prompt,
        user_prompt,
        candidates=stage_candidates,
        **kwargs,
    )


def _resolve_skill_dir(skill: SkillDefinition) -> Path:
    skill_id = str(skill.meta.get("id") or "").strip()
    if not skill_id:
        raise ValueError("skill.meta.id 缺失，无法解析 skill 目录")
    return PROJECT_ROOT / "skills" / skill_id


def run_translate_step(context: dict[str, Any]) -> tuple[str, str, Path, str, int]:
    vid = str(context.get("vid") or "")
    mode = resolve_lang_mode(str(context.get("lang_mode") or "") or None)
    effective_mode, allow_fallback, auto_translate = resolve_analysis_settings(mode)
    candidates = get_stage_candidates("translate")
    if not candidates:
        raise ValueError("translate stage 未配置可用候选链")
    primary_model = str(candidates[0].get("model") or "").strip()
    started = __import__("time").perf_counter()
    text, kind, path = load_analysis_text(
        vid,
        model=primary_model or "gpt-5.2",
        allow_source_fallback=allow_fallback,
        auto_translate_if_missing=auto_translate,
        lang_mode=effective_mode,
    )
    elapsed_ms = max(0, int(round((__import__("time").perf_counter() - started) * 1000)))
    return text, kind, path, primary_model or "translate", elapsed_ms


def _resolve_cover_metric(metrics_sink: dict[str, Any], cover_mode: str) -> dict[str, Any]:
    normalized_mode = str(cover_mode or DEFAULT_COVER_MODE or "v10_5").strip() or "v10_5"
    candidates = [
        f"step_01_03_cover_{normalized_mode}",
        "step_01_03_cover",
    ]
    for key in candidates:
        metric = metrics_sink.get(key)
        if isinstance(metric, dict) and metric:
            return metric
    for key, metric in metrics_sink.items():
        if str(key).startswith("step_01_03_cover") and isinstance(metric, dict) and metric:
            return metric
    return {}


def run_cover_step(context: dict[str, Any]) -> tuple[str, str, int, str]:
    vid = str(context.get("vid") or "")
    if vid.startswith("txt_"):
        return "", "cover:skipped", 0, "skipped"

    meta = dict(context.get("meta") or {})
    cover_mode = str(context.get("cover_mode") or DEFAULT_COVER_MODE or "v10_5")
    cover_candidates = get_stage_candidates("cover")
    if not cover_candidates:
        raise ValueError("cover stage 未配置可用候选链")
    primary_model = str(cover_candidates[0].get("model") or "").strip()
    metrics_sink: dict[str, Any] = {}
    cover_text = step_cover(
        vid,
        meta,
        cover_candidates=cover_candidates,
        metrics_sink=metrics_sink,
        subtitle_first_30s=(str(context.get("sub_text") or context.get("text") or "") or None),
        cover_mode=cover_mode,
    )
    metric = _resolve_cover_metric(metrics_sink, cover_mode)
    model_used = str(metric.get("used_model") or primary_model or "cover")
    candidate_index = int(metric.get("candidate_index") or 0)
    duration_ms = max(0, int(round(float(metric.get("sec") or 0) * 1000)))
    status = "fallback" if candidate_index > 0 or (primary_model and model_used != primary_model) else "ok"
    return cover_text, model_used, duration_ms, status


def _resolve_prompt_text(
    step: SkillPipelineStep,
    skill: SkillDefinition,
    model_name: str,
) -> str:
    if step.prompt_ref:
        prompt_path = _resolve_skill_dir(skill) / str(step.prompt_ref)
        return prompt_path.read_text(encoding="utf-8")
    prompt_step = DEFAULT_PROMPT_STEPS.get(step.role or "", step.role or step.step)
    return load_prompt(prompt_step, model_name) or load_prompt(prompt_step)


def _request_meta(step: SkillPipelineStep, context: dict[str, Any]) -> dict[str, str]:
    return {
        "stage": str(step.role or ""),
        "step": str(step.step or ""),
        "vid": str(context.get("vid") or ""),
    }


def _scoring_min_result_len(context: dict[str, Any]) -> int:
    vid = str(context.get("vid") or "")
    return 0 if vid.startswith("txt_") else 1500


def _llm_options_for_step(step: SkillPipelineStep, context: dict[str, Any]) -> dict[str, Any]:
    options = dict(LLM_ROLE_OPTIONS.get(step.role or "", {}))
    if step.role == "scoring" and "min_result_len" not in options:
        options["min_result_len"] = _scoring_min_result_len(context)
    elif step.role == "scoring":
        options["min_result_len"] = _scoring_min_result_len(context)
    return options


def _normalize_llm_output(role: str | None, raw_text: str) -> dict[str, Any]:
    if role == "scoring":
        parsed = _extract_scoring_v7_context(raw_text)
        parsed["text"] = raw_text
        return parsed
    if role == "distill":
        return {"text": raw_text, "markdown": raw_text}
    return {"text": raw_text}


def _normalize_engine_output(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        return {"text": value}
    return {"value": value}


def _build_distill_user_prompt(context: dict[str, Any]) -> str:
    vid = str(context.get("vid") or "")
    meta = dict(context.get("meta") or {})
    title = load_title(vid)
    story_out = str(context.get("story_out") or "")
    data_out = str(context.get("data_out") or "")
    scoring_out = str(context.get("scoring_out") or context.get("scoring_text") or "")
    visual_pre_out = str(context.get("visual_pre") or "")
    cover_out = str(context.get("cover_out") or "")
    premise_out = str(context.get("premise_out") or "")
    diagnosis_out = str(context.get("diagnosis_out") or "")
    corrections = str(context.get("corrections") or "")
    include_scoring = bool(context.get("include_scoring", True))
    anchors = dict(context.get("anchors") or {})
    scoring_context = _extract_scoring_v7_context(scoring_out) if include_scoring and scoring_out else {}
    is_text_vid = vid.startswith("txt_")
    heatmap_summary = build_heatmap_summary(vid, (meta.get("view_count") or 0))
    anchor_text = format_anchor_scores(anchors)

    if is_text_vid:
        user_parts = [
            "## 模式：纯台本审稿（无 heatmap / 无封面 / 无播放数据）\n",
            f"## 台本: {title}\n",
            f"\n{anchor_text}\n",
            f"\n---\n\n## 材料A: 编剧分析（爽感地图+记忆锚点+冷场预警+回报节奏诊断）\n\n{story_out}\n",
            f"\n## 材料B: 结构分析（节奏密度+钩子检查+结构均衡度+预测冷区+转折点分布）\n\n{data_out}\n",
        ]
        if premise_out:
            user_parts.append(f"\n## 材料F: 前提诊断结论\n\n{premise_out}\n")
        if include_scoring:
            if diagnosis_out:
                user_parts.append(f"\n## 材料C: 诊断阶段\n\n{diagnosis_out}\n")
            user_parts.append(
                f"\n## 材料D: 评分阶段（评分+亮点确认+薄弱段加固建议+整体节奏优化）\n\n{scoring_out}\n"
            )
    else:
        user_parts = [
            f"## 视频: {title}\n",
            f"\n{anchor_text}\n",
            f"\n## 热力图数据（YouTube观众互动）\n\n{heatmap_summary}\n",
            f"\n---\n\n## 材料A: 编剧分析（故事骨架+情绪曲线+叙事关键点+重播热点预测+问题段落+承诺兑现）\n\n{story_out}\n",
            f"\n## 材料B: 数据分析（留存诊断+冷区+热门片段+锚点校验+高基数效应）\n\n{data_out}\n",
        ]
        if premise_out:
            user_parts.append(f"\n## 材料F: 前提诊断结论\n\n{premise_out}\n")
        if include_scoring:
            if scoring_context:
                score_lines = [
                    "## 评分最终结论（直接沿用，不要重判）",
                    f"- 最终评级: {scoring_context.get('grade') or '—'}",
                    f"- 最终分: {scoring_context.get('final_score') if scoring_context.get('final_score') is not None else '—'}",
                ]
                score_map = scoring_context.get("scores") or {}
                dims = []
                for key in ["G1", "G2", "B1", "L1", "R1", "M1", "M2"]:
                    if key in score_map:
                        dims.append(f"{key}={score_map.get(key)}")
                if dims:
                    score_lines.append("- 维度分: " + " | ".join(dims))
                user_parts.append("\n" + "\n".join(score_lines) + "\n")
            if visual_pre_out:
                user_parts.append(
                    f"\n## 画面条件备注（直接沿用，不要重判）\n\n{visual_pre_out}\n"
                )
            if diagnosis_out:
                user_parts.append(
                    f"\n## 材料C: 诊断阶段\n\n{diagnosis_out}\n"
                )
            user_parts.append(f"\n## 材料D: 评分阶段\n\n{scoring_out}\n")
    if cover_out:
        user_parts.append(f"\n## 材料E: 封面分析\n\n{cover_out}\n")

    bench_dims = _extract_benchmark_dims(premise_out, meta, vid)
    bench_items = match_benchmarks(
        content_type=bench_dims.get("content_type", ""),
        audience=bench_dims.get("audience", ""),
        premise_type=bench_dims.get("premise_type", ""),
        exclude_vid=vid,
    )
    bench_block = format_benchmark_block(bench_items)
    if bench_block:
        user_parts.append(f"\n{bench_block}\n")
    if corrections:
        user_parts.append(
            "\n## ⚠ 上轮自审发现以下问题，本轮报告必须逐项修正\n\n"
            "以下问题来自上一轮自审，请在保留原有报告结构与有效内容的前提下逐项修正：\n"
            f"{corrections}\n"
        )
    return "\n".join(user_parts)


def _build_user_prompt(step_key: str, context: dict[str, Any]) -> str:
    vid = str(context.get("vid") or "")
    meta = dict(context.get("meta") or {})
    sub_text = str(context.get("sub_text") or context.get("text") or "")

    if step_key == "scene_tag":
        return _build_scene_tagger_user_msg(vid, sub_text, meta)
    if step_key == "premise":
        return _build_premise_user_msg(vid, sub_text, meta)
    if step_key == "story":
        return _build_story_user_msg(vid, sub_text, meta)
    if step_key == "data":
        return _build_data_user_msg(vid, meta, dict(context.get("anchors") or {}), sub_text=sub_text)
    if step_key == "visual_pre":
        return _build_visual_pre_user_msg(
            vid,
            meta,
            str(context.get("story_out") or ""),
            str(context.get("data_out") or ""),
        )
    if step_key == "diagnosis":
        return _build_diagnosis_user_msg(
            vid,
            meta,
            str(context.get("story_out") or ""),
            str(context.get("data_out") or ""),
            str(context.get("cover_out") or ""),
            premise_out=str(context.get("premise_out") or ""),
            visual_pre=str(context.get("visual_pre") or ""),
        )
    if step_key == "scoring":
        return _build_scoring_user_msg(
            vid,
            meta,
            str(context.get("story_out") or ""),
            str(context.get("data_out") or ""),
            str(context.get("cover_out") or ""),
            dict(context.get("anchors") or {}),
            str(context.get("diagnosis_out") or ""),
            premise_out=str(context.get("premise_out") or ""),
            visual_pre=str(context.get("visual_pre") or ""),
        )
    if step_key == "distill":
        return _build_distill_user_prompt(context)
    return str(context.get("user_prompt") or sub_text)


def run_llm_step(
    step: SkillPipelineStep,
    context: dict[str, Any],
    skill: SkillDefinition,
) -> CanonicalStep:
    stage_key = str(step.role or "").strip()
    if not stage_key or stage_key == "engine":
        raise ValueError(f"非法 LLM step role: {stage_key or '<empty>'}")

    if stage_key == "translate":
        text, kind, path, model_used, duration_ms = run_translate_step(context)
        return CanonicalStep(
            key=step.step,
            role=stage_key,
            status="ok",
            model_used=model_used,
            duration_ms=duration_ms,
            output={"text": text, "kind": kind, "path": str(path)},
            raw_text=text,
            error=None,
        )

    if stage_key == "scene_tag" and not str(context.get("vid") or "").startswith("txt_"):
        text = str(context.get("sub_text") or context.get("text") or "")
        return CanonicalStep(
            key=step.step,
            role=stage_key,
            status="skipped",
            model_used="scene_tag:skipped",
            duration_ms=0,
            output={"text": text},
            raw_text=text,
            error=None,
        )

    if stage_key == "cover":
        cover_text, model_used, duration_ms, status = run_cover_step(context)
        return CanonicalStep(
            key=step.step,
            role=stage_key,
            status=status,
            model_used=model_used,
            duration_ms=duration_ms,
            output={"text": cover_text},
            raw_text=cover_text,
            error=None,
        )

    candidates = get_stage_candidates(stage_key)
    if not candidates:
        raise ValueError(f"stage 未配置可用候选链: {stage_key}")
    primary_model = str(candidates[0].get("model") or "").strip()
    if not primary_model:
        raise ValueError(f"stage 主模型为空: {stage_key}")

    system_prompt = _resolve_prompt_text(step, skill, primary_model)
    user_prompt = _build_user_prompt(step.step, context)
    options = _llm_options_for_step(step, context)
    raw_text, elapsed_sec, usage = llm_chat_by_stage(
        stage_key,
        system_prompt,
        user_prompt,
        candidates=candidates,
        request_meta=_request_meta(step, context),
        **options,
    )
    model_used = str((usage or {}).get("_used_model") or primary_model)
    candidate_index = int((usage or {}).get("_candidate_index") or 0)
    status = "fallback" if candidate_index > 0 or model_used != primary_model else "ok"
    return CanonicalStep(
        key=step.step,
        role=stage_key,
        status=status,
        model_used=model_used,
        duration_ms=max(0, int(round(float(elapsed_sec) * 1000))),
        output=_normalize_llm_output(stage_key, raw_text),
        raw_text=raw_text,
        error=None,
    )


def run_engine_step(step: SkillPipelineStep, context: dict[str, Any]) -> CanonicalStep:
    engine_target = str(step.engine or "").strip()
    if engine_target not in ALLOWED_ENGINE_TARGETS:
        raise ValueError(f"非法 engine 目标: {engine_target}")
    module_name, _, func_name = engine_target.rpartition(".")
    if not module_name or not func_name:
        raise ValueError(f"非法 engine 目标: {engine_target}")

    module = importlib.import_module(module_name)
    fn = getattr(module, func_name)
    vid = str(context.get("vid") or "")
    meta = dict(context.get("meta") or {})

    started = __import__("time").perf_counter()
    if engine_target == "lib.anchor_scores.compute_anchor_scores":
        raw_output = fn(vid, meta)
    elif engine_target == "lib.heatmap.build_heatmap_summary":
        raw_output = fn(vid, int(meta.get("view_count") or 0))
    else:
        raw_output = fn(context)
    elapsed_ms = max(0, int(round((__import__("time").perf_counter() - started) * 1000)))

    return CanonicalStep(
        key=step.step,
        role="engine",
        status="ok",
        model_used=f"engine:{engine_target}",
        duration_ms=elapsed_ms,
        output=_normalize_engine_output(raw_output),
        raw_text=None,
        error=None,
    )


__all__ = [
    "llm_chat_by_stage",
    "run_cover_step",
    "run_engine_step",
    "run_llm_step",
    "run_translate_step",
]
