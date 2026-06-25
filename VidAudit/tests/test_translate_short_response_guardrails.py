from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from lib import llm_client  # noqa: E402
from lib.translate_subtitles import normalize_subtitle_text  # noqa: E402


def test_extract_content_keeps_short_primary_content_instead_of_reasoning():
    data = {
        "choices": [
            {
                "message": {
                    "content": "[00:20] 我先撤啦！",
                    "reasoning_content": "I need to provide a simple line with a timestamp translated into Chinese.",
                }
            }
        ]
    }

    assert llm_client._extract_content(data) == "[00:20] 我先撤啦！"


def test_translate_subtitle_single_line_uses_small_min_result_len(monkeypatch, tmp_path):
    vid = "short_case"
    (tmp_path / f"{vid}.default-only.txt").write_text("[00:20] I'm out.\n", encoding="utf-8")
    (tmp_path / f"{vid}.title").write_text("Short sample", encoding="utf-8")

    captured: dict[str, object] = {}

    def fake_llm_chat(model, system_prompt, user_prompt, **kwargs):
        captured["min_result_len"] = kwargs.get("min_result_len")
        return "[00:20] 我先撤啦！", 0.01, {"_used_model": model, "_used_endpoint": "fake"}

    monkeypatch.setattr("lib.translate_subtitles.CACHE_DIR", tmp_path)
    monkeypatch.setattr("lib.translate_subtitles.llm_chat", fake_llm_chat)
    monkeypatch.setattr("lib.translate_subtitles.get_stage_candidates", lambda _stage: [{"model": "kimi-k2.5-TX", "endpoint": "fake", "base_url": "", "api_key": ""}])
    monkeypatch.setattr("lib.translate_subtitles.resolve_all_terms", lambda *args, **kwargs: [])
    monkeypatch.setattr("lib.translate_subtitles.enforce_term_consistency", lambda text, _pairs: text)
    monkeypatch.setattr("lib.translate_subtitles.compute_translation_metrics", lambda *args, **kwargs: {
        "term_consistency": 1.0,
        "timestamp_validity": 1.0,
        "avg_line_length": 6.0,
        "fragment_ratio": 0.0,
    })
    monkeypatch.setattr("lib.translate_subtitles.save_translation_metrics", lambda *args, **kwargs: tmp_path / f"{vid}.translation_metrics.json")
    monkeypatch.setattr("lib.translate_subtitles.run_targeted_rework", lambda **kwargs: (
        kwargs["zh_text"],
        kwargs["baseline_metrics"],
        {"rework_triggered": False, "before_after": {}, "rework_rounds": []},
    ))

    result = llm_client is not None and normalize_subtitle_text  # keep imports used for lint
    assert result

    from lib.translate_subtitles import translate_subtitle  # noqa: E402

    zh_text = translate_subtitle(vid, force=True, model="kimi-k2.5-TX")

    assert zh_text == "[00:20] 我先撤啦！"
    assert captured["min_result_len"] == 0
