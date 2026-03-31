"""regrade_existing_reports 脚本单测。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.regrade_existing_reports import ARCHIVE_REPORT_DIR, PUBLIC_REPORT_DIR, _effective_grade, get_report_dirs


def test_effective_grade_applies_gate_cap():
    scores = {"G1": 4, "G2": 8, "d2": 4, "d3": 8}
    assert _effective_grade(8.6, scores) == "A"


def test_effective_grade_without_gate_cap_uses_thresholds():
    scores = {"G1": 7, "G2": 8, "d2": 7, "d3": 8}
    assert _effective_grade(6.6, scores) == "B"


def test_get_report_dirs_defaults_to_public_only():
    assert get_report_dirs() == [PUBLIC_REPORT_DIR]


def test_get_report_dirs_include_archive_when_enabled():
    assert get_report_dirs(include_archive=True) == [PUBLIC_REPORT_DIR, ARCHIVE_REPORT_DIR]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"  PASS: {name}")
    print("All tests passed.")
