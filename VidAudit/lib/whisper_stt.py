#!/usr/bin/env python3
"""Whisper STT 客户端 — 无字幕时自动从音频转写文字。

默认优先走远端 OpenAI 兼容 STT 服务；远端不可用时，
会自动回退到本地 `mlx-whisper`（适合 Apple Silicon）。

配置：
  - WHISPER_BASE_URL      远端 STT 地址，默认 http://111.22.105.10:25281/v1
  - WHISPER_API_KEY       远端 STT key，默认 sk-ampcode
  - WHISPER_MODEL         远端模型，默认 whisper-large-v3-turbo
  - WHISPER_LOCAL_PYTHON  本地 mlx-whisper 所在 Python，可填相对项目根目录的路径
  - WHISPER_LOCAL_MODEL   本地模型，默认 mlx-community/whisper-large-v3-turbo

用法：
    from lib.whisper_stt import transcribe_audio, is_stt_available
    if is_stt_available():
        text, segments = transcribe_audio("/path/to/audio.mp3")
"""
from __future__ import annotations

import functools
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zlib
from collections import Counter
from pathlib import Path

# ── 配置 ──────────────────────────────────────────

DEFAULT_BASE_URL = "http://111.22.105.10:25281/v1"
DEFAULT_API_KEY = "sk-ampcode"
DEFAULT_MODEL = "whisper-large-v3-turbo"
DEFAULT_LOCAL_MODEL = "mlx-community/whisper-large-v3-turbo"
PROJECT_ROOT = Path(__file__).resolve().parents[1]
LOCAL_RESULT_MARKER = "__VIDAUDIT_LOCAL_STT_RESULT__="


def _cfg(name: str, default: str) -> str:
    return (os.environ.get(name) or "").strip() or default


def _get_config() -> tuple[str, str, str]:
    base = _cfg("WHISPER_BASE_URL", DEFAULT_BASE_URL)
    key = _cfg("WHISPER_API_KEY", DEFAULT_API_KEY)
    model = _cfg("WHISPER_MODEL", DEFAULT_MODEL)
    return base, key, model


def _get_local_model() -> str:
    return _cfg("WHISPER_LOCAL_MODEL", DEFAULT_LOCAL_MODEL)


def _local_decode_options(*, language: str | None = None) -> dict[str, object]:
    options: dict[str, object] = {
        "path_or_hf_repo": _get_local_model(),
        "verbose": None,
        "condition_on_previous_text": False,
        "temperature": 0.0,
        "compression_ratio_threshold": 1.8,
        "no_speech_threshold": 0.3,
        "word_timestamps": True,
        "hallucination_silence_threshold": 1.0,
    }
    if language:
        options["language"] = language
    return options


# ── 公共 API ──────────────────────────────────────

def is_stt_available() -> bool:
    """检查 STT 是否可用：远端可调，或本地 mlx-whisper 已就绪。"""
    _, key, _ = _get_config()
    return bool(key) or _local_stt_available()


def transcribe_audio(
    audio_path: str | Path,
    *,
    language: str | None = None,
    timeout: float = 120.0,
    max_retries: int = 2,
) -> tuple[str, list[dict]]:
    """调用 Whisper 转写音频文件。

    Returns:
        (timestamped_text, segments)
        timestamped_text: "[MM:SS] text\n..." 格式，与 vtt_to_timestamped_text 兼容
        segments: [{"start": float, "end": float, "text": str}, ...]
    """
    base, key, model = _get_config()
    audio_path = Path(audio_path)
    if not audio_path.exists():
        raise FileNotFoundError(f"音频文件不存在: {audio_path}")

    if not key:
        if _local_stt_available():
            print("  ↪ 未配置远端 STT，切换本地 MLX Whisper...", flush=True)
            return _transcribe_audio_local(audio_path, language=language)
        raise RuntimeError("STT 未配置：请设置 WHISPER_API_KEY，或准备本地 mlx-whisper 环境")

    url = f"{base.rstrip('/')}/audio/transcriptions"
    audio_data = audio_path.read_bytes()
    size_mb = len(audio_data) / (1024 * 1024)
    if size_mb > 25:
        print(f"  ⚠ 音频文件 {size_mb:.1f}MB 超过 25MB 限制，可能失败", flush=True)

    last_err = None
    for attempt in range(max_retries + 1):
        try:
            result = _call_api(url, audio_data, audio_path.name, model, key, language, timeout)
            return _parse_transcription_result(result)
        except Exception as e:
            last_err = e
            print(f"  ⚠ STT 请求失败 (第{attempt+1}次): {e}", flush=True)
            if _local_stt_available() and (_should_fallback_to_local(e) or attempt == max_retries):
                print("  ↪ 远端 STT 不可用，切换本地 MLX Whisper...", flush=True)
                return _transcribe_audio_local(audio_path, language=language)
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


