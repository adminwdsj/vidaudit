#!/usr/bin/env python3
"""Groq Whisper STT 客户端 — 无字幕时自动从音频转写文字。

默认指向 macminim4 上的 Groq Whisper 代理服务（内置 7 key 轮询），
也支持通过环境变量切换到其他 OpenAI 兼容的 STT 服务。

配置（均有默认值，开箱即用）：
  - WHISPER_BASE_URL  默认 http://111.22.105.10:25281/v1
  - WHISPER_API_KEY   默认 sk-ampcode
  - WHISPER_MODEL     默认 whisper-large-v3-turbo

如果 WHISPER_MODEL=mimo-v2.5-asr，则调用 Xiaomi Mimo ASR 的 /chat/completions：
  - WHISPER_BASE_URL  例如 https://token-plan-sgp.xiaomimimo.com/v1
  - WHISPER_API_KEY   Mimo API key

用法：
    from lib.whisper_stt import transcribe_audio, is_stt_available
    if is_stt_available():
        text, segments = transcribe_audio("/path/to/audio.mp3")
"""
from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

try:
    from lib.common_utils import BASE_DIR, CACHE_DIR, load_env_value
except ImportError:
    from common_utils import BASE_DIR, CACHE_DIR, load_env_value

# ── 配置 ──────────────────────────────────────────

DEFAULT_BASE_URL = "http://111.22.105.10:25281/v1"
DEFAULT_API_KEY = "sk-ampcode"
DEFAULT_MODEL = "whisper-large-v3-turbo"


def _cfg(name: str, default: str) -> str:
    return load_env_value(name, default=default).strip() or default


def _get_config() -> tuple[str, str, str]:
    base = _cfg("WHISPER_BASE_URL", DEFAULT_BASE_URL)
    key = _cfg("WHISPER_API_KEY", DEFAULT_API_KEY)
    model = _cfg("WHISPER_MODEL", DEFAULT_MODEL)
    return base, key, model


def _get_fallback_config() -> tuple[str, str, str] | None:
    """Mimo ASR 偶发 200 空文本时，回退到 Whisper 兼容 STT。"""
    base = _cfg("WHISPER_FALLBACK_BASE_URL", DEFAULT_BASE_URL)
    key = _cfg("WHISPER_FALLBACK_API_KEY", DEFAULT_API_KEY)
    model = _cfg("WHISPER_FALLBACK_MODEL", DEFAULT_MODEL)
    if not key or _is_mimo_asr_model(model):
        return None
    return base, key, model


def _load_openai_gateway_config() -> tuple[str, str]:
    """读取主 OpenAI 兼容网关；优先环境变量，回退 model-settings.json 的第一个 endpoint。"""
    base = _cfg("OPENAI_BASE_URL", "").strip() or _cfg("LLM_BASE_URL", "").strip()
    key = _cfg("OPENAI_API_KEY", "").strip() or _cfg("LLM_API_KEY", "").strip()
    if base and key:
        return base, key
    settings_path = BASE_DIR / "model-settings.json"
    try:
        data = json.loads(settings_path.read_text(encoding="utf-8"))
        endpoints = data.get("endpoints") or []
        if endpoints:
            ep = endpoints[0] or {}
            base = base or str(ep.get("base_url") or "").strip()
            key = key or str(ep.get("api_key") or "").strip()
    except Exception:
        pass
    return base, key


def _chat_asr_models() -> list[str]:
    raw = _cfg(
        "VIDAUDIT_CHAT_ASR_MODELS",
        "mimo-pro,mimo,nv-nano-omni,gpt-5.5,gpt-5.4,gem-31-pro,gemini-flash-lite-free,Gemini-Flash-Free",
    )
    models: list[str] = []
    for item in raw.split(","):
        model = item.strip()
        if model and model not in models:
            models.append(model)
    return models


