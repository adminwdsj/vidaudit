#!/usr/bin/env python3
"""Groq Whisper STT 客户端 — 无字幕时自动从音频转写文字。

默认指向 macminim4 上的 Groq Whisper 代理服务（内置 7 key 轮询），
也支持通过环境变量切换到其他 OpenAI 兼容的 STT 服务。

配置（均有默认值，开箱即用）：
  - WHISPER_BASE_URL  默认 http://111.22.105.10:25281/v1
  - WHISPER_API_KEY   默认 sk-ampcode
  - WHISPER_MODEL     默认 whisper-large-v3-turbo

用法：
    from lib.whisper_stt import transcribe_audio, is_stt_available
    if is_stt_available():
        text, segments = transcribe_audio("/path/to/audio.mp3")
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

# ── 配置 ──────────────────────────────────────────

DEFAULT_BASE_URL = "http://111.22.105.10:25281/v1"
DEFAULT_API_KEY = "sk-ampcode"
DEFAULT_MODEL = "whisper-large-v3-turbo"


def _cfg(name: str, default: str) -> str:
    return (os.environ.get(name) or "").strip() or default


def _get_config() -> tuple[str, str, str]:
    base = _cfg("WHISPER_BASE_URL", DEFAULT_BASE_URL)
    key = _cfg("WHISPER_API_KEY", DEFAULT_API_KEY)
    model = _cfg("WHISPER_MODEL", DEFAULT_MODEL)
    return base, key, model


# ── 公共 API ──────────────────────────────────────

def is_stt_available() -> bool:
    """检查 STT 配置是否就绪（有 API key 即视为可用）。"""
    _, key, _ = _get_config()
    return bool(key)


def transcribe_audio(
    audio_path: str | Path,
    *,
    language: str | None = None,
    timeout: float = 120.0,
    max_retries: int = 2,
) -> tuple[str, list[dict]]:
    """调用 Whisper 代理转写音频文件。

    Returns:
        (timestamped_text, segments)
        timestamped_text: "[MM:SS] text\\n..." 格式，与 vtt_to_timestamped_text 兼容
        segments: [{"start": float, "end": float, "text": str}, ...]
    """
    base, key, model = _get_config()
    if not key:
        raise RuntimeError("STT 未配置：请设置 WHISPER_API_KEY 环境变量")

    url = f"{base.rstrip('/')}/audio/transcriptions"
    audio_path = Path(audio_path)
    if not audio_path.exists():
        raise FileNotFoundError(f"音频文件不存在: {audio_path}")

    audio_data = audio_path.read_bytes()
    size_mb = len(audio_data) / (1024 * 1024)
    if size_mb > 25:
        print(f"  ⚠ 音频文件 {size_mb:.1f}MB 超过 25MB 限制，可能失败", flush=True)

    last_err = None
    for attempt in range(max_retries + 1):
        try:
            result = _call_api(url, audio_data, audio_path.name, model, key, language, timeout)
            segments = result.get("segments") or []
            parsed = [
                {"start": s.get("start", 0.0), "end": s.get("end", 0.0), "text": s.get("text", "").strip()}
                for s in segments if s.get("text", "").strip()
            ]
            text = _segments_to_timestamped(parsed)
            if not text.strip():
                plain = result.get("text", "").strip()
                if plain:
                    text = f"[00:00] {plain}"
                    if not parsed:
                        parsed = [{"start": 0.0, "end": 0.0, "text": plain}]
            return text, parsed
        except Exception as e:
            last_err = e
            print(f"  ⚠ STT 请求失败 (第{attempt+1}次): {e}", flush=True)
            if attempt < max_retries:
                time.sleep(2 ** attempt)

    raise RuntimeError(f"STT 转写失败（已重试 {max_retries} 次）: {last_err}")


# ── 内部实现 ──────────────────────────────────────

def _call_api(
    url: str, audio_data: bytes, filename: str,
    model: str, api_key: str, language: str | None, timeout: float,
) -> dict:
    """用 multipart/form-data 调用 OpenAI 兼容的转写 API。"""
    boundary = f"----PythonBoundary{int(time.time()*1000)}"
    parts: list[bytes] = []

    def _field(name: str, value: str):
        parts.append(
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{name}"\r\n\r\n'
            f"{value}\r\n".encode()
        )

    def _file(name: str, fname: str, data: bytes, ctype: str):
        parts.append(
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{name}"; filename="{fname}"\r\n'
            f"Content-Type: {ctype}\r\n\r\n".encode()
            + data + b"\r\n"
        )

    _file("file", filename, audio_data, "audio/mpeg")
    _field("model", model)
    if language:
        _field("language", language)

    parts.append(f"--{boundary}--\r\n".encode())
    body = b"".join(parts)

    req = urllib.request.Request(
        url, data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        err_body = ""
        try:
            err_body = e.read().decode("utf-8", errors="replace")[:500]
        except Exception:
            pass
        raise RuntimeError(f"STT API 返回 HTTP {e.code}: {err_body}") from e


def _segments_to_timestamped(segments: list[dict]) -> str:
    """将 segments 转为 [MM:SS] text 格式。"""
    lines = []
    seen: set[str] = set()
    for seg in segments:
        text = seg.get("text", "").strip()
        if not text or text in seen:
            continue
        seen.add(text)
        start = seg.get("start", 0.0)
        total_sec = int(start)
        mm, ss = total_sec // 60, total_sec % 60
        lines.append(f"[{mm:02d}:{ss:02d}] {text}")
    return "\n".join(lines)
