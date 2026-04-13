from __future__ import annotations

from pathlib import Path

import pytest

from VidAudit.lib import whisper_stt


def test_local_decode_options_enable_hallucination_guards() -> None:
    options = whisper_stt._local_decode_options(language="en")

    assert options["language"] == "en"
    assert options["temperature"] == 0.0
    assert options["condition_on_previous_text"] is False
    assert options["word_timestamps"] is True
    assert options["hallucination_silence_threshold"] == 1.0
    assert options["compression_ratio_threshold"] == 1.8
    assert options["no_speech_threshold"] == 0.3



def test_is_suspicious_transcript_detects_repetitive_hallucination() -> None:
    hallucinated = "even " * 120
    plausible = "I'm out."

    assert whisper_stt._is_suspicious_transcript(hallucinated) is True
    assert whisper_stt._is_suspicious_transcript(plausible) is False



def test_is_stt_available_returns_true_when_local_engine_available(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(whisper_stt, "_get_config", lambda: ("", "", ""))
    monkeypatch.setattr(whisper_stt, "_local_stt_available", lambda: True, raising=False)

    assert whisper_stt.is_stt_available() is True



def test_transcribe_audio_falls_back_to_local_engine_when_remote_api_is_restricted(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    audio_path = tmp_path / "demo.mp3"
    audio_path.write_bytes(b"ID3" + b"0" * 4096)

    def _raise_remote_error(*args, **kwargs):
        raise RuntimeError(
            'STT API 返回 HTTP 400: {"error":{"message":"Organization has been restricted.","code":"organization_restricted"}}'
        )

    local_calls: dict[str, object] = {}

    def _fake_local(path: str | Path, *, language: str | None = None):
        local_calls["path"] = Path(path)
        local_calls["language"] = language
        return "[00:00] local transcript", [{"start": 0.0, "end": 0.8, "text": "local transcript"}]

    monkeypatch.setattr(whisper_stt, "_call_api", _raise_remote_error)
    monkeypatch.setattr(whisper_stt, "_transcribe_audio_local", _fake_local, raising=False)
    monkeypatch.setattr(whisper_stt, "_local_stt_available", lambda: True, raising=False)
    monkeypatch.setattr(whisper_stt.time, "sleep", lambda *_args, **_kwargs: None)

    text, segments = whisper_stt.transcribe_audio(audio_path, language="en", max_retries=0)

    assert text == "[00:00] local transcript"
    assert segments == [{"start": 0.0, "end": 0.8, "text": "local transcript"}]
    assert local_calls == {"path": audio_path, "language": "en"}
