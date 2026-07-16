#!/usr/bin/env python3
"""
ingest.py — YouTube URL/vid → 下载字幕 + meta + 热力图 → 写入 .sub_cache

用法：
  python3 ingest.py https://www.youtube.com/watch?v=dQw4w9WgXcQ
  python3 ingest.py dQw4w9WgXcQ
  python3 ingest.py url1 url2 url3          # 多个
  python3 ingest.py --file urls.txt         # 从文件读
  cat urls.txt | python3 ingest.py --stdin  # 从 stdin 读
"""
from __future__ import annotations

import argparse, glob as _glob, json, os, random, re, subprocess, sys, time
from pathlib import Path

try:
    from lib.common_utils import CACHE_DIR as SHARED_CACHE_DIR, atomic_write_json, extract_vid
    from lib.pipeline_guard import is_valid_subtitle_text, is_valid_subtitle_file
except ModuleNotFoundError:
    from common_utils import CACHE_DIR as SHARED_CACHE_DIR, atomic_write_json, extract_vid
    from pipeline_guard import is_valid_subtitle_text, is_valid_subtitle_file

BASE_DIR = Path(__file__).resolve().parent
CACHE_DIR = SHARED_CACHE_DIR
CACHE_DIR.mkdir(parents=True, exist_ok=True)


def _resolve_tool(name: str) -> str:
    """解析媒体工具路径，避免 launchd/SSH 环境 PATH 缺少 Homebrew 目录。"""
    env_key = f"VIDAUDIT_{name.upper().replace('-', '_')}_BIN"
    configured = os.environ.get(env_key, "").strip()
    candidates = [configured, f"/opt/homebrew/bin/{name}", f"/usr/local/bin/{name}", name]
    for candidate in candidates:
        if not candidate:
            continue
        if "/" in candidate and Path(candidate).exists():
            return candidate
        if "/" not in candidate:
            return candidate
    return name


YT_DLP_BIN = _resolve_tool("yt-dlp")
FFMPEG_BIN = _resolve_tool("ffmpeg")
NODE_BIN = _resolve_tool("node")
DENO_BIN = _resolve_tool("deno")


def _existing_tool_path(path_value: str) -> str:
    value = str(path_value or "").strip()
    if not value or "/" not in value:
        return ""
    return value if Path(value).exists() else ""


def _yt_dlp_js_runtime_args() -> list[str]:
    runtimes: list[str] = []
    deno_path = _existing_tool_path(DENO_BIN)
    node_path = _existing_tool_path(NODE_BIN)
    if deno_path:
        runtimes.append(f"deno:{deno_path}")
    if node_path:
        runtimes.append(f"node:{node_path}")
    if not runtimes:
        return []
    return ["--js-runtimes", ",".join(runtimes)]


def _subprocess_env() -> dict:
    env = os.environ.copy()
    extra_dirs = []
    for tool in (YT_DLP_BIN, FFMPEG_BIN, NODE_BIN, DENO_BIN):
        value = str(tool or "").strip()
        if "/" in value:
            extra_dirs.append(str(Path(value).parent))
    extra_dirs.extend(["/opt/homebrew/bin", "/usr/local/bin"])
    existing_path = env.get("PATH", "")
    merged_dirs = []
    for directory in extra_dirs + existing_path.split(os.pathsep):
        if directory and directory not in merged_dirs:
            merged_dirs.append(directory)
    env["PATH"] = os.pathsep.join(merged_dirs)
    return env


def _ytdlp_network_args() -> list[str]:
    socket_timeout = os.environ.get("VIDAUDIT_YTDLP_SOCKET_TIMEOUT", "20").strip() or "20"
    retries = os.environ.get("VIDAUDIT_YTDLP_RETRIES", "5").strip() or "5"
    fragment_retries = os.environ.get("VIDAUDIT_YTDLP_FRAGMENT_RETRIES", "5").strip() or "5"
    args = [
        "--force-ipv4",
        "--socket-timeout", socket_timeout,
        "--retries", retries,
        "--fragment-retries", fragment_retries,
        "--retry-sleep", "linear=2::8",
        "--no-check-certificates",
    ]
    user_agent = os.environ.get("VIDAUDIT_YTDLP_USER_AGENT", "").strip()
    if user_agent:
        args.extend(["--user-agent", user_agent])
    return args


