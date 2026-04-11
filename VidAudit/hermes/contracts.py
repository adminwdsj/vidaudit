from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any


JsonDict = dict[str, Any]


def _deep_copy(value: Any) -> Any:
    return deepcopy(value)


@dataclass(slots=True)
class DimScore:
    score: float | None
    evidence: str | None = None
    comment: str | None = None

    def to_dict(self) -> JsonDict:
        return {
            "score": self.score,
            "evidence": self.evidence,
            "comment": self.comment,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | DimScore) -> DimScore:
        if isinstance(data, cls):
            return data
        return cls(
            score=data.get("score"),
            evidence=data.get("evidence"),
            comment=data.get("comment"),
        )


@dataclass(slots=True)
class CanonicalStep:
    key: str
    role: str
    status: str
    model_used: str
    duration_ms: int
    output: JsonDict = field(default_factory=dict)
    raw_text: str | None = None
    error: str | None = None

    def to_dict(self) -> JsonDict:
        return {
            "key": self.key,
            "role": self.role,
            "status": self.status,
            "model_used": self.model_used,
            "duration_ms": self.duration_ms,
            "output": _deep_copy(self.output),
            "raw_text": self.raw_text,
            "error": self.error,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | CanonicalStep) -> CanonicalStep:
        if isinstance(data, cls):
            return data
        return cls(
            key=str(data["key"]),
            role=str(data["role"]),
            status=str(data["status"]),
            model_used=str(data["model_used"]),
            duration_ms=int(data["duration_ms"]),
            output=_deep_copy(data.get("output", {})),
            raw_text=data.get("raw_text"),
            error=data.get("error"),
        )


@dataclass(slots=True)
class LegacyCompatBlock:
    """M0 给老前端喂数据的兜底层，M2 计划下线。"""

    G1: float | None = None
    G2: float | None = None
    B1: float | None = None
    L1: float | None = None
    R1: float | None = None
    M1: float | None = None
    M2: float | None = None
    final_score: float | None = None
    grade: str | None = None
    score_rows: list[JsonDict] = field(default_factory=list)

    def to_dict(self) -> JsonDict:
        return {
            "G1": self.G1,
            "G2": self.G2,
            "B1": self.B1,
            "L1": self.L1,
            "R1": self.R1,
            "M1": self.M1,
            "M2": self.M2,
            "final_score": self.final_score,
            "grade": self.grade,
            "score_rows": _deep_copy(self.score_rows),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | LegacyCompatBlock) -> LegacyCompatBlock:
        if isinstance(data, cls):
            return data
        return cls(
            G1=data.get("G1"),
            G2=data.get("G2"),
            B1=data.get("B1"),
            L1=data.get("L1"),
            R1=data.get("R1"),
            M1=data.get("M1"),
            M2=data.get("M2"),
            final_score=data.get("final_score"),
            grade=data.get("grade"),
            score_rows=_deep_copy(data.get("score_rows", [])),
        )


@dataclass(slots=True)
class SkillPipelineStep:
    step: str
    role: str | None = None
    engine: str | None = None
    prompt_ref: str | None = None

    def to_dict(self) -> JsonDict:
        data: JsonDict = {"step": self.step}
        if self.role is not None:
            data["role"] = self.role
        if self.engine is not None:
            data["engine"] = self.engine
        if self.prompt_ref is not None:
            data["prompt_ref"] = self.prompt_ref
        return data

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | SkillPipelineStep) -> SkillPipelineStep:
        if isinstance(data, cls):
            return data
        return cls(
            step=str(data["step"]),
            role=data.get("role"),
            engine=data.get("engine"),
            prompt_ref=data.get("prompt_ref"),
        )


@dataclass(slots=True)
class SkillDefinition:
    meta: JsonDict
    pipeline: list[SkillPipelineStep]
    scoring: JsonDict = field(default_factory=dict)
    legacy_compat: JsonDict = field(default_factory=dict)

    def to_dict(self) -> JsonDict:
        return {
            "meta": _deep_copy(self.meta),
            "pipeline": [step.to_dict() for step in self.pipeline],
            "scoring": _deep_copy(self.scoring),
            "legacy_compat": _deep_copy(self.legacy_compat),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | SkillDefinition) -> SkillDefinition:
        if isinstance(data, cls):
            return data
        return cls(
            meta=_deep_copy(data.get("meta", {})),
            pipeline=[
                SkillPipelineStep.from_dict(step)
                for step in data.get("pipeline", [])
            ],
            scoring=_deep_copy(data.get("scoring", {})),
            legacy_compat=_deep_copy(data.get("legacy_compat", {})),
        )


@dataclass(slots=True)
class CanonicalResult:
    vid: str
    skill_id: str
    skill_version: str
    channel: str
    created_at: str
    steps: list[CanonicalStep]
    dimensions: dict[str, DimScore]
    total_score: float | None
    grade: str | None
    distill_markdown: str
    legacy_compat: LegacyCompatBlock
    schema_version: str = field(default="hermes.v1", init=False)

    def to_dict(self) -> JsonDict:
        return {
            "schema_version": self.schema_version,
            "vid": self.vid,
            "skill_id": self.skill_id,
            "skill_version": self.skill_version,
            "channel": self.channel,
            "created_at": self.created_at,
            "steps": [step.to_dict() for step in self.steps],
            "dimensions": {
                key: value.to_dict() for key, value in self.dimensions.items()
            },
            "total_score": self.total_score,
            "grade": self.grade,
            "distill_markdown": self.distill_markdown,
            "legacy_compat": self.legacy_compat.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | CanonicalResult) -> CanonicalResult:
        if isinstance(data, cls):
            return data
        result = cls(
            vid=str(data["vid"]),
            skill_id=str(data["skill_id"]),
            skill_version=str(data["skill_version"]),
            channel=str(data["channel"]),
            created_at=str(data["created_at"]),
            steps=[CanonicalStep.from_dict(step) for step in data.get("steps", [])],
            dimensions={
                key: DimScore.from_dict(value)
                for key, value in data.get("dimensions", {}).items()
            },
            total_score=data.get("total_score"),
            grade=data.get("grade"),
            distill_markdown=str(data.get("distill_markdown", "")),
            legacy_compat=LegacyCompatBlock.from_dict(data.get("legacy_compat", {})),
        )
        schema_version = data.get("schema_version", "hermes.v1")
        if schema_version != result.schema_version:
            raise ValueError(
                f"Unsupported Hermes schema version: {schema_version}"
            )
        return result
