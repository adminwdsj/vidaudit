from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ingest import extract_vid as ingest_extract_vid
from lib.common_utils import extract_vid, normalize_cover_mode_alias
from lib.cover_analysis import _normalize_cover_mode as cover_normalize_cover_mode
from lib.llm_client import _normalize_cover_mode as llm_normalize_cover_mode
from pipeline import normalize_cover_mode as pipeline_normalize_cover_mode


def test_extract_vid_supports_full_youtube_url_matrix():
    vid = "dQw4w9WgXcQ"
    samples = [
        vid,
        f"https://www.youtube.com/watch?v={vid}",
        f"https://youtu.be/{vid}",
        f"https://www.youtube.com/embed/{vid}?feature=oembed",
        f"https://www.youtube.com/shorts/{vid}",
        f"https://www.youtube.com/v/{vid}?version=3",
        f"https://www.youtube.com/live/{vid}?si=demo",
    ]

    for sample in samples:
        assert extract_vid(sample) == vid
        assert ingest_extract_vid(sample) == vid


def test_extract_vid_returns_empty_string_for_invalid_input():
    assert extract_vid("not-a-youtube-id") == ""
    assert ingest_extract_vid("not-a-youtube-id") == ""


def test_cover_mode_aliases_are_consistent_across_entrypoints():
    samples = {
        None: "v10_5",
        "v10.5": "v10_5",
        "v105": "v10_5",
        "b": "v10_5",
        "compare": "compare",
        "v11": "v11a",
        "c": "v11a",
        "v11_text": "v11b",
    }

    for raw, expected in samples.items():
        assert normalize_cover_mode_alias(raw, default_mode="v10_5") == expected
        assert cover_normalize_cover_mode(raw) == expected
        assert llm_normalize_cover_mode(raw) == expected
        assert pipeline_normalize_cover_mode(raw) == expected