def _is_mimo_asr_model(model: str) -> bool:
    return model.strip().lower() == "mimo-v2.5-asr"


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
    mime_type = _guess_audio_mime(audio_path.name)
    size_mb = len(audio_data) / (1024 * 1024)
    if size_mb > 25:
        print(f"  ⚠ 音频文件 {size_mb:.1f}MB 超过 25MB 限制，可能失败", flush=True)

    last_err = None
    for attempt in range(max_retries + 1):
        try:
            if _is_mimo_asr_model(model):
                result = _call_mimo_asr(base, audio_data, model, key, language, timeout, mime_type)
            else:
                result = _call_api(url, audio_data, audio_path.name, model, key, language, timeout, mime_type)
            return _normalize_transcription_result(result)
        except Exception as e:
            last_err = e
            print(f"  ⚠ STT 请求失败 (第{attempt+1}次): {e}", flush=True)
            if attempt < max_retries:
                time.sleep(2 ** attempt)

    if _is_mimo_asr_model(model):
        fallback = _get_fallback_config()
        if fallback:
            fb_base, fb_key, fb_model = fallback
            fb_url = f"{fb_base.rstrip('/')}/audio/transcriptions"
            print(f"  ⚠ Mimo ASR 未产出有效文本，切换 Whisper 兼容 STT 兜底: {fb_model}", flush=True)
            fallback_timeout = max(float(timeout or 0), float(_cfg("WHISPER_FALLBACK_TIMEOUT", "420")))
            fallback_retries = max(1, int(_cfg("WHISPER_FALLBACK_RETRIES", "2") or "2"))
            fallback_last_error = None
            for fb_attempt in range(1, fallback_retries + 1):
                try:
                    result = _call_api(fb_url, audio_data, audio_path.name, fb_model, fb_key, language, fallback_timeout, mime_type)
                    return _normalize_transcription_result(result)
                except Exception as fallback_error:
                    fallback_last_error = fallback_error
                    print(f"  ⚠ Whisper 兜底失败 (第{fb_attempt}次/{fallback_retries}): {fallback_error}", flush=True)
                    if fb_attempt < fallback_retries:
                        time.sleep(min(2 * fb_attempt, 8))
            try:
                return _transcribe_with_chat_asr_pool(audio_data, audio_path.name, language, timeout, mime_type)
            except Exception as chat_error:
                try:
                    return _transcribe_with_local_whisper_cpp(audio_path, language, timeout)
                except Exception as local_error:
                    raise RuntimeError(
                        f"STT 转写失败（Mimo 已重试 {max_retries} 次，Whisper 兜底也失败，通用音频模型池和本地 Whisper 也失败）: "
                        f"Mimo={last_err}; fallback={fallback_last_error}; chat_asr={chat_error}; local={local_error}"
                    ) from local_error

    try:
        return _transcribe_with_chat_asr_pool(audio_data, audio_path.name, language, timeout, mime_type)
    except Exception as chat_error:
        try:
            return _transcribe_with_local_whisper_cpp(audio_path, language, timeout)
        except Exception as local_error:
            raise RuntimeError(
                f"STT 转写失败（已重试 {max_retries} 次，通用音频模型池和本地 Whisper 也失败）: "
                f"{last_err}; chat_asr={chat_error}; local={local_error}"
            ) from local_error


# ── 内部实现 ──────────────────────────────────────

