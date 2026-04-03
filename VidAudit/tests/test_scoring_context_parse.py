"""评分阶段上下文解析测试。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lib.score_grading import compute_score_v7
from pipeline import _extract_scoring_v7_context


SAMPLE_TEXT = """
| 维度 | 角色 | 评分(1-10) | 锚点 | 关键依据（1句话） |
|------|------|-----------|------|-------------------|
| 前奏吸附力(G1) | 门槛 | 7.0 | 7.2 | 钩子交付及时 |
| 认知门槛(G2) | 门槛 | 8.0 | 7.8 | 人物关系清楚 |
| 内容回报力(B1) | 基础分 | 8.0 | 7.9 | 主要承诺基本兑现 |
| 台词引导力(L1) | 基础分 | 6.0 | 6.2 | 关键推进仍靠画面，台词带动不够稳定 |
| 节奏控制力(R1) | 调节 | 8.0 | 7.6 | 中段没有明显塌陷 |
| 沉浸拉力(M1) | 爆发 | 7.0 | 7.1 | 会想继续看 |
| 社交弹药(M2) | 爆发 | 7.0 | 6.9 | 有可复述桥段 |

基础分：7.20 × 节奏：1.020 × 爆发：1.100 = 最终分：8.08 → 评级：S → 门槛：无

| 预测项 | 你的预测 |
|--------|---------|
| 频道表现排名 | Top 30% |
| 完播表现 | 25-40% |
| 重播概率 | 2-5% |
"""


def test_extract_scoring_context_reads_l1_and_predictions():
    result = _extract_scoring_v7_context(SAMPLE_TEXT)
    expected = compute_score_v7(result["scores"])
    assert result["scores"]["L1"] == 6.0
    assert result["predictions"]["channel_rank"] == "Top 30%"
    assert result["weighted"] == result["final_score"]
    assert result["final_score"] == expected["final_score"]
    assert result["grade"] == expected["grade"]
    assert result["base_score"] == expected["base"]
    assert result["rhythm_adj"] == expected["rhythm_adj"]
    assert result["burst_bonus"] == expected["burst"]
    assert result["ceiling"] == expected["ceiling"]


def test_extract_scoring_context_ignores_legacy_formula_text():
    mismatched_formula = SAMPLE_TEXT.replace(
        "基础分：7.20 × 节奏：1.020 × 爆发：1.100 = 最终分：8.08 → 评级：S → 门槛：无",
        "基础分：9.99 × 节奏：9.999 × 爆发：9.999 = 最终分：9.99 → 评级：SSS → 门槛：无",
    )
    result = _extract_scoring_v7_context(mismatched_formula)
    expected = compute_score_v7(result["scores"])
    assert result["final_score"] == expected["final_score"]
    assert result["grade"] == expected["grade"]


def test_l1_changes_primary_score():
    strong_text = SAMPLE_TEXT.replace("| 台词引导力(L1) | 基础分 | 6.0 | 6.2 | 关键推进仍靠画面，台词带动不够稳定 |", "| 台词引导力(L1) | 基础分 | 8.0 | 8.2 | 台词持续承担推进与信息交付 |")
    weak = _extract_scoring_v7_context(SAMPLE_TEXT)
    strong = _extract_scoring_v7_context(strong_text)
    assert strong["final_score"] > weak["final_score"]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"  PASS: {name}")
    print("All tests passed.")
