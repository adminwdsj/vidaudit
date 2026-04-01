"""compute_score_v7 单测：覆盖乘法版 V7 评分与门槛 ceiling 规则。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lib.score_grading import compute_score_v7


def test_high_all_around_uses_multiplicative_formula():
    r = compute_score_v7({"B1": 8, "L1": 8, "R1": 8, "M1": 7, "M2": 7, "G1": 7, "G2": 8})
    assert r["base"] == 8.0
    assert r["rhythm"] == 1.02
    assert r["burst"] == 1.1
    assert r["final_score"] == 8.98
    assert r["grade"] == "S"


def test_low_dialogue_guidance_pulls_down_base_score():
    high_l1 = compute_score_v7({"B1": 8, "L1": 8, "R1": 8, "M1": 7, "M2": 7, "G1": 7, "G2": 8})
    low_l1 = compute_score_v7({"B1": 8, "L1": 4, "R1": 8, "M1": 7, "M2": 7, "G1": 7, "G2": 8})
    assert low_l1["base"] == 6.4
    assert low_l1["final_score"] < high_l1["final_score"]


def test_low_burst_does_not_add_extra_multiplier():
    r = compute_score_v7({"B1": 7, "L1": 7, "R1": 8, "M1": 4, "M2": 4, "G1": 7, "G2": 8})
    assert r["burst"] == 1.0
    assert r["final_score"] == 7.14
    assert r["grade"] == "B"


def test_bad_rhythm_reduces_score_via_factor():
    r = compute_score_v7({"B1": 6, "L1": 6, "R1": 3, "M1": 7, "M2": 5, "G1": 7, "G2": 8})
    assert r["rhythm"] == 0.895
    assert r["final_score"] == 5.64
    assert r["grade"] == "B"


def test_high_base_no_burst_stays_below_a_threshold():
    r = compute_score_v7({"B1": 8, "L1": 8, "R1": 5, "M1": 3, "M2": 3, "G1": 7, "G2": 8})
    assert r["final_score"] == 7.56
    assert r["grade"] == "A"


def test_low_base_high_burst_can_reach_but_not_a():
    r = compute_score_v7({"B1": 5, "L1": 5, "R1": 9, "M1": 9, "M2": 9, "G1": 7, "G2": 8})
    assert r["base"] == 5.0
    assert r["rhythm"] == 1.045
    assert r["burst"] == 1.2
    assert r["final_score"] == 6.27
    assert r["grade"] == "B"


def test_gate_below_5_caps_at_a_threshold():
    r = compute_score_v7({"B1": 8, "L1": 8, "R1": 8, "M1": 7, "M2": 7, "G1": 4, "G2": 8})
    assert r["ceiling"] == 7.2
    assert r["final_score"] == 7.2
    assert r["grade"] == "A"


def test_gate_below_3_caps_at_b_threshold():
    r = compute_score_v7({"B1": 8, "L1": 8, "R1": 8, "M1": 7, "M2": 7, "G1": 2, "G2": 8})
    assert r["ceiling"] == 5.5
    assert r["final_score"] == 5.5
    assert r["grade"] == "B"


def test_gate_above_5_has_no_limit():
    r = compute_score_v7({"B1": 8, "L1": 8, "R1": 8, "M1": 7, "M2": 7, "G1": 6, "G2": 7})
    assert r["ceiling"] == 10.0


def test_missing_dimensions_returns_none():
    r = compute_score_v7({"B1": 8, "R1": 8})
    assert r["final_score"] is None
    assert r["grade"] == ""


def test_missing_l1_returns_none():
    r = compute_score_v7({"B1": 8, "R1": 8, "M1": 7, "M2": 7, "G1": 7, "G2": 8})
    assert r["final_score"] is None
    assert r["grade"] == ""


def test_burst_multiplier_upper_limit():
    r = compute_score_v7({"B1": 5, "L1": 5, "R1": 5, "M1": 10, "M2": 10, "G1": 8, "G2": 8})
    assert r["burst"] == 1.25


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"  PASS: {name}")
    print("All tests passed.")
