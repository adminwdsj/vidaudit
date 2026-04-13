from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from lib.llm_client import load_metadata
from lib.score_grading import compute_score_v7

from .contracts import CanonicalResult, CanonicalStep, DimScore, LegacyCompatBlock, SkillDefinition, SkillPipelineStep
from .step_executor import run_engine_step, run_llm_step

PREREQUISITE_STEPS = {"translate", "scene_tag"}
DIMENSION_KEYS = ["G1", "G2", "B1", "L1", "R1", "M1", "M2"]
# 每个步骤需要哪些 context key 非空才有意义——上游挂了就 skip，不白烧 LLM
STEP_REQUIRED_CONTEXT: dict[str, list[str]] = {
    "story": ["premise_out"],
    "diagnosis": ["story_out"],
    "scoring": ["story_out"],
    "distill": ["scoring_out"],
}

STEP_OUTPUT_CONTEXT_MAP = {
    "translate": "sub_text",
    "scene_tag": "scene_out",
    "premise": "premise_out",
    "story": "story_out",
    "data": "data_out",
    "cover": "cover_out",
    "visual_pre": "visual_pre",
    "diagnosis": "diagnosis_out",
    "scoring": "scoring_out",
    "distill": "distill_out",
}


@dataclass(slots=True)
class HermesPrerequisiteStepError(RuntimeError):
    failed_step: CanonicalStep
    partial_steps: list[CanonicalStep]

    def __post_init__(self) -> None:
        RuntimeError.__init__(self, f"前置步骤失败，需退回老 pipeline: {self.failed_step.key}")


def _log_step(vid: str, skill_id: str, step: CanonicalStep) -> None:
    model = step.model_used or "-"
    print(
        f"[hermes] vid={vid} skill={skill_id} step={step.key} role={step.role} model={model} status={step.status} dur={step.duration_ms}",
        flush=True,
    )


