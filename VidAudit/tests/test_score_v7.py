"""compute_score_v7 单测：覆盖策略文档 8.2 节全部场景。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lib.score_grading import compute_score_v7


def test_high_all_around():
    r = compute_score_v7({"B1": 8, "L1": 8, "R1": 8, "M1": 7, "M2": 7, "G1": 7, "G2": 8})
    assert r["grade_v7"] == "S"
    assert 8.5 <= r["final_score_v7"] <= 9.5


def test_high_base_low_burst():
    r = compute_score_v7({"B1": 7, "L1": 7, "R1": 8, "M1": 4, "M2": 4, "G1": 7, "G2": 8})
    assert r["grade_v7"] == "A"
    assert r["v7_burst"] == 0.0


def test_low_dialogue_guidance_pulls_score_down():
    high_l1 = compute_score_v7({"B1": 8, "L1": 8, "R1": 8, "M1": 7, "M2": 7, "G1": 7, "G2": 8})
    low_l1 = compute_score_v7({"B1": 8, "L1": 4, "R1": 8, "M1": 7, "M2": 7, "G1": 7, "G2": 8})
    assert low_l1["final_score_v7"] < high_l1["final_score_v7"]


def test_bad_rhythm_penalty():
    r = compute_score_v7({"B1": 6, "L1": 6, "R1": 3, "M1": 7, "M2": 5, "G1": 7, "G2": 8})
    assert r["v7_rhythm_adj"] < 0
    assert r["final_score_v7"] < 6.0


def test_high_base_no_burst_stays_high():
    r = compute_score_v7({"B1": 8, "L1": 8, "R1": 5, "M1": 3, "M2": 3, "G1": 7, "G2": 8})
    assert r["final_score_v7"] == 8.0
    assert r["grade_v7"] == "S"


def test_low_base_high_burst_capped():
    r = compute_score_v7({"B1": 5, "L1": 5, "R1": 9, "M1": 9, "M2": 9, "G1": 7, "G2": 8})
    assert r["final_score_v7"] < 7.5
    assert r["grade_v7"] == "A"


def test_gate_below_5_smooth_ceiling():
    r = compute_score_v7({"B1": 8, "L1": 8, "R1": 8, "M1": 7, "M2": 7, "G1": 4, "G2": 8})
    assert r["v7_ceiling"] < 10.0
    assert r["v7_ceiling"] > 4.5
    assert r["final_score_v7"] <= r["v7_ceiling"]


def test_gate_below_3_hard_cap():
    r = compute_score_v7({"B1": 8, "L1": 8, "R1": 8, "M1": 7, "M2": 7, "G1": 2, "G2": 8})
    assert r["v7_ceiling"] == 4.5
    assert r["final_score_v7"] <= 4.5
    assert r["grade_v7"] == "B"


def test_gate_above_5_no_limit():
    r = compute_score_v7({"B1": 8, "L1": 8, "R1": 8, "M1": 7, "M2": 7, "G1": 6, "G2": 7})
    assert r["v7_ceiling"] == 10.0


def test_missing_dimensions_returns_none():
    r = compute_score_v7({"B1": 8, "R1": 8})
    assert r["final_score_v7"] is None
    assert r["grade_v7"] == ""


def test_missing_l1_returns_none():
    r = compute_score_v7({"B1": 8, "R1": 8, "M1": 7, "M2": 7, "G1": 7, "G2": 8})
    assert r["final_score_v7"] is None
    assert r["grade_v7"] == ""


def test_burst_upper_limit():
    r = compute_score_v7({"B1": 5, "L1": 5, "R1": 5, "M1": 10, "M2": 10, "G1": 8, "G2": 8})
    assert r["v7_burst"] == 1.5


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"  PASS: {name}")
    print("All tests passed.")
