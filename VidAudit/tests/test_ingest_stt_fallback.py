from __future__ import annotations

import importlib
import json
from pathlib import Path

from VidAudit import ingest


def test_stt_fallback_accepts_short_but_valid_single_line_transcript(
    tmp_path: Path,
    monkeypatch,
) -> None:
    vid = "demoShort01"
    audio_path = tmp_path / f"{vid}.audio.mp3"
    audio_path.write_bytes(b"ID3" + b"0" * 4096)

    monkeypatch.setattr(ingest, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(ingest, "_download_audio", lambda _vid: audio_path)

    whisper_stt = importlib.import_module("lib.whisper_stt")
    monkeypatch.setattr(whisper_stt, "is_stt_available", lambda: True)
    monkeypatch.setattr(
        whisper_stt,
        "transcribe_audio",
        lambda *_args, **_kwargs: (
            "[00:00] I'm out.",
            [{"start": 0.0, "end": 0.8, "text": "I'm out."}],
        ),
    )

    sub_path = ingest._stt_fallback(vid)

    assert sub_path == tmp_path / f"{vid}.default-only.txt"
    assert sub_path.read_text(encoding="utf-8") == "[00:00] I'm out."



def test_ingest_one_rebuilds_suspicious_cached_stt_transcript(
    tmp_path: Path,
    monkeypatch,
) -> None:
    vid = "demoShort01"
    meta_path = tmp_path / f"{vid}.meta.json"
    sub_path = tmp_path / f"{vid}.default-only.txt"
    asr_path = tmp_path / f"{vid}.asr.json"
    audio_path = tmp_path / f"{vid}.audio.mp3"

    meta_path.write_text(json.dumps({"title": "old title"}), encoding="utf-8")
    sub_path.write_text("[00:00] " + ("even " * 120), encoding="utf-8")
    asr_path.write_text(json.dumps({"source": "whisper-stt"}), encoding="utf-8")
    audio_path.write_bytes(b"ID3" + b"0" * 4096)

    monkeypatch.setattr(ingest, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(ingest, "fetch_meta", lambda _vid: {"title": "fresh title", "subtitles": {}, "automatic_captions": {}})
    monkeypatch.setattr(ingest, "_download_audio", lambda _vid: audio_path)

    whisper_stt = importlib.import_module("lib.whisper_stt")
    monkeypatch.setattr(whisper_stt, "is_stt_available", lambda: True)
    monkeypatch.setattr(
        whisper_stt,
        "transcribe_audio",
        lambda *_args, **_kwargs: (
            "[00:00] I'm out.",
            [{"start": 0.0, "end": 0.8, "text": "I'm out."}],
        ),
    )

    result = ingest.ingest_one(vid)

    assert result["status"] == "ok"
    assert result["title"] == "fresh title"
    assert sub_path.read_text(encoding="utf-8") == "[00:00] I'm out."