class HermesRunner:
    def __init__(self, *, skill: SkillDefinition, vid: str, channel: str, work_dir: Path, extra_context: dict[str, Any] | None = None):
        self.skill = skill
        self.vid = str(vid)
        self.channel = str(channel)
        self.work_dir = Path(work_dir)
        self.extra_context = dict(extra_context or {})

    def run(self) -> CanonicalResult:
        meta = dict(load_metadata(self.vid) or {})
        incoming_meta = dict(self.extra_context.get("meta") or {})
        if incoming_meta:
            merged_meta = dict(incoming_meta)
            merged_meta.update(meta)
            meta = merged_meta
        context: dict[str, Any] = {
            "vid": self.vid,
            "channel": self.channel,
            "meta": meta,
            "text": "",
            "sub_text": "",
            "anchors": {},
            **{k: v for k, v in self.extra_context.items() if k != "meta"},
        }
        steps: list[CanonicalStep] = []

        skill_id = str(self.skill.meta.get("id") or "")
        for step in self.skill.pipeline:
            missing = self._check_required_context(step, context)
            if missing:
                skipped = CanonicalStep(
                    key=step.step,
                    role=str(step.role or ""),
                    status="skipped",
                    model_used="",
                    duration_ms=0,
                    output={},
                    raw_text=None,
                    error=f"\u4e0a\u6e38\u7f3a\u5931: {', '.join(missing)}",
                )
                steps.append(skipped)
                _log_step(self.vid, skill_id, skipped)
                continue
            result = self._run_single_step(step, context, steps)
            steps.append(result)
            self._update_context(context, result)
            _log_step(self.vid, skill_id, result)

        dimensions = self._build_dimensions(steps)
        total_score, grade = self._finalize_score(dimensions)
        distill_markdown = self._resolve_distill_markdown(steps)
        legacy_compat = self._build_legacy_compat(dimensions, total_score, grade)

        result = CanonicalResult(
            vid=self.vid,
            skill_id=str(self.skill.meta.get("id") or ""),
            skill_version=str(self.skill.meta.get("version") or ""),
            channel=self.channel,
            created_at=datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
            steps=steps,
            dimensions=dimensions,
            total_score=total_score,
            grade=grade,
            distill_markdown=distill_markdown,
            legacy_compat=legacy_compat,
        )
        self._write_result(result)
        return result

    def _check_required_context(
        self,
        step: SkillPipelineStep,
        context: dict[str, Any],
    ) -> list[str]:
        """返回缺失的 context key 列表；空列表表示依赖全部满足。"""
        required = STEP_REQUIRED_CONTEXT.get(step.step, [])
        return [k for k in required if not context.get(k)]

    def _run_single_step(
        self,
        step: SkillPipelineStep,
        context: dict[str, Any],
        finished_steps: list[CanonicalStep],
    ) -> CanonicalStep:
        try:
            if str(step.role or "") == "engine":
                return run_engine_step(step, context)
            return run_llm_step(step, context, self.skill)
        except Exception as exc:
            failed_step = CanonicalStep(
                key=step.step,
                role=str(step.role or ""),
                status="error",
                model_used="",
                duration_ms=0,
                output={},
                raw_text=None,
                error=str(exc),
            )
            if step.step in PREREQUISITE_STEPS:
                raise HermesPrerequisiteStepError(failed_step=failed_step, partial_steps=[*finished_steps, failed_step]) from exc
            return failed_step

    def _update_context(self, context: dict[str, Any], step: CanonicalStep) -> None:
        output = dict(step.output or {})
        if step.key == "translate":
            text = str(output.get("text") or "")
            context["text"] = text
            context["sub_text"] = text
        elif step.key == "scene_tag":
            text = str(output.get("text") or "")
            context["scene_out"] = text
            if text:
                context["sub_text"] = text
        elif step.key == "heatmap_anchor":
            context["anchors"] = output
        else:
            context_key = STEP_OUTPUT_CONTEXT_MAP.get(step.key)
            if context_key:
                value = output.get("markdown") if step.key == "distill" else output.get("text")
                if value is None and output:
                    value = output
                context[context_key] = value
        if step.key == "scoring" and output:
            context["scoring_text"] = output.get("text") or step.raw_text or ""

    def _build_dimensions(self, steps: list[CanonicalStep]) -> dict[str, DimScore]:
        scoring_step = next((step for step in steps if step.key == "scoring" and step.output), None)
        scores = dict((scoring_step.output or {}).get("scores") or {}) if scoring_step else {}
        dimensions: dict[str, DimScore] = {}
        for key in DIMENSION_KEYS:
            value = scores.get(key)
            dimensions[key] = DimScore(score=float(value) if value is not None else None)
        return dimensions

    def _finalize_score(self, dimensions: dict[str, DimScore]) -> tuple[float | None, str | None]:
        if str(self.skill.scoring.get("owner") or "") != "backend":
            return None, None
        score_payload = {
            key: value.score
            for key, value in dimensions.items()
            if value.score is not None
        }
        if not score_payload:
            return None, None
        v7 = compute_score_v7(score_payload)
        final_score = v7.get("final_score")
        grade = str(v7.get("grade") or "") or None
        return (float(final_score) if final_score is not None else None, grade)

    def _resolve_distill_markdown(self, steps: list[CanonicalStep]) -> str:
        distill_step = next((step for step in steps if step.key == "distill" and step.output), None)
        if not distill_step:
            return ""
        return str(distill_step.output.get("markdown") or distill_step.output.get("text") or distill_step.raw_text or "")

    def _build_legacy_compat(
        self,
        dimensions: dict[str, DimScore],
        total_score: float | None,
        grade: str | None,
    ) -> LegacyCompatBlock:
        score_rows = [
            {
                "dim": key,
                "score": dimensions[key].score,
                "evidence": dimensions[key].evidence,
                "comment": dimensions[key].comment,
            }
            for key in DIMENSION_KEYS
        ]
        return LegacyCompatBlock(
            G1=dimensions["G1"].score,
            G2=dimensions["G2"].score,
            B1=dimensions["B1"].score,
            L1=dimensions["L1"].score,
            R1=dimensions["R1"].score,
            M1=dimensions["M1"].score,
            M2=dimensions["M2"].score,
            final_score=total_score,
            grade=grade,
            score_rows=score_rows,
        )

    def _write_result(self, result: CanonicalResult) -> None:
        self.work_dir.mkdir(parents=True, exist_ok=True)
        output_path = self.work_dir / "hermes_result.json"
        output_path.write_text(
            json.dumps(result.to_dict(), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )


__all__ = ["HermesPrerequisiteStepError", "HermesRunner"]
