from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from .contracts import SkillDefinition

ALLOWED_ROLES = {
    "translate",
    "scene_tag",
    "premise",
    "story",
    "data",
    "visual_pre",
    "diagnosis",
    "scoring",
    "distill",
    "audit",
    "highlight_cal",
    "cover",
    "engine",
}
FORBIDDEN_KEYS = {"model", "endpoint", "temperature"}
ALLOWED_ENGINE_TARGETS = {
    "lib.anchor_scores.compute_anchor_scores",
    "lib.heatmap.build_heatmap_summary",
}
DEFAULT_SKILLS_ROOT = Path(__file__).resolve().parent.parent / "skills"
_CACHE: dict[Path, dict[str, SkillDefinition]] = {}


@dataclass(frozen=True, slots=True)
class _RegistryPaths:
    root: Path

    def skill_dir(self, skill_id: str) -> Path:
        return self.root / skill_id

    def skill_file(self, skill_id: str) -> Path:
        return self.skill_dir(skill_id) / "skill.yaml"


def _normalize_channel(channel: str) -> str:
    return str(channel or "").strip().lower()


def _load_yaml(path: Path) -> dict[str, Any]:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ValueError(f"Skill YAML 解析失败: {path}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"Skill YAML 顶层必须是对象: {path}")
    return data


def _contains_forbidden_key(value: Any) -> str | None:
    if isinstance(value, dict):
        for key, child in value.items():
            if str(key) in FORBIDDEN_KEYS:
                return str(key)
            hit = _contains_forbidden_key(child)
            if hit is not None:
                return hit
    elif isinstance(value, list):
        for item in value:
            hit = _contains_forbidden_key(item)
            if hit is not None:
                return hit
    return None


def _validate_meta(raw: dict[str, Any], path: Path) -> dict[str, Any]:
    meta = raw.get("meta")
    if not isinstance(meta, dict):
        raise ValueError(f"skill.meta 缺失或格式错误: {path}")
    if not str(meta.get("id") or "").strip():
        raise ValueError(f"skill.meta.id 缺失: {path}")
    if not str(meta.get("version") or "").strip():
        raise ValueError(f"skill.meta.version 缺失: {path}")
    return meta


def _validate_pipeline(raw: dict[str, Any], skill_dir: Path, path: Path) -> list[dict[str, Any]]:
    pipeline = raw.get("pipeline")
    if not isinstance(pipeline, list) or not pipeline:
        raise ValueError(f"skill.pipeline 缺失或为空: {path}")

    validated: list[dict[str, Any]] = []
    for idx, step in enumerate(pipeline):
        if not isinstance(step, dict):
            raise ValueError(f"pipeline[{idx}] 必须是对象: {path}")
        step_name = str(step.get("step") or "").strip()
        if not step_name:
            raise ValueError(f"pipeline[{idx}].step 缺失: {path}")
        role = str(step.get("role") or "").strip()
        if not role:
            raise ValueError(f"pipeline[{idx}].role 缺失: {path}")
        if role not in ALLOWED_ROLES:
            raise ValueError(f"非法 role: {role}")

        engine = step.get("engine")
        if role == "engine":
            engine_target = str(engine or "").strip()
            if not engine_target:
                raise ValueError(f"engine step 缺少 engine: {path}#{step_name}")
            if engine_target not in ALLOWED_ENGINE_TARGETS:
                raise ValueError(f"非法 engine 目标: {engine_target}")
        elif engine is not None:
            raise ValueError(f"非 engine step 不允许声明 engine: {path}#{step_name}")

        prompt_ref = step.get("prompt_ref")
        if prompt_ref is not None:
            prompt_path = skill_dir / str(prompt_ref)
            if not prompt_path.exists():
                raise ValueError(f"prompt_ref 指向的文件不存在: {prompt_ref}")

        validated.append(dict(step))
    return validated


def _validate_skill(raw: dict[str, Any], skill_dir: Path, path: Path) -> SkillDefinition:
    forbidden = _contains_forbidden_key(raw)
    if forbidden is not None:
        raise ValueError(f"skill.yaml 禁止出现字段: {forbidden}")

    meta = _validate_meta(raw, path)
    pipeline = _validate_pipeline(raw, skill_dir, path)
    return SkillDefinition.from_dict(
        {
            "meta": meta,
            "pipeline": pipeline,
            "scoring": raw.get("scoring", {}),
            "legacy_compat": raw.get("legacy_compat", {}),
        }
    )


def _build_registry(skills_root: Path) -> dict[str, SkillDefinition]:
    registry_paths = _RegistryPaths(root=skills_root)
    skills: dict[str, SkillDefinition] = {}
    if not skills_root.exists():
        return skills

    for skill_file in sorted(skills_root.glob("*/skill.yaml")):
        raw = _load_yaml(skill_file)
        skill = _validate_skill(raw, skill_file.parent, skill_file)
        skill_id = str(skill.meta["id"])
        expected_path = registry_paths.skill_file(skill_id)
        if skill_file != expected_path:
            raise ValueError(
                f"skill.meta.id 与目录名不一致: {skill_file.parent.name} != {skill_id}"
            )
        skills[skill_id] = skill
    return skills


def _get_registry(skills_root: Path) -> dict[str, SkillDefinition]:
    resolved = skills_root.resolve()
    cached = _CACHE.get(resolved)
    if cached is None:
        cached = _build_registry(resolved)
        _CACHE[resolved] = cached
    return cached


def load_skill(skill_id: str, *, skills_root: Path | None = None) -> SkillDefinition:
    root = skills_root or DEFAULT_SKILLS_ROOT
    skill = _get_registry(root).get(str(skill_id))
    if skill is None:
        raise ValueError(f"未找到 skill: {skill_id}")
    return SkillDefinition.from_dict(skill.to_dict())


def find_skill_for_channel(channel: str, *, skills_root: Path | None = None) -> SkillDefinition | None:
    normalized = _normalize_channel(channel)
    if not normalized:
        return None
    root = skills_root or DEFAULT_SKILLS_ROOT
    for skill in _get_registry(root).values():
        channel_match = skill.meta.get("channel_match", {})
        channels = channel_match.get("channels", []) if isinstance(channel_match, dict) else []
        normalized_channels = {_normalize_channel(item) for item in channels}
        if normalized in normalized_channels:
            return SkillDefinition.from_dict(skill.to_dict())
    return None