def _run_ytdlp(cmd: list[str], *, timeout: int, label: str, attempts: int = 2) -> subprocess.CompletedProcess:
    last_error: Exception | None = None
    attempts = max(1, int(os.environ.get("VIDAUDIT_YTDLP_OUTER_ATTEMPTS", str(attempts)) or attempts))
    for attempt in range(1, attempts + 1):
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=_subprocess_env())
            if result.returncode == 0:
                if attempt > 1:
                    print(f"    ✅ yt-dlp {label} 第{attempt}次重试成功", flush=True)
                return result
            stderr = (result.stderr or result.stdout or "").strip()
            last_error = RuntimeError(stderr[:500] or f"exit {result.returncode}")
            print(f"    ⚠ yt-dlp {label} 失败 (第{attempt}/{attempts}次): {stderr[:240]}", flush=True)
        except subprocess.TimeoutExpired as e:
            last_error = e
            print(f"    ⚠ yt-dlp {label} 超时 ({timeout}s，第{attempt}/{attempts}次)", flush=True)
        except FileNotFoundError as e:
            raise e
        if attempt < attempts:
            sleep_sec = min(4 * attempt + random.random() * 2, 12)
            time.sleep(sleep_sec)
    if isinstance(last_error, subprocess.TimeoutExpired):
        raise TimeoutError(f"yt-dlp {label} 连续超时 ({timeout}s x {attempts})") from last_error
    raise RuntimeError(f"yt-dlp {label} 连续失败: {last_error}")


sys.stdout.reconfigure(line_buffering=True)


# ── 元数据 ────────────────────────────────────────

def fetch_meta(vid: str) -> dict:
    """用 yt-dlp --dump-json 获取视频元数据。"""
    url = f"https://www.youtube.com/watch?v={vid}"
    cmd = [YT_DLP_BIN, *_yt_dlp_js_runtime_args(), *_ytdlp_network_args(), "--dump-json", "--no-download", url]
    try:
        result = _run_ytdlp(cmd, timeout=150, label=f"元数据 {vid}", attempts=3)
    except TimeoutError as e:
        raise RuntimeError(f"yt-dlp 元数据超时: {vid} ({e})") from e
    except FileNotFoundError:
        raise RuntimeError("yt-dlp 未安装，请先 pip install yt-dlp")
    except Exception as e:
        raise RuntimeError(f"yt-dlp 元数据失败: {str(e)[:300]}") from e
    return json.loads(result.stdout)


def write_meta(vid: str, yt_data: dict) -> Path:
    """写入 {vid}.meta.json。"""
    meta = {
        "title": yt_data.get("title") or vid,
        "channel": yt_data.get("channel") or yt_data.get("uploader") or "",
        "duration": yt_data.get("duration") or 0,
        "view_count": yt_data.get("view_count") or 0,
        "like_count": yt_data.get("like_count") or 0,
        "comment_count": yt_data.get("comment_count") or 0,
        "upload_date": yt_data.get("upload_date") or "",
    }
    path = CACHE_DIR / f"{vid}.meta.json"
    # 保留已有字段（如 title_zh）
    if path.exists():
        try:
            existing = json.loads(path.read_text("utf-8"))
            existing.update(meta)
            meta = existing
        except (json.JSONDecodeError, OSError):
            pass
    atomic_write_json(path, meta)
    return path


# ── 字幕下载 ──────────────────────────────────────

