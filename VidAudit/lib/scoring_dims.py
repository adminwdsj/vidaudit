#!/usr/bin/env python3
"""评分维度统一注册表。

所有维度名、中文 label、别名映射在此唯一定义。
其他模块一律 import，不再各自硬编码。
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ScoringDim:
    key: str
    label: str
    aliases: tuple[str, ...]


DIMS: tuple[ScoringDim, ...] = (
    ScoringDim("G1", "前奏吸附力(G1)", ("前奏吸附力", "吸附力", "G1", "开头钩子", "钩子")),
    ScoringDim("G2", "认知门槛(G2)",   ("认知门槛", "G2", "秒懂")),
    ScoringDim("B1", "内容回报力(B1)", ("内容回报力", "B1", "回报力", "回报密度")),
    ScoringDim("L1", "台词引导力(L1)", ("台词引导力", "L1", "台词推进", "对白推进", "对白引导", "台词带动", "台词领路")),
    ScoringDim("R1", "节奏控制力(R1)", ("节奏控制力", "R1", "节奏")),
    ScoringDim("M1", "沉浸拉力(M1)",   ("沉浸拉力", "M1", "沉浸")),
    ScoringDim("M2", "社交弹药(M2)",   ("社交弹药", "M2", "弹药", "社交")),
)

DIM_KEYS: tuple[str, ...] = tuple(d.key for d in DIMS)

ANCHOR_DIMS: tuple[ScoringDim, ...] = tuple(d for d in DIMS if d.key in ("G1", "B1", "R1"))

_LOOKUP: dict[str, str] = {}
for _d in DIMS:
    _LOOKUP[_d.key.upper()] = _d.key
    for _alias in _d.aliases:
        _LOOKUP[_alias] = _d.key


def hook_window_sec(duration: float) -> int:
    """根据视频时长返回钩子窗口秒数。"""
    if duration < 300:
        return 15
    elif duration <= 900:
        return 30
    return 45


def match_dim(text: str) -> str | None:
    """模糊匹配维度名：先找括号里的 key，再查别名表。"""
    import re
    normalized = str(text or "").strip()
    marker = re.search(r'\((G[12]|B1|L1|R1|M[12])\)', normalized, re.I)
    if marker:
        return marker.group(1).upper()
    for alias, key in _LOOKUP.items():
        if alias in normalized:
            return key
    return None
