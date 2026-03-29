"""固定分类体系 V1 测试。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lib.content_taxonomy import classify_content


def test_text_source_falls_back_to_pending_review() -> None:
    result = classify_content(
        title="release-check-text-v10",
        title_zh="release-check-text-v10",
        channel="文本输入",
        content_kind="text",
        source_type="paste",
    )
    assert result.content_category == "uncategorized"
    assert result.content_subcategory == "pending_review"
    assert result.target_age_band == "unknown"
    assert result.classification_source == "unknown"



def test_ai_software_title_uses_fixed_taxonomy() -> None:
    result = classify_content(
        title="ChatGPT Prompt Guide for Cursor",
        title_zh="",
        channel="",
        content_kind="video",
        source_type="",
    )
    assert result.content_category == "education"
    assert result.content_subcategory == "ai_software"
    assert result.target_age_band == "14+"
    assert result.classification_source == "rule"



def test_kids_song_title_maps_to_kids_bucket() -> None:
    result = classify_content(
        title="Cocomelon Nursery Rhymes Compilation",
        title_zh="",
        channel="",
        content_kind="video",
        source_type="",
    )
    assert result.content_category == "kids"
    assert result.content_subcategory == "songs_animation"
    assert result.target_age_band == "3-6"
    assert result.classification_source == "rule"



def test_channel_rule_handles_generic_titles() -> None:
    result = classify_content(
        title="Episode 12",
        title_zh="",
        channel="MrBeast Gaming",
        content_kind="video",
        source_type="",
    )
    assert result.content_category == "games"
    assert result.content_subcategory == "general_gaming"
    assert result.target_age_band == "10-14"
    assert result.classification_source == "rule"
