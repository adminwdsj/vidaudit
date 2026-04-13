from __future__ import annotations

from pathlib import Path

from VidAudit.lib import pipeline_guard


def test_load_source_text_for_analysis_accepts_single_timestamp_line_for_short_transcript(
    tmp_path: Path,
    monkeypatch,
) -> None:
    vid = "demo-short"
    sub_path = tmp_path / f"{vid}.default-only.txt"
    sub_path.write_text("[00:00] I'm out.\n", encoding="utf-8")

    monkeypatch.setattr(pipeline_guard, "CACHE_DIR", tmp_path)

    text, resolved_path, src_kind = pipeline_guard.load_source_text_for_analysis(
        vid,
        require_timestamp=True,
        allow_legacy=False,
    )

    assert text == "[00:00] I'm out."
    assert resolved_path == sub_path
    assert src_kind == "default"