def _guess_audio_mime(filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix == ".wav":
        return "audio/wav"
    if suffix == ".mp3":
        return "audio/mpeg"
    return "audio/mpeg"


def _normalize_transcription_result(result: dict) -> tuple[str, list[dict]]:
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
    if not text.strip():
        raise RuntimeError("STT 返回空文本")
    return text, parsed


def _call_api(
    url: str, audio_data: bytes, filename: str,
    model: str, api_key: str, language: str | None, timeout: float, mime_type: str | None = None,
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

    _file("file", filename, audio_data, mime_type or _guess_audio_mime(filename))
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


def _call_mimo_asr(
    base_url: str,
    audio_data: bytes,
    model: str,
    api_key: str,
    language: str | None,
    timeout: float,
    mime_type: str = "audio/mpeg",
) -> dict:
    """调用 Xiaomi Mimo OpenAI 兼容 ASR 接口。"""
    url = f"{base_url.rstrip('/')}/chat/completions"
    mimo_language = language if language in {"zh", "en", "auto"} else "auto"
    audio_url = f"data:{mime_type};base64," + base64.b64encode(audio_data).decode("ascii")
    payload = {
        "model": model,
        "messages": [
            {
                "role": "user",
                "content": [
                    {
                        "type": "input_audio",
                        "input_audio": {"data": audio_url},
                    }
                ],
            }
        ],
        "asr_options": {"language": mimo_language},
    }
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {
        "api-key": api_key,
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        err_body = ""
        try:
            err_body = e.read().decode("utf-8", errors="replace")[:500]
        except Exception:
            pass
        raise RuntimeError(f"Mimo ASR API 返回 HTTP {e.code}: {err_body}") from e

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise RuntimeError(f"Mimo ASR 返回非 JSON: {raw[:500]}") from e

    text = _extract_mimo_text(data).strip()
    if not text:
        raise RuntimeError(f"Mimo ASR 返回空文本: {raw[:500]}")
    return {"text": text, "segments": [{"start": 0.0, "end": 0.0, "text": text}]}


def _extract_mimo_text(data: dict) -> str:
    choices = data.get("choices") or []
    if choices:
        message = choices[0].get("message") or {}
        content = message.get("content")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            return "\n".join(str(item.get("text") or "").strip() for item in content if isinstance(item, dict))
    content = data.get("content")
    if isinstance(content, list):
        return "\n".join(str(item.get("text") or "").strip() for item in content if isinstance(item, dict))
    if isinstance(content, str):
        return content
    return ""


def _clean_chat_asr_text(text: str) -> str:
    src = str(text or "").strip()
    src = re.sub(r"(?is)<think>.*?</think>", "", src)
    src = src.replace("```text", "").replace("```", "")
    src = re.sub(r"(?im)^\s*(?:字幕|转写|transcript|transcription)\s*[:：]\s*", "", src).strip()
    return src


def _looks_like_no_audio_response(text: str) -> bool:
    lowered = str(text or "").strip().lower()
    markers = (
        "no audio file attached",
        "don't see any audio",
        "do not see any audio",
        "provide the audio file",
        "please upload",
        "cannot access the audio",
        "can't access the audio",
        "unable to access the audio",
        "i can’t listen",
        "i can't listen",
        "as a text-based",
    )
    return any(marker in lowered for marker in markers)


def _timestamp_hit_count(text: str) -> int:
    return len(re.findall(r"(?m)^\s*\[\d{1,2}:\d{2}(?::\d{2})?\]", str(text or "")))


def _plain_text_to_timestamped(text: str, approx_chars_per_line: int = 42, approx_sec_per_line: int = 5) -> tuple[str, list[dict]]:
    src = _clean_chat_asr_text(text)
    if not src:
        raise RuntimeError("通用音频模型返回空文本")
    if re.search(r"(?m)^\s*\[\d{1,2}:\d{2}(?::\d{2})?\]", src):
        lines = [line.strip() for line in src.splitlines() if line.strip()]
        parsed = []
        for line in lines:
            m = re.match(r"^\[(\d{1,2}):(\d{2})(?::(\d{2}))?\]\s*(.+)$", line)
            if not m:
                continue
            if m.group(3) is None:
                start = int(m.group(1)) * 60 + int(m.group(2))
            else:
                start = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
            parsed.append({"start": float(start), "end": float(start + approx_sec_per_line), "text": m.group(4).strip()})
        return "\n".join(lines), parsed

    pieces = re.split(r"(?<=[。！？!?\.])\s+|\n+", src)
    chunks: list[str] = []
    for piece in pieces:
        piece = piece.strip()
        if not piece:
            continue
        while len(piece) > approx_chars_per_line * 2:
            chunks.append(piece[:approx_chars_per_line].strip())
            piece = piece[approx_chars_per_line:].strip()
        if piece:
            chunks.append(piece)
    if not chunks:
        chunks = [src]
    lines: list[str] = []
    segments: list[dict] = []
    sec = 0
    for chunk in chunks:
        mm, ss = sec // 60, sec % 60
        lines.append(f"[{mm:02d}:{ss:02d}] {chunk}")
        segments.append({"start": float(sec), "end": float(sec + approx_sec_per_line), "text": chunk})
        sec += approx_sec_per_line
    return "\n".join(lines), segments


def _extract_chat_message_text(data: dict) -> str:
    choices = data.get("choices") or []
    if choices:
        message = choices[0].get("message") or {}
        content = message.get("content")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts: list[str] = []
            for item in content:
                if isinstance(item, dict):
                    parts.append(str(item.get("text") or item.get("content") or "").strip())
            return "\n".join(part for part in parts if part)
    text = data.get("text") or data.get("content") or ""
    return str(text or "")


def _call_chat_audio_asr(
    base_url: str,
    api_key: str,
    model: str,
    audio_data: bytes,
    filename: str,
    language: str | None,
    timeout: float,
    mime_type: str,
) -> tuple[str, list[dict]]:
    lang_note = language or "auto"
    audio_b64 = base64.b64encode(audio_data).decode("ascii")
    payload = {
        "model": model,
        "messages": [
            {
                "role": "system",
                "content": "你是专业多语言听写员。只做音频转写，不翻译、不总结、不解释。",
            },
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": (
                            "请把这段音频完整转写成原语言字幕。"
                            f"语言优先按 {lang_note}，如果不匹配请自动识别。"
                            "尽量输出 [MM:SS] 文本；如果不能精确时间戳，也只输出完整转写正文，不要输出说明。"
                        ),
                    },
                    {
                        "type": "input_audio",
                        "input_audio": {"data": audio_b64, "format": Path(filename).suffix.lstrip('.') or "mp3"},
                    },
                ],
            },
        ],
        "temperature": 0,
        "max_tokens": int(os.environ.get("VIDAUDIT_CHAT_ASR_MAX_TOKENS", "6000") or "6000"),
    }
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        f"{base_url.rstrip('/')}/chat/completions",
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as e:
        err_body = ""
        try:
            err_body = e.read().decode("utf-8", errors="replace")[:500]
        except Exception:
            pass
        raise RuntimeError(f"{model} 音频转写 HTTP {e.code}: {err_body}") from e
    text = _clean_chat_asr_text(_extract_chat_message_text(data))
    return _plain_text_to_timestamped(text)


