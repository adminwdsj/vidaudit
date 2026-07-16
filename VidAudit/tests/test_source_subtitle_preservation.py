from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def test_source_subtitle_path_prefers_english_default_over_stale_machine_en(monkeypatch, tmp_path):
    vid = "source_preserve"
    original = """[00:01] I need to get my stuff before we go.
[00:03] Don't change this get or stuff line.
[00:05] We are going over there right now.
"""
    stale_rewrite = """[00:01] I need to caught my thing before we go.
[00:03] Don't change this caught or thing line.
[00:05] We are going over there right now.
"""
    (tmp_path / f"{vid}.default-only.txt").write_text(original, encoding="utf-8")
    (tmp_path / f"{vid}.en.txt").write_text(stale_rewrite, encoding="utf-8")

    import lib.pipeline_guard as pipeline_guard
    import lib.translate_subtitles as translate_subtitles

    monkeypatch.setattr(pipeline_guard, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(translate_subtitles, "CACHE_DIR", tmp_path)

    path, kind = pipeline_guard.source_subtitle_path(vid, allow_legacy=False)
    text, loaded_path, loaded_kind = pipeline_guard.load_source_text_for_analysis(vid, allow_legacy=False)

    assert path == tmp_path / f"{vid}.default-only.txt"
    assert kind == "default_english"
    assert loaded_path == path
    assert loaded_kind == kind
    assert "get my stuff" in text
    assert "caught my thing" not in text


def test_source_language_sidecar_forces_default_english_over_stale_en(monkeypatch, tmp_path):
    vid = "source_sidecar_preserve"
    original = """[00:01] Gonna get stuff before we go back to the base.
[00:03] I got this, and I don't want the wording changed.
[00:05] Let's go now because the timer is running out.
"""
    stale_rewrite = """[00:01] Going to catch things before we return to the base.
[00:03] I caught this, and I don't want the wording changed.
[00:05] Let's leave now because the timer is running out.
"""
    (tmp_path / f"{vid}.default-only.txt").write_text(original, encoding="utf-8")
    (tmp_path / f"{vid}.default-only.source.json").write_text(json.dumps({"language": "en", "source": "youtube-auto-subs"}), encoding="utf-8")
    (tmp_path / f"{vid}.en.txt").write_text(stale_rewrite, encoding="utf-8")

    import lib.pipeline_guard as pipeline_guard
    import lib.translate_subtitles as translate_subtitles

    monkeypatch.setattr(pipeline_guard, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(translate_subtitles, "CACHE_DIR", tmp_path)

    path, kind = pipeline_guard.source_subtitle_path(vid, allow_legacy=False)
    text, loaded_path, loaded_kind = pipeline_guard.load_source_text_for_analysis(vid, allow_legacy=False)

    assert path == tmp_path / f"{vid}.default-only.txt"
    assert kind == "default_english"
    assert loaded_path == path
    assert loaded_kind == kind
    assert "Gonna get stuff" in text
    assert "catch things" not in text
