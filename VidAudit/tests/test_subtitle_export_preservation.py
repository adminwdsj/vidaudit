from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SUBTITLE_PANEL = ROOT / "audit-web-astro" / "src" / "islands" / "SubtitlePanel.svelte"


def test_subtitle_srt_export_does_not_auto_wrap_lines():
    source = SUBTITLE_PANEL.read_text(encoding="utf-8")

    assert "wrapSrtLine" not in source
    assert ".flatMap((line) => wrapSrtLine(line))" not in source
    assert ".split('\\n')" in source
    assert ".join('\\n')" in source