def _transcribe_with_chat_asr_pool(
    audio_data: bytes,
    filename: str,
    language: str | None,
    timeout: float,
    mime_type: str,
) -> tuple[str, list[dict]]:
    base_url, api_key = _load_openai_gateway_config()
    if not base_url or not api_key:
        raise RuntimeError("通用音频模型池未配置 OPENAI/LLM 网关")
    max_audio_mb = float(os.environ.get("VIDAUDIT_CHAT_ASR_MAX_AUDIO_MB", "8") or "8")
    size_mb = len(audio_data) / (1024 * 1024)
    if size_mb > max_audio_mb:
        raise RuntimeError(f"音频 {size_mb:.1f}MB 超过通用音频模型池限制 {max_audio_mb:.1f}MB，需走分段 STT")
    errors: list[str] = []
    pool_timeout = max(float(timeout or 0), float(os.environ.get("VIDAUDIT_CHAT_ASR_TIMEOUT", "360") or "360"))
    for model in _chat_asr_models():
        try:
            print(f"  🎧 通用音频转写候选: {model}", flush=True)
            text, segments = _call_chat_audio_asr(base_url, api_key, model, audio_data, filename, language, pool_timeout, mime_type)
            if not text.strip():
                raise RuntimeError("返回空文本")
            if _looks_like_no_audio_response(text):
                raise RuntimeError("模型未读取到音频，只返回了索要音频文件的提示")
            if len(text.strip()) < 160 or _timestamp_hit_count(text) < 3:
                raise RuntimeError(f"转写内容过短或时间戳不足（{len(text.strip())}字，{_timestamp_hit_count(text)}条时间戳）")
            print(f"  ✅ 通用音频转写成功: {model} | {len(text)}字", flush=True)
            return text, segments
        except Exception as e:
            errors.append(f"{model}: {e}")
            print(f"  ⚠ 通用音频转写失败: {model}: {e}", flush=True)
    raise RuntimeError("; ".join(errors[-5:]))


def _resolve_executable(env_name: str, candidates: list[str]) -> str:
    configured = os.environ.get(env_name, "").strip()
    for item in [configured, *candidates]:
        if not item:
            continue
        if "/" in item and Path(item).exists():
            return item
        if "/" not in item:
            return item
    return candidates[-1]


def _local_whisper_model_path() -> Path:
    configured = os.environ.get("VIDAUDIT_LOCAL_WHISPER_MODEL", "").strip()
    if configured:
        return Path(configured).expanduser()
    model_dirs = [
        CACHE_DIR.parent / "models" / "whisper",
        BASE_DIR.parent.parent / "data" / "models" / "whisper",
        BASE_DIR.parent / "data" / "models" / "whisper",
        BASE_DIR / "data" / "models" / "whisper",
    ]
    for model_dir in model_dirs:
        for name in ("ggml-small.bin", "ggml-base.bin", "ggml-tiny.bin"):
            path = model_dir / name
            if path.exists():
                return path
    return model_dirs[0] / "ggml-small.bin"