@functools.lru_cache(maxsize=1)
def _resolve_local_python() -> str | None:
    candidates: list[Path] = []
    configured = (os.environ.get("WHISPER_LOCAL_PYTHON") or "").strip()
    if configured:
        candidates.append(_resolve_local_python_path(configured))
    candidates.append(PROJECT_ROOT / ".data/stt-py312/bin/python")
    candidates.append(Path(sys.executable).resolve())

    seen: set[str] = set()
    for candidate in candidates:
        candidate = candidate.expanduser()
        key = str(candidate)
        if key in seen:
            continue
        seen.add(key)
        if not candidate.exists():
            continue
        try:
            result = subprocess.run(
                [str(candidate), "-c", "import mlx_whisper"],
                capture_output=True,
                text=True,
                timeout=20,
            )
        except Exception:
            continue
        if result.returncode == 0:
            return str(candidate)
    return None


def _resolve_local_python_path(path_value: str) -> Path:
    path = Path(path_value).expanduser()
    if not path.is_absolute():
        path = (PROJECT_ROOT / path).resolve()
    return path


def _local_stt_available() -> bool:
    return _resolve_local_python() is not None


def _should_fallback_to_local(exc: Exception) -> bool:
    message = str(exc).lower()
    return (
        "http 400" in message
        or "organization_restricted" in message
        or "restricted" in message
        or "invalid_request_error" in message
    )


def _transcribe_audio_local(audio_path: str | Path, *, language: str | None = None) -> tuple[str, list[dict]]:
    python_bin = _resolve_local_python()
    if not python_bin:
        raise RuntimeError("本地 STT 不可用：未找到可导入 mlx_whisper 的 Python 环境")

    helper = (
        "import json, sys\n"
        "from mlx_whisper import transcribe\n"
        "audio_path = sys.argv[1]\n"
        "options = json.loads(sys.argv[2])\n"
        "model = options.pop('path_or_hf_repo')\n"
        "result = transcribe(audio_path, path_or_hf_repo=model, **options)\n"
        "segments = []\n"
        "for seg in result.get('segments') or []:\n"
        "    text = (seg.get('text') or '').strip()\n"
        "    if not text:\n"
        "        continue\n"
        "    segments.append({\"start\": float(seg.get('start', 0.0)), \"end\": float(seg.get('end', 0.0)), \"text\": text, \"avg_logprob\": seg.get('avg_logprob'), \"compression_ratio\": seg.get('compression_ratio'), \"no_speech_prob\": seg.get('no_speech_prob'), \"temperature\": seg.get('temperature')})\n"
        f"print({LOCAL_RESULT_MARKER!r} + json.dumps({{\"text\": (result.get('text') or '').strip(), \"segments\": segments}}, ensure_ascii=False))\n"
    )
    env = os.environ.copy()
    env.setdefault("PYTHONUNBUFFERED", "1")
    env.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
    decode_options = _local_decode_options(language=language)
    result = subprocess.run(
        [python_bin, "-c", helper, str(audio_path), json.dumps(decode_options, ensure_ascii=False)],
        capture_output=True,
        text=True,
        timeout=1800,
        env=env,
    )
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()[-1000:]
        raise RuntimeError(f"本地 MLX Whisper 转写失败: {detail or 'unknown error'}")

    payload = _extract_local_payload(result.stdout)
    _validate_local_result(payload)
    return _parse_transcription_result(payload)


def _extract_local_payload(stdout: str) -> dict:
    for line in reversed(stdout.splitlines()):
        if line.startswith(LOCAL_RESULT_MARKER):
            return json.loads(line[len(LOCAL_RESULT_MARKER):])
    snippet = stdout.strip()[-1000:]
    raise RuntimeError(f"本地 MLX Whisper 未返回结果: {snippet or 'empty stdout'}")


def _validate_local_result(result: dict) -> None:
    if _is_suspicious_transcript(_raw_transcript_text(result)):
        raise RuntimeError("本地 MLX Whisper 结果疑似灌水/幻听，已拒绝使用该转写结果")


def _raw_transcript_text(result: dict) -> str:
    direct_text = _normalize_text(result.get("text") or "")
    if direct_text:
        return direct_text
    segment_texts = [
        _normalize_text((seg.get("text") or ""))
        for seg in (result.get("segments") or [])
    ]
    return _normalize_text(" ".join(text for text in segment_texts if text))


def _is_suspicious_transcript(text: str) -> bool:
    normalized = _normalize_text(text)
    if len(normalized) < 60:
        return False

    payload = normalized.encode("utf-8", errors="ignore")
    if payload:
        compressed = zlib.compress(payload)
        if compressed and len(payload) / len(compressed) >= 6.0:
            return True

    tokens = re.findall(r"\w+", normalized.lower(), flags=re.UNICODE)
    if len(tokens) < 12:
        return False

    dominant_count = Counter(tokens).most_common(1)[0][1]
    dominant_ratio = dominant_count / len(tokens)
    unique_ratio = len(set(tokens)) / len(tokens)
    return dominant_ratio >= 0.6 or unique_ratio <= 0.25


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _parse_transcription_result(result: dict) -> tuple[str, list[dict]]:
    segments = [
        {"start": s.get("start", 0.0), "end": s.get("end", 0.0), "text": (s.get("text") or "").strip()}
        for s in (result.get("segments") or [])
        if (s.get("text") or "").strip()
    ]
    text = _segments_to_timestamped(segments)
    if not text.strip():
        plain = (result.get("text") or "").strip()
        if plain:
            text = f"[00:00] {plain}"
            if not segments:
                segments = [{"start": 0.0, "end": 0.0, "text": plain}]
    return text, segments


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
