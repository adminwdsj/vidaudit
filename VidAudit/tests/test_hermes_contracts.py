from __future__ import annotations

from VidAudit.hermes.contracts import (
    CanonicalResult,
    CanonicalStep,
    DimScore,
    LegacyCompatBlock,
    SkillDefinition,
    SkillPipelineStep,
)


def test_canonical_result_round_trip_preserves_nested_contracts() -> None:
    result = CanonicalResult(
        vid="demo_vid",
        skill_id="maizen",
        skill_version="0.1.0",
        channel="maizen",
        created_at="2026-04-11T10:00:00Z",
        steps=[
            CanonicalStep(
                key="scoring",
                role="scoring",
                status="ok",
                model_used="MiMo-V2-Omni",
                duration_ms=1234,
                output={"scores": {"G1": 4.5, "G2": 4.0}},
                raw_text="raw scoring output",
                error=None,
            )
        ],
        dimensions={
            "G1": DimScore(score=4.5, evidence="前 30 秒钩子清楚", comment="开场抓人"),
            "G2": DimScore(score=4.0, evidence="目标受众明确", comment="节奏稍慢"),
        },
        total_score=82.6,
        grade="A",
        distill_markdown="## 主编顾问\n- 保持兄弟互动节奏",
        legacy_compat=LegacyCompatBlock(
            G1=4.5,
            G2=4.0,
            B1=4.2,
            L1=4.3,
            R1=4.1,
            M1=4.4,
            M2=4.0,
            final_score=82.6,
            grade="A",
            score_rows=[
                {
                    "dim": "G1",
                    "score": 4.5,
                    "evidence": "前 30 秒钩子清楚",
                    "comment": "开场抓人",
                }
            ],
        ),
    )

    rebuilt = CanonicalResult.from_dict(result.to_dict())

    assert rebuilt == result
    assert rebuilt.schema_version == "hermes.v1"


def test_skill_definition_round_trip_preserves_pipeline_steps() -> None:
    skill = SkillDefinition(
        meta={
            "id": "maizen",
            "version": "0.1.0",
            "channel_match": {"channels": ["maizen"]},
            "description": "Maizen pilot skill",
            "status": "draft",
        },
        pipeline=[
            SkillPipelineStep(step="translate", role="translate"),
            SkillPipelineStep(
                step="heatmap_anchor",
                role=None,
                engine="lib.anchor_scores.compute_anchor_scores",
            ),
            SkillPipelineStep(
                step="diagnosis",
                role="diagnosis",
                prompt_ref="prompts/diagnosis.md",
            ),
        ],
        scoring={
            "dimensions": ["G1", "G2", "B1", "L1", "R1", "M1", "M2"],
            "owner": "backend",
            "formula": "score_v7",
        },
        legacy_compat={
            "enabled": True,
            "report_md_template": "default_v7",
        },
    )

    rebuilt = SkillDefinition.from_dict(skill.to_dict())

    assert rebuilt == skill


def test_legacy_compat_block_accepts_all_none_dimension_scores() -> None:
    block = LegacyCompatBlock(
        G1=None,
        G2=None,
        B1=None,
        L1=None,
        R1=None,
        M1=None,
        M2=None,
        final_score=None,
        grade=None,
        score_rows=[],
    )

    rebuilt = LegacyCompatBlock.from_dict(block.to_dict())

    assert rebuilt == block
    assert rebuilt.score_rows == []
