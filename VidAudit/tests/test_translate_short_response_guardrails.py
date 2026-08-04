from __future__ import annotations

import io
import sys
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from lib import llm_client  # noqa: E402
from lib.translate_subtitles import (  # noqa: E402
    looks_like_english_subtitle,
    normalize_subtitle_text,
    realign_zh_to_english_timeline,
    translate_source_to_english,
)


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


def test_extract_content_strips_provider_thinking_details():
    data = {
        "choices": [
            {
                "message": {
                    "content": (
                        "<details>\n"
                        "<summary>Thinking</summary>\n\n"
                        "Internal draft that must not reach the report.\n"
                        "</details>\n\n"
                        "## 最终报告\n\n只保留这段正文。"
                    )
                }
            }
        ]
    }

    assert llm_client._extract_content(data) == "## 最终报告\n\n只保留这段正文。"


def test_long_text_stages_force_streaming_by_default(monkeypatch):
    monkeypatch.delenv("VIDAUDIT_SCENE_TAG_FORCE_STREAM", raising=False)
    monkeypatch.delenv("VIDAUDIT_STORY_FORCE_STREAM", raising=False)
    monkeypatch.delenv("VIDAUDIT_SCORING_FORCE_STREAM", raising=False)
    monkeypatch.delenv("VIDAUDIT_DISTILL_FORCE_STREAM", raising=False)

    assert llm_client._force_stream_for_request_stage("step_00_05_scene_tag")
    assert llm_client._force_stream_for_request_stage("step_01_01_story")
    assert llm_client._force_stream_for_request_stage("step_01_06_scoring")
    assert llm_client._force_stream_for_request_stage("step_03_01_distill")
    assert not llm_client._force_stream_for_request_stage("step_01_02_data")


def test_unknown_provider_error_skips_immediately_to_fallback(monkeypatch):
    attempts: list[str] = []
    candidates = [
        {"model": "removed-model", "endpoint": "mcfan", "base_url": "https://api.example/v1"},
        {"model": "working-model", "endpoint": "mcfan", "base_url": "https://api.example/v1"},
    ]

    def send_request(candidate, _payload, *, attempt):
        attempts.append(f"{candidate['model']}:{attempt}")
        if candidate["model"] == "removed-model":
            raise urllib.error.HTTPError(
                "https://api.example/v1/chat/completions",
                502,
                "Bad Gateway",
                {},
                io.BytesIO(b'{"error":{"message":"unknown provider for model removed-model"}}'),
            )
        return {"choices": [{"message": {"content": "OK"}}]}, 0.01, {}

    monkeypatch.setenv("VIDAUDIT_AUTO_MODEL_ROUTER", "0")
    monkeypatch.setattr(llm_client, "_wait_cooldown", lambda _candidate=None: None)

    content, _elapsed, _usage = llm_client._retry_loop_candidates(
        retries=6,
        candidates=candidates,
        make_payload_fn=lambda _candidate: b"{}",
        send_request_fn=send_request,
        should_retry_content_fn=lambda _content: (False, ""),
        max_wall_clock_sec=10,
    )

    assert content == "OK"
    assert attempts == ["removed-model:1", "working-model:1"]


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


def test_english_subtitle_detection_keeps_original_words():
    text = """[00:01] I need to get my stuff before we go.
[00:03] Don't change this thing or that word.
[00:05] We are going over there right now.
"""

    assert looks_like_english_subtitle(text)


def test_translate_source_to_english_preserves_english_default_over_stale_en(monkeypatch, tmp_path):
    vid = "preserve_source_words"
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

    def fail_llm_chat(*args, **kwargs):
        raise AssertionError("English source subtitles must not be sent to the model")

    monkeypatch.setattr("lib.translate_subtitles.CACHE_DIR", tmp_path)
    monkeypatch.setattr("lib.translate_subtitles.llm_chat", fail_llm_chat)

    from lib.translate_subtitles import translate_source_to_english  # noqa: E402

    en_text = translate_source_to_english(vid, force=False, model="gpt-5.5", candidates=[])

    assert "get my stuff" in en_text
    assert "caught my thing" not in en_text
    assert (tmp_path / f"{vid}.en.txt").read_text(encoding="utf-8") == normalize_subtitle_text(original)


