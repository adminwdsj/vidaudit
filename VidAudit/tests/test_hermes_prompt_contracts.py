from __future__ import annotations

from VidAudit.hermes import step_executor


def test_build_user_prompt_matches_legacy_diagnosis_contract() -> None:
    context = {
        "vid": "demo_vid",
        "meta": {"duration": 842, "title": "Long clip", "view_count": 399900},
        "story_out": "故事分析",
        "data_out": "数据分析",
        "cover_out": "封面分析",
        "premise_out": "前提结论",
        "visual_pre": "画面前检",
    }

    expected = step_executor._build_diagnosis_user_msg(
        "demo_vid",
        context["meta"],
        "故事分析",
        "数据分析",
        "封面分析",
        premise_out="前提结论",
        visual_pre="画面前检",
    )

    assert step_executor._build_user_prompt("diagnosis", context) == expected


def test_build_user_prompt_matches_legacy_scoring_contract() -> None:
    context = {
        "vid": "demo_vid",
        "meta": {"duration": 842, "title": "Long clip", "view_count": 399900},
        "story_out": "故事分析",
        "data_out": "数据分析",
        "cover_out": "封面分析",
        "anchors": {"G1": {"anchor": 7.0}, "confidence": 0.85, "mode": "video"},
        "diagnosis_out": "诊断结论",
        "premise_out": "前提结论",
        "visual_pre": "画面前检",
    }

    expected = step_executor._build_scoring_user_msg(
        "demo_vid",
        context["meta"],
        "故事分析",
        "数据分析",
        "封面分析",
        context["anchors"],
        "诊断结论",
        premise_out="前提结论",
        visual_pre="画面前检",
    )

    assert step_executor._build_user_prompt("scoring", context) == expected