def _write_default_subtitle_source(vid: str, *, language: str, source: str, path: Path | None = None) -> None:
    payload = {
        "vid": vid,
        "language": str(language or "").strip(),
        "source": str(source or "").strip(),
        "path": path.name if path else "",
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    atomic_write_json(CACHE_DIR / f"{vid}.default-only.source.json", payload)


def download_subtitles(vid: str, yt_data: dict) -> Path | None:
    """下载英文字幕（优先手动，回退自动），返回 VTT 路径。"""
    url = f"https://www.youtube.com/watch?v={vid}"
    out_path = CACHE_DIR / f"{vid}.default-only"

    subs = yt_data.get("subtitles") or {}
    auto_caps = yt_data.get("automatic_captions") or {}

    if "en" in subs:
        lang_val, src = "en", "--write-subs"
    elif "en" in auto_caps:
        lang_val, src = "en", "--write-auto-subs"
    elif subs:
        lang_val, src = next(iter(subs)), "--write-subs"
    elif auto_caps:
        lang_val, src = next(iter(auto_caps)), "--write-auto-subs"
    else:
        return None

    cmd = [
        YT_DLP_BIN, *_yt_dlp_js_runtime_args(), *_ytdlp_network_args(), "--skip-download",
        src, "--sub-langs", lang_val,
        "--sub-format", "vtt", "--convert-subs", "vtt",
        "-o", str(out_path), url,
    ]
    try:
        _run_ytdlp(cmd, timeout=180, label=f"字幕 {vid}", attempts=2)
    except TimeoutError:
        print(f"    ⚠ 字幕下载连续超时，转入 STT 兜底", flush=True)
    except FileNotFoundError:
        pass
    except Exception as e:
        print(f"    ⚠ 字幕下载失败，转入 STT 兜底: {str(e)[:240]}", flush=True)

    # glob 查找 yt-dlp 实际输出的文件名
    pattern = str(out_path) + ".*.vtt"
    candidates = sorted(_glob.glob(pattern), key=os.path.getmtime, reverse=True)
    if candidates:
        subtitle_path = Path(candidates[0])
        _write_default_subtitle_source(vid, language=lang_val, source=src.replace("--write-", "youtube-"), path=subtitle_path)
        return subtitle_path

    # 回退：直接检查 .vtt
    plain_vtt = Path(str(out_path) + ".vtt")
    if plain_vtt.exists():
        _write_default_subtitle_source(vid, language=lang_val, source=src.replace("--write-", "youtube-"), path=plain_vtt)
        return plain_vtt

    # 已有转换后的 txt
    txt_path = CACHE_DIR / f"{vid}.default-only.txt"
    if txt_path.exists():
        _write_default_subtitle_source(vid, language=lang_val, source="cache", path=txt_path)
        return txt_path

    return None


def vtt_to_timestamped_text(vtt_path: Path) -> str:
    """VTT → [MM:SS] text 格式，去重去标签。"""
    lines = vtt_path.read_text(encoding="utf-8", errors="replace").split("\n")
    result = []
    current_time = None
    seen = set()

    for line in lines:
        line = line.strip()
        # 时间行: 00:00:01.234 --> 00:00:04.567
        m = re.match(r'(\d{2}):(\d{2}):(\d{2})\.\d+\s*-->', line)
        if m:
            h, mi, s = int(m.group(1)), int(m.group(2)), int(m.group(3))
            total_min = h * 60 + mi
            current_time = f"[{total_min:02d}:{s:02d}]"
            continue
        # 跳过非内容行
        if not line or line.startswith(("WEBVTT", "Kind:", "Language:", "NOTE")):
            continue
        if re.match(r'^\d+$', line):
            continue
        # 去 HTML 标签 + VTT 定位标签
        clean = re.sub(r'<[^>]+>', '', line)
        clean = re.sub(r'\{[^}]+\}', '', clean).strip()
        if clean and clean not in seen:
            seen.add(clean)
            result.append(f"{current_time or '[00:00]'} {clean}")

    return "\n".join(result)


# ── STT 兜底（无字幕时自动转写）──────────────────

def _download_audio(vid: str) -> Path | None:
    """用 yt-dlp 下载音频（低码率 MP3，控制在 Groq 25MB 限制内）。"""
    url = f"https://www.youtube.com/watch?v={vid}"
    out_path = CACHE_DIR / f"{vid}.audio.mp3"
    if out_path.exists() and out_path.stat().st_size > 1000:
        return out_path
    cmd = [
        YT_DLP_BIN, *_yt_dlp_js_runtime_args(), *_ytdlp_network_args(), "-x",
        "--audio-format", "mp3",
        "--audio-quality", "5",
        "--postprocessor-args", "ffmpeg:-ac 1 -ar 16000",
        "-o", str(out_path),
        "--no-playlist",
        url,
    ]
    try:
        _run_ytdlp(cmd, timeout=420, label=f"音频 {vid}", attempts=3)
    except TimeoutError:
        print(f"    ⚠ 音频下载连续超时 (420s)", flush=True)
        return None
    except FileNotFoundError:
        print(f"    ⚠ yt-dlp 未安装", flush=True)
        return None
    except Exception as e:
        print(f"    ⚠ 音频下载失败: {str(e)[:240]}", flush=True)
        return None

    if out_path.exists() and out_path.stat().st_size > 1000:
        return out_path

    candidates = sorted(_glob.glob(str(CACHE_DIR / f"{vid}.audio*")), key=os.path.getmtime, reverse=True)
    for c in candidates:
        if os.path.getsize(c) > 1000:
            return Path(c)
    return None


def _prepare_audio_for_stt(audio_path: Path, vid: str) -> Path:
    """Whisper 接口通常限制 25MB；必要时再压缩一版低码率音频。"""
    try:
        size_mb = audio_path.stat().st_size / (1024 * 1024)
    except OSError:
        return audio_path
    if size_mb <= 23:
        return audio_path

    compact_path = CACHE_DIR / f"{vid}.audio.compact.mp3"
    cmd = [
        FFMPEG_BIN,
        "-y",
        "-i",
        str(audio_path),
        "-ac",
        "1",
        "-ar",
        "16000",
        "-b:a",
        "32k",
        str(compact_path),
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=300, env=_subprocess_env())
        if result.returncode == 0 and compact_path.exists() and compact_path.stat().st_size > 1000:
            compact_mb = compact_path.stat().st_size / (1024 * 1024)
            print(f"  🎧 音频已压缩: {size_mb:.1f}MB → {compact_mb:.1f}MB", flush=True)
            return compact_path
        print(f"  ⚠ 音频压缩失败，继续尝试原音频: {(result.stderr or result.stdout)[:200]}", flush=True)
    except Exception as e:
        print(f"  ⚠ 音频压缩异常，继续尝试原音频: {e}", flush=True)
    return audio_path


def _format_timestamp(total_sec: float) -> str:
    total = max(0, int(total_sec or 0))
    mm, ss = total // 60, total % 60
    return f"[{mm:02d}:{ss:02d}]"


def _segments_to_timestamped_with_offset(segments: list[dict], offset_sec: float) -> str:
    lines: list[str] = []
    seen: set[str] = set()
    for seg in segments or []:
        text = str(seg.get("text") or "").strip()
        if not text or text in seen:
            continue
        seen.add(text)
        start = float(seg.get("start") or 0) + offset_sec
        lines.append(f"{_format_timestamp(start)} {text}")
    return "\n".join(lines)


def _split_audio_for_stt(audio_path: Path, vid: str, segment_sec: int = 180) -> list[Path]:
    chunks_dir = CACHE_DIR / f"{vid}.audio_chunks"
    chunks_dir.mkdir(parents=True, exist_ok=True)
    for old in chunks_dir.glob("chunk_*.mp3"):
        try:
            old.unlink()
        except OSError:
            pass
    pattern = chunks_dir / "chunk_%03d.mp3"
    cmd = [
        FFMPEG_BIN,
        "-y",
        "-i",
        str(audio_path),
        "-f",
        "segment",
        "-segment_time",
        str(segment_sec),
        "-ac",
        "1",
        "-ar",
        "16000",
        "-b:a",
        "32k",
        str(pattern),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=600, env=_subprocess_env())
    if result.returncode != 0:
        print(f"  ⚠ 音频切片失败: {(result.stderr or result.stdout)[:300]}", flush=True)
        return []
    return sorted(chunks_dir.glob("chunk_*.mp3"))


def _ensure_valid_stt_result(label: str, result: tuple[str, list[dict]]) -> tuple[str, list[dict]]:
    text, segments = result
    if is_valid_subtitle_text(str(text or ""), min_chars=120, min_timestamp_hits=3):
        return text, segments
    raise RuntimeError(f"{label} STT 返回无效或过短文本（{len(str(text or '').strip())}字）")


def _transcribe_audio_resilient(audio_path: Path, vid: str, transcribe_audio) -> tuple[str, list[dict]]:
    try:
        return _ensure_valid_stt_result(
            "英文",
            transcribe_audio(str(audio_path), language="en", timeout=300, max_retries=1),
        )
    except Exception as first_error:
        print(f"  ⚠ 英文 STT 转写失败，尝试自动语言识别: {first_error}", flush=True)
        try:
            return _ensure_valid_stt_result(
                "自动语言",
                transcribe_audio(str(audio_path), language=None, timeout=300, max_retries=1),
            )
        except Exception as second_error:
            print(f"  ⚠ 整段 STT 仍失败，改用分段转写: {second_error}", flush=True)

    chunks = _split_audio_for_stt(audio_path, vid)
    if not chunks:
        raise RuntimeError("整段 STT 失败，且音频切片失败")

    all_lines: list[str] = []
    all_segments: list[dict] = []
    segment_sec = 180
    for idx, chunk in enumerate(chunks):
        offset = idx * segment_sec
        size_mb = chunk.stat().st_size / (1024 * 1024)
        print(f"  🎤 分段 STT {idx + 1}/{len(chunks)}: {size_mb:.1f}MB", flush=True)
        try:
            chunk_text, chunk_segments = _ensure_valid_stt_result(
                f"分段英文 {idx + 1}",
                transcribe_audio(str(chunk), language="en", timeout=360, max_retries=1),
            )
        except Exception as chunk_first_error:
            print(f"  ⚠ 分段英文识别失败，尝试自动语言: {chunk_first_error}", flush=True)
            chunk_text, chunk_segments = _ensure_valid_stt_result(
                f"分段自动语言 {idx + 1}",
                transcribe_audio(str(chunk), language=None, timeout=360, max_retries=1),
            )

        shifted = []
        for seg in chunk_segments or []:
            shifted_seg = dict(seg)
            shifted_seg["start"] = float(shifted_seg.get("start") or 0) + offset
            shifted_seg["end"] = float(shifted_seg.get("end") or 0) + offset
            shifted.append(shifted_seg)
        all_segments.extend(shifted)

        shifted_text = _segments_to_timestamped_with_offset(chunk_segments, offset)
        if not shifted_text.strip() and chunk_text.strip():
            shifted_text = f"{_format_timestamp(offset)} {chunk_text.strip()}"
        if shifted_text.strip():
            all_lines.append(shifted_text.strip())

    return "\n".join(all_lines), all_segments


def _stt_fallback(vid: str) -> Path | None:
    """无字幕时的兜底：下载音频 → STT 转写 → 写入字幕文件。"""
    try:
        from lib.whisper_stt import is_stt_available, transcribe_audio
    except ImportError:
        sys.path.insert(0, str(BASE_DIR))
        from lib.whisper_stt import is_stt_available, transcribe_audio

    if not is_stt_available():
        print(f"  ⚠ STT 未配置（缺少 WHISPER_API_KEY），跳过语音转写", flush=True)
        return None

    print(f"  🎤 下载音频用于 STT...", flush=True)
    audio_path = _download_audio(vid)
    if not audio_path:
        print(f"  ⚠ 音频下载失败，无法进行 STT", flush=True)
        return None

    audio_path = _prepare_audio_for_stt(audio_path, vid)
    size_mb = audio_path.stat().st_size / (1024 * 1024)
    print(f"  🎤 音频: {size_mb:.1f}MB → 调用 STT 转写...", flush=True)

    try:
        text, segments = _transcribe_audio_resilient(audio_path, vid, transcribe_audio)
    except Exception as e:
        print(f"  ⚠ STT 转写失败: {e}", flush=True)
        return None

    if not is_valid_subtitle_text(text, min_chars=120, min_timestamp_hits=3):
        print(f"  ⚠ STT 转写结果无效或过短（{len(str(text or '').strip())}字），跳过", flush=True)
        return None

    sub_path = CACHE_DIR / f"{vid}.default-only.txt"
    sub_path.write_text(text, encoding="utf-8")

    asr_meta_path = CACHE_DIR / f"{vid}.asr.json"
    atomic_write_json(asr_meta_path, {
        "vid": vid, "source": "groq-whisper",
        "segments_count": len(segments),
        "text_length": len(text),
        "audio_file": audio_path.name,
    })
    _write_default_subtitle_source(vid, language="en", source="stt", path=sub_path)

    print(f"  ✅ STT 转写完成: {len(text)}字 → {sub_path.name}", flush=True)
    return sub_path


# ── 热力图 ────────────────────────────────────────

def fetch_heatmap(vid: str, yt_data: dict) -> list | None:
    """从 yt-dlp 元数据提取热力图数据（heatmap）。"""
    heatmap = yt_data.get("heatmap")
    if heatmap and isinstance(heatmap, list) and len(heatmap) > 0:
        return heatmap
    return None


def write_heatmap(vid: str, heatmap: list) -> Path:
    """保存热力图数据到 .heatmap.json 并合并到 meta.json。"""
    path = CACHE_DIR / f"{vid}.heatmap.json"
    atomic_write_json(path, {"vid": vid, "points": heatmap})
    # 同步写入 meta.json
    meta_path = CACHE_DIR / f"{vid}.meta.json"
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text("utf-8"))
            meta["heatmap"] = heatmap
            atomic_write_json(meta_path, meta)
        except (json.JSONDecodeError, OSError):
            pass
    return path