def test_aligned_chinese_refreshes_stale_en_before_reusing_existing_zh(monkeypatch, tmp_path):
    vid = "aligned_preserve_source_words"
    original = """[00:01] I need to get my stuff before we go.
[00:03] Don't change this get or stuff line.
[00:05] We are going over there right now.
"""
    stale_rewrite = """[00:01] I need to caught my thing before we go.
[00:03] Don't change this caught or thing line.
[00:05] We are going over there right now.
"""
    existing_zh = """[00:01] 我要先拿东西。
[00:03] 不要改这一行里的 get 或 stuff。
[00:05] 我们现在就要过去。
"""
    (tmp_path / f"{vid}.default-only.txt").write_text(original, encoding="utf-8")
    (tmp_path / f"{vid}.en.txt").write_text(stale_rewrite, encoding="utf-8")
    (tmp_path / f"{vid}.zh.txt").write_text(existing_zh, encoding="utf-8")

    def fail_llm_chat(*args, **kwargs):
        raise AssertionError("Reusing existing zh should not call the model")

    monkeypatch.setattr("lib.translate_subtitles.CACHE_DIR", tmp_path)
    monkeypatch.setattr("lib.translate_subtitles.llm_chat", fail_llm_chat)

    from lib.translate_subtitles import translate_english_to_chinese_aligned  # noqa: E402

    zh_text = translate_english_to_chinese_aligned(vid, force=False, model="gpt-5.5", candidates=[])

    assert normalize_subtitle_text(zh_text) == normalize_subtitle_text(existing_zh)
    assert (tmp_path / f"{vid}.en.txt").read_text(encoding="utf-8") == normalize_subtitle_text(original)


def test_translate_source_to_english_preserves_original_line_count_for_long_english(monkeypatch, tmp_path):
    vid = "preserve_source_linebreaks"
    original = """[00:01] I need to get my stuff before we go, because this is one deliberately long English subtitle line that used to be split into multiple shorter subtitle entries by the automatic line breaker.
[00:09] Keep this second line exactly as one subtitle row too, even if it contains many words and would look long in a traditional SRT export.
[00:17] This final line should remain the final third row.
"""

    def fail_llm_chat(*args, **kwargs):
        raise AssertionError("English source subtitles must not be sent to the model")

    monkeypatch.setattr("lib.translate_subtitles.CACHE_DIR", tmp_path)
    monkeypatch.setattr("lib.translate_subtitles.llm_chat", fail_llm_chat)
    (tmp_path / f"{vid}.default-only.txt").write_text(original, encoding="utf-8")

    en_text = translate_source_to_english(vid, force=False, model="gpt-5.5", candidates=[])

    assert en_text == normalize_subtitle_text(original)
    assert len(en_text.splitlines()) == 3
    assert "[00:03]" not in en_text
    assert "[00:05]" not in en_text


def test_realign_zh_to_english_timeline_merges_old_split_rows():
    en_text = """[00:00] Oh boy, episode 10, here we go.
[00:10] Hey everyone, David R. Be here, Dr. of Songs of War. Here we are at the end of season 1,
[00:16] 10 episodes in over two hours of songs of war.
"""
    old_split_zh = """[00:00] <详情>
[00:00] 哎呀，来到第10集了，开始吧。
[00:10] 大家好，我是《战争之歌》的导演DavidR.B.。
[00:13] 我们已经来到第1季的结尾了。
[00:16] 十集下来，《战争之歌》已经超过两个小时了。
"""

    aligned = realign_zh_to_english_timeline(old_split_zh, en_text)

    assert aligned == """[00:00] 哎呀，来到第10集了，开始吧。
[00:10] 大家好，我是《战争之歌》的导演DavidR.B.。我们已经来到第1季的结尾了。
[00:16] 十集下来，《战争之歌》已经超过两个小时了。"""


def test_realign_zh_to_english_timeline_strips_model_artifacts_when_signature_matches():
    en_text = """[00:00] First line.
[00:10] Second line.
"""
    polluted_zh = """[00:00] <摘要>思考中</摘要>
[00:00] 第一行。
[00:10] 第二行。
[00:12] **正在润色带时间戳的字幕行**
"""

    aligned = realign_zh_to_english_timeline(polluted_zh, en_text)

    assert aligned == """[00:00] 第一行。
[00:10] 第二行。"""
