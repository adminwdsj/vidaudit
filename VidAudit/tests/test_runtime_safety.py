from __future__ import annotations

import importlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def test_cover_thumbnail_download_keeps_default_ssl_verification(monkeypatch):
    import urllib.request

    module = importlib.import_module("lib.cover_analysis")
    captured: dict[str, object] = {}

    def fake_urlopen(url, timeout=0, **kwargs):
        captured["url"] = url
        captured["timeout"] = timeout
        captured["kwargs"] = kwargs
        raise RuntimeError("stop-after-capture")

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    result = module._thumb_metrics_pipeline("dQw4w9WgXcQ")

    assert result is None
    assert captured["kwargs"] == {}


def test_whisper_stt_requires_explicit_env_configuration(monkeypatch):
    monkeypatch.delenv("WHISPER_BASE_URL", raising=False)
    monkeypatch.delenv("WHISPER_API_KEY", raising=False)
    monkeypatch.delenv("WHISPER_MODEL", raising=False)

    if "lib.whisper_stt" in sys.modules:
        del sys.modules["lib.whisper_stt"]
    module = importlib.import_module("lib.whisper_stt")

    assert module.is_stt_available() is False