# ── 入库主逻辑 ────────────────────────────────────

def ingest_one(url_or_vid: str) -> dict:
    """处理单个视频，返回结果 dict。"""
    vid = extract_vid(url_or_vid, strict=True)
    start = time.time()

    # 缓存命中：meta + 字幕都在；异常短/占位字幕不算缓存命中。
    meta_path = CACHE_DIR / f"{vid}.meta.json"
    sub_path = CACHE_DIR / f"{vid}.default-only.txt"
    if meta_path.exists() and sub_path.exists():
        if is_valid_subtitle_file(sub_path, min_chars=80, min_timestamp_hits=3):
            try:
                meta = json.loads(meta_path.read_text("utf-8"))
            except (json.JSONDecodeError, OSError):
                meta = {"title": vid}
            return {
                "vid": vid, "title": meta.get("title", vid),
                "status": "cached", "elapsed": time.time() - start,
                "sub_path": str(sub_path), "meta_path": str(meta_path),
            }
        print(f"  ⚠ 缓存字幕无效或过短，将重新入库: {sub_path.name}", flush=True)
        try:
            sub_path.unlink()
        except OSError:
            pass

    # 获取元数据
    print(f"  📡 获取元数据: {vid}...", flush=True)
    yt_data = fetch_meta(vid)
    title = yt_data.get("title") or vid
    print(f"  📺 {title}", flush=True)

    # 写入 meta
    mp = write_meta(vid, yt_data)

    # 写入 title 文件
    title_path = CACHE_DIR / f"{vid}.title"
    title_path.write_text(title, encoding="utf-8")

    # 热力图
    heatmap = fetch_heatmap(vid, yt_data)
    if heatmap:
        hp = write_heatmap(vid, heatmap)
        print(f"  📈 热力图: {len(heatmap)} 点 → {hp.name}", flush=True)

    # 下载字幕
    print(f"  📝 下载字幕...", flush=True)
    vtt_path = download_subtitles(vid, yt_data)
    sub_source = "youtube"

    if vtt_path and vtt_path.suffix == ".vtt":
        text = vtt_to_timestamped_text(vtt_path)
        if is_valid_subtitle_text(text, min_chars=80, min_timestamp_hits=3):
            sub_path = CACHE_DIR / f"{vid}.default-only.txt"
            sub_path.write_text(text, encoding="utf-8")
            print(f"  ✅ 字幕: {len(text)}字 → {sub_path.name}", flush=True)
        else:
            sub_path = None
            print(f"  ⚠ 下载字幕无效或过短（{len(text)}字），尝试 STT 语音转写...", flush=True)
            sub_path = _stt_fallback(vid)
            if sub_path:
                sub_source = "stt"
    elif vtt_path and vtt_path.exists():
        if is_valid_subtitle_file(vtt_path, min_chars=80, min_timestamp_hits=3):
            sub_path = vtt_path
            print(f"  ✅ 字幕: {sub_path.name}", flush=True)
        else:
            sub_path = None
            print(f"  ⚠ 现有字幕无效或过短，尝试 STT 语音转写...", flush=True)
            sub_path = _stt_fallback(vid)
            if sub_path:
                sub_source = "stt"
    else:
        sub_path = None
        print(f"  ⚠ 未找到字幕，尝试 STT 语音转写...", flush=True)
        sub_path = _stt_fallback(vid)
        if sub_path:
            sub_source = "stt"

    return {
        "vid": vid, "title": title,
        "status": "ok" if sub_path else "no_subs",
        "sub_source": sub_source if sub_path else None,
        "elapsed": time.time() - start,
        "sub_path": str(sub_path) if sub_path else None,
        "meta_path": str(mp),
    }


