"""_extract_predictions 解析测试。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline import _extract_predictions


SAMPLE_TEXT = """
**6）对赌预测（必做）**

| 预测项 | 你的预测 |
|--------|---------|
| 频道表现排名 | Top 30% |
| 完播表现 | 25-40% |
| 重播概率 | 2-5% |

- 如果这个视频最后表现落到 Bottom 30%，最可能的原因：前提点击强，但中段兑现不稳
"""


def test_basic_parse():
    r = _extract_predictions(SAMPLE_TEXT)
    assert r["channel_rank"] == "Top 30%"
    assert r["completion"] == "25-40%"
    assert r["replay"] == "2-5%"
    assert "中段兑现不稳" in r["bottom_reason"]


def test_empty_text():
    r = _extract_predictions("")
    assert r == {}


def test_partial_table():
    text = "| 频道表现排名 | Top 10% |\n| 完播表现 | >40% |"
    r = _extract_predictions(text)
    assert r.get("channel_rank") == "Top 10%"
    assert r.get("completion") == ">40%"
    assert r.get("replay") is None


REAL_SAMPLE = """
| 预测项 | 你的预测 |
|--------|---------|
| 频道表现排名 | Top 10% |
| 完播表现 | 15-25% |
| 重播概率 | 2-5% |

- 如果这个视频最后表现落到 Bottom 30%，最可能的原因是什么？学"疯子自爆"的神反转和 Boss 军团奇观；戒中段冗长施工注水。
"""


def test_real_output_parse():
    r = _extract_predictions(REAL_SAMPLE)
    assert r["channel_rank"] == "Top 10%"
    assert r["completion"] == "15-25%"
    assert r["replay"] == "2-5%"
    assert len(r.get("bottom_reason", "")) > 5


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"  PASS: {name}")
    print("All tests passed.")
