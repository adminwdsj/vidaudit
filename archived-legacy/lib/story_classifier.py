"""
视频内容分型器（规则版）。
输入标题 + 频道 + 字幕前段 + 时长 → 输出类型 A/B/C/D + 置信度。
"""
from __future__ import annotations

import re
from dataclasses import dataclass

_KW_A_STRONG = [
    "manhunt", " vs ", "hunter", "survive", "escape", "obby", "security",
    "protect", "lava", "tsunami", "stair", "grab or pass", "battle",
    "challenge", "horror mod", "blood rain", "bunker", "infected",
    "parasite", "backrooms", "buried", "body", "sea eater", "mutant",
    "bloop", "footprint", "scary", "granny", "monster", "terrifying",
    "horrifying", "disturbing", "skin walker", "goatman", "boiled one",
    "scp", "forsaken", "missing people", "dark truth", "dark secrets",
    "scariest", "killer",
]
_KW_A_WEAK = [
    "defend", "attack", "raid", "war", "fight", "boss",
    "zombie", "creeper", "warden", "ender dragon",
]

_KW_B = [
    "mine 1", "mine one", "billion blocks", "million blocks",
    "travel 1", "open blocks", "civilization", "simulate",
    "100 days", "1000 days", "secret base",
    "can i make", "tested every", "from birth to death",
    "different ages", "legs grow", "became giant", "giant and broke",
    "turned into", "snapped", "squid game",
    "dirt to diamond", "upgrading house", "fish tank wins",
    "build it, i'll buy it", "built minecraft in real life",
    "city in real life", "plane crash", "moon wakes up",
]

_KW_C = [
    "brainrot", "knockout", "taxi driver", "human fall flat",
    "roblox game", "roblox enter", "shawarma", "roblox jump",
]

_KW_D_STRONG = [
    "adopted", "adopting", "family", "criminal", "police girl",
    "only texting", "opened his own", "secret room", "fears to find",
    "jj and mikey", "maizen", "dusty road", "build the ultimate house",
]
_KW_D_WEAK = [
    "jj ", "mikey", "story", "diana", "roma", "oliver",
]

_CHANNEL_D = [
    "maizen", "diana", "roma",
]

_EXCLUDE_TAGS = [
    "song", "nursery", "learn colors", "kids", "baby",
    "asmr", "food emoji", "grow a garden", "satisfying",
    "coloring", "finger family",
]


@dataclass
class ContentType:
    type_code: str          # A / B / C / D
    type_name: str
    confidence: str         # high / medium / low
    sub_tag: str = ""


def classify_video(
    title: str,
    channel: str = "",
    subs_preview: str = "",
    duration: float = 0,
) -> ContentType:
    t = (title or "").lower()
    ch = (channel or "").lower()

    for kw in _EXCLUDE_TAGS:
        if kw in t:
            return ContentType("X", "排除类型", "high", kw)

    score_a = sum(2 for kw in _KW_A_STRONG if kw in t) + sum(1 for kw in _KW_A_WEAK if kw in t)
    score_b = sum(2 for kw in _KW_B if kw in t)
    score_c = sum(2 for kw in _KW_C if kw in t)
    score_d = sum(2 for kw in _KW_D_STRONG if kw in t) + sum(1 for kw in _KW_D_WEAK if kw in t)

    for c in _CHANNEL_D:
        if c in ch:
            score_d += 3

    scores = {"A": score_a, "B": score_b, "C": score_c, "D": score_d}
    best = max(scores, key=scores.get)
    best_score = scores[best]

    if best_score == 0:
        return ContentType("A", "冲突对抗型", "low", "fallback")

    sorted_scores = sorted(scores.values(), reverse=True)
    gap = sorted_scores[0] - sorted_scores[1] if len(sorted_scores) > 1 else sorted_scores[0]

    if gap >= 3:
        conf = "high"
    elif gap >= 1:
        conf = "medium"
    else:
        conf = "low"

    names = {
        "A": "冲突对抗型",
        "B": "规则升级型",
        "C": "梗密度/玩法驱动型",
        "D": "叙事演绎型",
    }

    sub_tag = ""
    if best == "A":
        if any(kw in t for kw in ["horror", "terrifying", "horrifying", "disturbing", "scary", "scp", "backrooms", "skin walker", "goatman", "forsaken", "killer", "missing", "dark"]):
            sub_tag = "恐怖"
        elif any(kw in t for kw in ["escape", "obby"]):
            sub_tag = "闯关"
        else:
            sub_tag = "对抗"
    elif best == "B":
        if any(kw in t for kw in ["100 days", "1000 days", "plane crash"]):
            sub_tag = "生存实验"
        elif any(kw in t for kw in ["birth to death", "ages", "grow", "giant", "turned into", "snapped"]):
            sub_tag = "变身成长"
        else:
            sub_tag = "规则实验"
    elif best == "C":
        sub_tag = "梗挑战"
    elif best == "D":
        if any(c in ch for c in _CHANNEL_D):
            sub_tag = "伪实况"
        else:
            sub_tag = "角色剧情"

    return ContentType(best, names[best], conf, sub_tag)
