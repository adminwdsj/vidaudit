from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_text_scoring_does_not_keep_fixed_min_result_len():
    source = (ROOT / "pipeline.py").read_text(encoding="utf-8")
    assert 'scoring_min_result_len = 0 if is_text_vid else 1500' in source
    assert 'min_result_len=scoring_min_result_len' in source
