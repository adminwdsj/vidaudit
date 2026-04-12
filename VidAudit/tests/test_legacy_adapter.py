from __future__ import annotations

import pytest

from VidAudit.hermes.contracts import CanonicalResult, CanonicalStep, DimScore, LegacyCompatBlock
from VidAudit.hermes.legacy_adapter import canonical_to_report_md, canonical_to_report_summary


DIMENSION_LABELS = {
    "G1": "钩子",
    "G2": "秒懂",
    "B1": "内容回报",
    "L1": "台词引导",
    "R1": "节奏",
    "M1": "沉浸",
    "M2": "传播",
}

SUMMARY_REQUIRED_KEYS = {
    "report_schema_version",
    "vid",
    "generated_at",
    "score",
    "audience",
    "title_zh",
    "confidence",
    "improvement_count",
    "oneliner",
    "cover_grade",
    "cover_model",
    "audit_verdict",
    "pipeline_models",
    "pipeline_used_models",
    "scores",
    "weighted",
    "d2",
    "d3",
    "d6",
    "architecture",
    "total_sec",
    "content_kind",
    "task_kind",
    "visibility",
    "created_by",
    "submitted_at",
    "source_type",
    "text_length",
}


def _build_result(*, l1_score: float | None = 6.6) -> CanonicalResult:
    score_rows = [
        {"dim": key, "score": score, "evidence": f"{label}证据", "comment": f"{label}点评"}
        for key, label, score in [
            ("G1", "钩子", 7.2),
            ("G2", "秒懂", 7.0),
            ("B1", "内容回报", 6.8),
            ("L1", "台词引导", l1_score),
            ("R1", "节奏", 6.4),
            ("M1", "沉浸", 7.5),
            ("M2", "传播", 7.1),
        ]
    ]
    dimensions = {
        key: DimScore(
            score=row["score"],
            evidence=str(row["evidence"]),
            comment=str(row["comment"]),
        )
        for key, row in {item["dim"]: item for item in score_rows}.items()
    }
    steps = [
        CanonicalStep("translate", "translate", "ok", "translate-model", 1200, {"text": "字幕"}, "字幕", None),
        CanonicalStep("scene_tag", "scene_tag", "ok", "scene-model", 900, {"text": "场景"}, "场景", None),
        CanonicalStep("premise", "premise", "ok", "premise-model", 800, {"text": "前提"}, "前提", None),
        CanonicalStep("story", "story", "ok", "story-model", 850, {"text": "故事"}, "故事", None),
        CanonicalStep("data", "data", "ok", "data-model", 780, {"text": "数据"}, "数据", None),
        CanonicalStep("cover", "cover", "ok", "cover-model", 620, {"text": "封面分析\n\n**总评**：A级"}, "封面分析\n\n**总评**：A级", None),
        CanonicalStep("visual_pre", "visual_pre", "ok", "visual-model", 500, {"text": "视觉预检"}, "视觉预检", None),
        CanonicalStep("diagnosis", "diagnosis", "ok", "diagnosis-model", 1100, {"text": "诊断"}, "诊断", None),
        CanonicalStep(
            "scoring",
            "scoring",
            "ok",
            "scoring-model",
            1300,
            {
                "text": "评分正文",
                "scores": {
                    "G1": 7.2,
                    "G2": 7.0,
                    "B1": 6.8,
                    "L1": l1_score,
                    "R1": 6.4,
                    "M1": 7.5,
                    "M2": 7.1,
                },
            },
            "评分正文",
            None,
        ),
        CanonicalStep(
            "distill",
            "distill",
            "ok",
            "distill-model",
            1400,
            {"markdown": "## 问题诊断\n\n- 中段说明偏长。\n\n## 可复用的认知\n\n- 结尾反转有效。\n\n## 主编顾问\n\n建议把中段施工压短，把回报往前提。"},
            "## 问题诊断\n\n- 中段说明偏长。",
            None,
        ),
    ]
    return CanonicalResult(
        vid="demo_vid",
        skill_id="maizen",
        skill_version="0.1.0",
        channel="maizen",
        created_at="2026-04-12T03:30:00Z",
        steps=steps,
        dimensions=dimensions,
        total_score=6.97,
        grade="B+",
        distill_markdown="## 问题诊断\n\n- 中段说明偏长。\n\n## 可复用的认知\n\n- 结尾反转有效。\n\n## 主编顾问\n\n建议把中段施工压短，把回报往前提。",
        legacy_compat=LegacyCompatBlock(
            G1=7.2,
            G2=7.0,
            B1=6.8,
            L1=l1_score,
            R1=6.4,
            M1=7.5,
            M2=7.1,
            final_score=6.97,
            grade="B+",
            score_rows=score_rows,
        ),
    )


def test_canonical_to_report_summary_contains_frontend_required_fields(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "VidAudit.hermes.legacy_adapter.load_metadata",
        lambda vid: {
            "title": "Original title",
            "title_zh": "中文标题",
            "channel": "maizen",
            "duration": 1080,
            "view_count": 321000,
            "content_kind": "video",
            "task_kind": "business",
            "visibility": "default",
            "created_by": "agent",
            "submitted_at": "2026-04-12T03:00:00Z",
            "source_type": "youtube",
            "text_length": None,
        },
    )

    summary = canonical_to_report_summary(_build_result())

    assert SUMMARY_REQUIRED_KEYS.issubset(summary.keys())
    assert summary["report_schema_version"] == "1.0.0"
    assert summary["score"] == "B+"
    assert summary["title_zh"] == "中文标题"
    assert summary["cover_grade"] == "A"
    assert summary["cover_model"] == "cover-model"
    assert summary["weighted"] == 6.97
    assert summary["total_sec"] == pytest.approx(9.45)
    assert summary["pipeline_models"]["scoring"] == "scoring-model"
    assert summary["pipeline_used_models"]["distill"] == "distill-model"
    assert summary["scores"]["G1"] == 7.2
    assert summary["scores"]["final_score"] == 6.97
    assert summary["scores"]["grade"] == "B+"


def test_canonical_to_report_md_builds_overview_table_and_distill_sections(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "VidAudit.hermes.legacy_adapter.load_metadata",
        lambda vid: {"title_zh": "中文标题", "channel": "maizen", "duration": 1080, "view_count": 321000},
    )

    markdown = canonical_to_report_md(_build_result())

    assert "## 总评总览" in markdown
    assert "## 快速定位" in markdown
    assert "## 故事速览" in markdown
    assert "## 问题诊断" in markdown
    assert "## 可复用的认知" in markdown
    assert "<!--meta:" in markdown
    assert "<!--scores:" in markdown
    for key, label in DIMENSION_LABELS.items():
        assert f"| {label} |" in markdown
    assert "建议把中段施工压短，把回报往前提。" in markdown


def test_canonical_to_report_summary_keeps_missing_dimension_as_null(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "VidAudit.hermes.legacy_adapter.load_metadata",
        lambda vid: {"title_zh": "中文标题", "channel": "maizen", "duration": 1080, "view_count": 321000},
    )

    result = _build_result(l1_score=None)
    summary = canonical_to_report_summary(result)
    markdown = canonical_to_report_md(result)

    assert "L1" in summary["scores"]
    assert summary["scores"]["L1"] is None
    assert "| 台词引导 | — |" in markdown
