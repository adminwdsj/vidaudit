"""知识包加载器——负责读取 skill 配置文件并处理继承合并。

知识包像家族树：孩子没定义的属性用父级的，自己定义了的覆盖父级。
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

SKILLS_DIR = Path(__file__).resolve().parent.parent / "skills"

_cache: dict[str, dict] = {}


def _find_skill_file(skill_id: str) -> Path | None:
    """根据 skill_id 找到对应的配置文件。

    skill_id 格式举例: "minecraft.解说.maizen" → skills/minecraft/解说/maizen/skill.json
    特殊: "_base" → skills/_base/skill.json
    """
    if skill_id == "_base":
        return SKILLS_DIR / "_base" / "skill.json"

    parts = skill_id.split(".")
    path = SKILLS_DIR
    for part in parts:
        path = path / part
    skill_file = path / "skill.json"
    if skill_file.exists():
        return skill_file
    return None


def _deep_merge(parent: dict, child: dict) -> dict:
    """深度合并两个字典。

    规则：
    - 子级有的字段覆盖父级
    - dimensions 整体替换（不做合并，避免混乱）
    - profile.signature_traits 做追加合并
    """
    result = copy.deepcopy(parent)

    for key, value in child.items():
        if key == "dimensions":
            result[key] = copy.deepcopy(value)
        elif key == "profile" and isinstance(value, dict) and isinstance(result.get(key), dict):
            for pk, pv in value.items():
                if pk == "signature_traits" and isinstance(pv, list) and isinstance(result[key].get(pk), list):
                    seen = set(result[key][pk])
                    result[key][pk] = result[key][pk] + [t for t in pv if t not in seen]
                else:
                    result[key][pk] = copy.deepcopy(pv)
        elif isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)

    return result


def load_skill(skill_id: str) -> dict:
    """加载指定知识包，自动处理继承链。

    比如加载 "minecraft.解说.maizen" 会自动合并：
    _base → minecraft._base → minecraft.解说._base → minecraft.解说.maizen
    """
    if skill_id in _cache:
        return _cache[skill_id]

    skill_file = _find_skill_file(skill_id)
    if skill_file is None:
        raise FileNotFoundError(f"找不到知识包: {skill_id}")

    skill_data = json.loads(skill_file.read_text("utf-8"))

    # 处理继承
    parent_id = skill_data.get("meta", {}).get("inherits", "")
    if parent_id:
        parent = load_skill(parent_id)
        merged = _deep_merge(parent, skill_data)
    else:
        merged = skill_data

    _cache[skill_id] = merged
    return merged


def list_skills() -> list[dict]:
    """列出所有可用的知识包。"""
    skills = []

    for skill_file in SKILLS_DIR.rglob("skill.json"):
        try:
            data = json.loads(skill_file.read_text("utf-8"))
            meta = data.get("meta", {})
            skills.append({
                "id": meta.get("id", skill_file.parent.name),
                "name": meta.get("name", ""),
                "status": meta.get("status", "draft"),
                "inherits": meta.get("inherits", ""),
                "path": str(skill_file),
            })
        except (json.JSONDecodeError, OSError):
            continue

    return skills


def clear_cache():
    """ 清空缓存，用于知识包更新后重新加载。"""
    _cache.clear()