# ── CLI ───────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="YouTube 视频入库：下载字幕 + 元数据 + 热力图")
    parser.add_argument("urls", nargs="*", help="YouTube URL 或视频 ID")
    parser.add_argument("--stdin", action="store_true", help="从 stdin 逐行读取 URL")
    parser.add_argument("--file", type=str, help="从文件读取 URL 列表（每行一个）")
    args = parser.parse_args()

    urls = list(args.urls)
    if args.file:
        fp = Path(args.file)
        if fp.exists():
            for line in fp.read_text("utf-8").splitlines():
                line = line.strip()
                if line and not line.startswith("#"):
                    urls.append(line)
    if args.stdin:
        for line in sys.stdin:
            line = line.strip()
            if line and not line.startswith("#"):
                urls.append(line)

    if not urls:
        parser.print_help()
        print("\n示例:")
        print("  python3 ingest.py https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        print("  python3 ingest.py vid1 vid2 vid3")
        print("  python3 ingest.py --file urls.txt")
        sys.exit(1)

    print(f"🚀 入库 {len(urls)} 个视频", flush=True)
    results = []
    for u in urls:
        try:
            print(f"\n{'─'*50}", flush=True)
            r = ingest_one(u)
            results.append(r)
            print(f"  → {r['status']} ({r['elapsed']:.1f}s)", flush=True)
        except Exception as e:
            print(f"  ❌ {u}: {e}", flush=True)

    ok = [r for r in results if r["status"] in ("ok", "cached")]
    print(f"\n{'═'*50}", flush=True)
    print(f"📊 {len(ok)}/{len(urls)} 成功", flush=True)
    for r in ok:
        print(f"  {r['vid']} — {r['title'][:50]}", flush=True)


if __name__ == "__main__":
    main()