def _ensure_wav_for_whisper(audio_path: Path) -> Path:
    wav_path = audio_path.with_suffix(".whisper16k.wav")
    if wav_path.exists() and wav_path.stat().st_size > 1000:
        return wav_path
    ffmpeg_bin = _resolve_executable("VIDAUDIT_FFMPEG_BIN", ["/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg", "ffmpeg"])
    cmd = [ffmpeg_bin, "-y", "-i", str(audio_path), "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", str(wav_path)]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if result.returncode != 0 or not wav_path.exists():
        raise RuntimeError(f"ffmpeg 转 WAV 失败: {(result.stderr or result.stdout)[:300]}")
    return wav_path


def _parse_whisper_cpp_output(text: str) -> tuple[str, list[dict]]:
    src = str(text or "").strip()
    if not src:
        raise RuntimeError("本地 Whisper 输出为空")
    lines: list[str] = []
    segments: list[dict] = []
    for raw in src.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = re.match(r"^\[(\d{2}):(\d{2}):(\d{2})[\.,]\d+\s*-->\s*(\d{2}):(\d{2}):(\d{2})[\.,]\d+\]\s*(.+)$", line)
        if m:
            start = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
            end = int(m.group(4)) * 3600 + int(m.group(5)) * 60 + int(m.group(6))
            txt = m.group(7).strip()
            if txt:
                mm, ss = start // 60, start % 60
                lines.append(f"[{mm:02d}:{ss:02d}] {txt}")
                segments.append({"start": float(start), "end": float(end), "text": txt})
            continue
        # whisper.cpp -otxt 可能只输出纯文本；后续统一粗切时间戳。
    if lines:
        return "\n".join(lines), segments
    return _plain_text_to_timestamped(src)


def _read_whisper_output_files(prefix: Path) -> str:
    candidates = [prefix.with_suffix(".srt"), prefix.with_suffix(".vtt"), prefix.with_suffix(".txt")]
    for path in candidates:
        if path.exists() and path.stat().st_size > 0:
            raw = path.read_text(encoding="utf-8", errors="replace")
            if path.suffix == ".srt":
                converted: list[str] = []
                current_time = "[00:00]"
                for line in raw.splitlines():
                    s = line.strip()
                    if not s or s.isdigit():
                        continue
                    m = re.match(r"^(\d{2}):(\d{2}):(\d{2})[\.,]\d+\s*-->\s*", s)
                    if m:
                        start = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
                        current_time = f"[{start // 60:02d}:{start % 60:02d}]"
                        continue
                    converted.append(f"{current_time} {s}")
                return "\n".join(converted)
            return raw
    return ""


def _transcribe_with_local_whisper_cpp(audio_path: Path, language: str | None, timeout: float) -> tuple[str, list[dict]]:
    if os.environ.get("VIDAUDIT_LOCAL_WHISPER", "1").strip().lower() in {"0", "false", "no", "off"}:
        raise RuntimeError("本地 Whisper 已关闭")
    model_path = _local_whisper_model_path()
    if not model_path.exists():
        raise RuntimeError(f"本地 Whisper 模型不存在: {model_path}")
    whisper_bin = _resolve_executable(
        "VIDAUDIT_WHISPER_CPP_BIN",
        ["/opt/homebrew/bin/whisper-cli", "/opt/homebrew/bin/whisper-cpp", "/usr/local/bin/whisper-cli", "whisper-cli"],
    )
    wav_path = _ensure_wav_for_whisper(Path(audio_path))
    out_prefix = wav_path.with_suffix(".whisper")
    lang = language if language and language not in {"auto", "none"} else "auto"
    cmd = [whisper_bin, "-m", str(model_path), "-f", str(wav_path), "-l", lang, "-osrt", "-otxt", "-of", str(out_prefix)]
    print(f"  🎧 本地 Whisper 转写: {Path(whisper_bin).name} | model={model_path.name} | lang={lang}", flush=True)
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=max(float(timeout or 0), 900))
    if result.returncode != 0:
        raise RuntimeError(f"whisper.cpp 失败: {(result.stderr or result.stdout)[:500]}")
    raw = _read_whisper_output_files(out_prefix)
    if not raw.strip():
        raw = (result.stdout or "").strip()
    text, segments = _parse_whisper_cpp_output(raw)
    if not text.strip():
        raise RuntimeError("本地 Whisper 未生成有效字幕")
    print(f"  ✅ 本地 Whisper 转写成功: {len(text)}字", flush=True)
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
