"""固定分类体系 V1：为 manifest 生成稳定分类字段。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

CONTENT_TAXONOMY_V1 = {
    "games": ("minecraft", "roblox", "general_gaming"),
    "kids": ("toys", "songs_animation", "family_roleplay"),
    "story": ("roleplay_story", "narrative_story"),
    "challenge": ("building_challenge", "survival_challenge", "variety_challenge"),
    "education": ("science_history", "language_learning", "business_analysis", "ai_software"),
    "entertainment": ("comedy_vlog", "reaction_commentary", "lifestyle_fun"),
    "performance": ("music_dance", "stage_show"),
    "uncategorized": ("pending_review",),
}

TARGET_AGE_BANDS = ("3-6", "6-10", "10-14", "14+", "unknown")
CLASSIFICATION_SOURCES = (
    "rule",
    "manual",
    "unknown",
)


@dataclass(frozen=True)
class TaxonomyResult:
    content_category: str
    content_subcategory: str
    target_age_band: str
    classification_source: str

    def to_dict(self) -> dict[str, str]:
        return {
            "content_category": self.content_category,
            "content_subcategory": self.content_subcategory,
            "target_age_band": self.target_age_band,
            "classification_source": self.classification_source,
        }


@dataclass(frozen=True)
class TaxonomyRule:
    content_category: str
    content_subcategory: str
    target_age_band: str
    keywords: tuple[str, ...]

    def match(self, text: str, source: str) -> TaxonomyResult | None:
        if not text:
            return None
        if any(keyword in text for keyword in self.keywords):
            return TaxonomyResult(
                content_category=self.content_category,
                content_subcategory=self.content_subcategory,
                target_age_band=self.target_age_band,
                classification_source=source,
            )
        return None


TITLE_RULES = (
    TaxonomyRule("games", "minecraft", "6-10", ("minecraft", "我的世界", "maizen", "aphmau", "beckbro")),
    TaxonomyRule("games", "roblox", "6-10", ("roblox", "罗布乐思", "blox fruits")),
    TaxonomyRule("kids", "toys", "3-6", ("toy", "toys", "玩具", "surprise", "unboxing toy")),
    TaxonomyRule("kids", "songs_animation", "3-6", ("nursery rhyme", "nursery rhymes", "baby shark", "cocomelon", "pinkfong", "儿歌", "童谣", "卡通", "动画")),
    TaxonomyRule("story", "roleplay_story", "6-10", ("pretend", "roleplay", "role play", "剧情", "校园", "family story", "公主")),
    TaxonomyRule("challenge", "building_challenge", "10-14", ("build challenge", "building challenge", "建造挑战")),
    TaxonomyRule("challenge", "survival_challenge", "10-14", ("24 hours", "24 hour", "100 days", "survival", "hide and seek", "last to", "boss", "battle", "army")),
    TaxonomyRule("challenge", "variety_challenge", "10-14", ("challenge", "extreme", "对决", "挑战")),
    TaxonomyRule("education", "science_history", "10-14", ("science", "科普", "历史", "history", "explained", "explain")),
    TaxonomyRule("education", "language_learning", "10-14", ("learn english", "english lesson", "english grammar", "英语", "托福", "雅思")),
    TaxonomyRule("education", "business_analysis", "14+", ("case study", "business strategy", "marketing", "growth", "startup", "saas", "商业", "案例", "复盘", "运营")),
    TaxonomyRule("education", "ai_software", "14+", ("chatgpt", "openai", "cursor", "claude", "prompt", "ai agent", "python", "javascript", "react", "svelte", "编程", "代码", "开发")),
    TaxonomyRule("entertainment", "reaction_commentary", "10-14", ("reaction", "reacts to", "吐槽")),
    TaxonomyRule("entertainment", "comedy_vlog", "10-14", ("funny", "prank", "搞笑", "vlog", "日常")),
    TaxonomyRule("entertainment", "lifestyle_fun", "10-14", ("routine", "travel", "旅行", "探店")),
    TaxonomyRule("performance", "music_dance", "10-14", ("music", "dance", "song", "舞蹈", "演唱", "performance")),
    TaxonomyRule("challenge", "building_challenge", "10-14", ("$", " vs ")),
)

CHANNEL_RULES = (
    TaxonomyRule("games", "general_gaming", "10-14", ("mrbeast gaming", "beckbro", "gamingwithkev", "prestonplayz", "dan tdm", "aphmau", "ssundee", "gaming")),
    TaxonomyRule("kids", "songs_animation", "3-6", ("cocomelon", "pinkfong", "super simple songs", "宝宝巴士")),
    TaxonomyRule("kids", "family_roleplay", "6-10", ("vlad and niki", "diana and roma", "kids channel")),
    TaxonomyRule("education", "language_learning", "10-14", ("bbc learning english", "english with lucy")),
    TaxonomyRule("education", "science_history", "10-14", ("veritasium", "khan academy", "ted-ed", "crash course")),
    TaxonomyRule("education", "business_analysis", "14+", ("hubspot", "y combinator", "starter story")),
    TaxonomyRule("education", "ai_software", "14+", ("openai", "anthropic", "cursor")),
    TaxonomyRule("challenge", "variety_challenge", "10-14", ("mrbeast", "sidemen", "airrack", "dude perfect")),
    TaxonomyRule("performance", "stage_show", "10-14", ("the voice", "idol", "音乐现场")),
)

SOURCE_TYPE_PENDING_REVIEW = {"paste", "upload", "file", "document", "doc"}
TEXT_CONTENT_KINDS = {"text"}
UNKNOWN_RESULT = TaxonomyResult(
    content_category="uncategorized",
    content_subcategory="pending_review",
    target_age_band="unknown",
    classification_source="unknown",
)


def _normalize_text(value: object) -> str:
    return " ".join(str(value or "").strip().lower().split())


def _match_rules(text: str, rules: tuple[TaxonomyRule, ...], source: str) -> TaxonomyResult | None:
    normalized = _normalize_text(text)
    for rule in rules:
        matched = rule.match(normalized, source)
        if matched is not None:
            return matched
    return None


def classify_content(*, title: str = "", title_zh: str = "", channel: str = "", content_kind: str = "", source_type: str = "") -> TaxonomyResult:
    title_match = _match_rules(title, TITLE_RULES, "rule")
    if title_match is not None:
        return title_match

    title_zh_match = _match_rules(title_zh, TITLE_RULES, "rule")
    if title_zh_match is not None:
        return title_zh_match

    channel_match = _match_rules(channel, CHANNEL_RULES, "rule")
    if channel_match is not None:
        return channel_match

    normalized_source_type = _normalize_text(source_type)
    normalized_content_kind = _normalize_text(content_kind)
    if normalized_source_type in SOURCE_TYPE_PENDING_REVIEW and normalized_content_kind in TEXT_CONTENT_KINDS:
        return TaxonomyResult(
            content_category="uncategorized",
            content_subcategory="pending_review",
            target_age_band="unknown",
            classification_source="unknown",
        )

    if normalized_content_kind in TEXT_CONTENT_KINDS:
        return TaxonomyResult(
            content_category="uncategorized",
            content_subcategory="pending_review",
            target_age_band="unknown",
            classification_source="unknown",
        )

    return UNKNOWN_RESULT


def classify_content_taxonomy(record: Mapping[str, object] | None) -> dict[str, str]:
    record = record or {}
    return classify_content(
        title=str(record.get("title") or ""),
        title_zh=str(record.get("title_zh") or ""),
        channel=str(record.get("channel") or ""),
        content_kind=str(record.get("content_kind") or ""),
        source_type=str(record.get("source_type") or ""),
    ).to_dict()


__all__ = [
    "CONTENT_TAXONOMY_V1",
    "TARGET_AGE_BANDS",
    "CLASSIFICATION_SOURCES",
    "TaxonomyResult",
    "classify_content",
    "classify_content_taxonomy",
]
