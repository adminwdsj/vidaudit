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

import argparse, glob as _glob, json, os, re, subprocess, sys, time
from pathlib import Path
from tempfile import NamedTemporaryFile

BASE_DIR = Path(__file__).resolve().parent
CACHE_DIR = BASE_DIR / "docs" / ".sub_cache"
CACHE_DIR.mkdir(parents=True, exist_ok=True)

sys.stdout.reconfigure(line_buffering=True)


# ── 工具 ──────────────────────────────────────────

def _atomic_write_json(path: Path, data: dict) -> None:
    """原子写入 JSON，避免并发写坏文件。"""
    tmp = NamedTemporaryFile(
        mode="w", suffix=".tmp", dir=path.parent,
        delete=False, encoding="utf-8",
    )
    try:
        json.dump(data, tmp, ensure_ascii=False, indent=2)
        tmp.close()
        Path(tmp.name).replace(path)
    except BaseException:
        tmp.close()
        Path(tmp.name).unlink(missing_ok=True)
        raise


# ── 提取 vid ──────────────────────────────────────

def extract_vid(url_or_vid: str) -> str:
    """从 URL 或纯 vid 提取 video ID。"""
    s = url_or_vid.strip()
    if re.match(r'^[-\w]{11}$', s):
        return s
    # 覆盖: v=, youtu.be/, /shorts/, /embed/, /v/, /live/
    m = re.search(r'(?:v=|youtu\.be/|/shorts/|/embed/|/v/|/live/)([-\w]{11})', s)
    if m:
        return m.group(1)
    raise ValueError(f"无法从 '{s}' 提取视频 ID")


# ── 元数据 ────────────────────────────────────────

def fetch_meta(vid: str) -> dict:
    """用 yt-dlp --dump-json 获取视频元数据。"""
    url = f"https://www.youtube.com/watch?v={vid}"
    try:
        result = subprocess.run(
            ["yt-dlp", "--dump-json", "--no-download", url],
            capture_output=True, text=True, timeout=90,
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"yt-dlp 超时 (90s): {vid}")
    except FileNotFoundError:
        raise RuntimeError("yt-dlp 未安装，请先 pip install yt-dlp")
    if result.returncode != 0:
        raise RuntimeError(f"yt-dlp 失败: {result.stderr[:300]}")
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
    _atomic_write_json(path, meta)
    return path


# ── 字幕下载 ──────────────────────────────────────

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
        "yt-dlp", "--skip-download",
        src, "--sub-langs", lang_val,
        "--sub-format", "vtt", "--convert-subs", "vtt",
        "-o", str(out_path), url,
    ]
    try:
        subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        print(f"    ⚠ 字幕下载超时 (120s)", flush=True)
    except FileNotFoundError:
        pass

    # glob 查找 yt-dlp 实际输出的文件名
    pattern = str(out_path) + ".*.vtt"
    candidates = sorted(_glob.glob(pattern), key=os.path.getmtime, reverse=True)
    if candidates:
        return Path(candidates[0])

    # 回退：直接检查 .vtt
    plain_vtt = Path(str(out_path) + ".vtt")
    if plain_vtt.exists():
        return plain_vtt

    # 已有转换后的 txt
    txt_path = CACHE_DIR / f"{vid}.default-only.txt"
    if txt_path.exists():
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
        "yt-dlp", "-x",
        "--audio-format", "mp3",
        "--audio-quality", "5",
        "--postprocessor-args", "ffmpeg:-ac 1 -ar 16000",
        "-o", str(out_path),
        "--no-playlist",
        url,
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        if result.returncode != 0:
            print(f"    ⚠ 音频下载失败: {result.stderr[:200]}", flush=True)
            return None
    except subprocess.TimeoutExpired:
        print(f"    ⚠ 音频下载超时 (300s)", flush=True)
        return None
    except FileNotFoundError:
        print(f"    ⚠ yt-dlp 未安装", flush=True)
        return None

    if out_path.exists() and out_path.stat().st_size > 1000:
        return out_path

    candidates = sorted(_glob.glob(str(CACHE_DIR / f"{vid}.audio*")), key=os.path.getmtime, reverse=True)
    for c in candidates:
        if os.path.getsize(c) > 1000:
            return Path(c)
    return None


def _stt_fallback(vid: str) -> Path | None:
    """无字幕时的兜底：下载音频 → STT 转写 → 写入字幕文件。"""
    try:
        from lib.whisper_stt import is_stt_available, transcribe_audio
    except ImportError:
        sys.path.insert(0, str(BASE_DIR))
        from lib.whisper_stt import is_stt_available, transcribe_audio

    if not is_stt_available():
        print(f"  ⚠ STT 未配置（缺少 GROQ_API_KEYS），跳过语音转写", flush=True)
        return None

    print(f"  🎤 下载音频用于 STT...", flush=True)
    audio_path = _download_audio(vid)
    if not audio_path:
        print(f"  ⚠ 音频下载失败，无法进行 STT", flush=True)
        return None

    size_mb = audio_path.stat().st_size / (1024 * 1024)
    print(f"  🎤 音频: {size_mb:.1f}MB → 调用 Groq Whisper 转写...", flush=True)

    try:
        text, segments = transcribe_audio(str(audio_path), language="en")
    except Exception as e:
        print(f"  ⚠ STT 转写失败: {e}", flush=True)
        return None

    if not text or len(text.strip()) < 20:
        print(f"  ⚠ STT 转写结果太短或为空，跳过", flush=True)
        return None

    sub_path = CACHE_DIR / f"{vid}.default-only.txt"
    sub_path.write_text(text, encoding="utf-8")

    asr_meta_path = CACHE_DIR / f"{vid}.asr.json"
    _atomic_write_json(asr_meta_path, {
        "vid": vid, "source": "groq-whisper",
        "segments_count": len(segments),
        "text_length": len(text),
        "audio_file": audio_path.name,
    })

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
    _atomic_write_json(path, {"vid": vid, "points": heatmap})
    # 同步写入 meta.json
    meta_path = CACHE_DIR / f"{vid}.meta.json"
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text("utf-8"))
            meta["heatmap"] = heatmap
            _atomic_write_json(meta_path, meta)
        except (json.JSONDecodeError, OSError):
            pass
    return path


# ── 入库主逻辑 ────────────────────────────────────

def ingest_one(url_or_vid: str) -> dict:
    """处理单个视频，返回结果 dict。"""
    vid = extract_vid(url_or_vid)
    start = time.time()

    # 缓存命中：meta + 字幕都在
    meta_path = CACHE_DIR / f"{vid}.meta.json"
    sub_path = CACHE_DIR / f"{vid}.default-only.txt"
    if meta_path.exists() and sub_path.exists():
        try:
            meta = json.loads(meta_path.read_text("utf-8"))
        except (json.JSONDecodeError, OSError):
            meta = {"title": vid}
        return {
            "vid": vid, "title": meta.get("title", vid),
            "status": "cached", "elapsed": time.time() - start,
            "sub_path": str(sub_path), "meta_path": str(meta_path),
        }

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
        sub_path = CACHE_DIR / f"{vid}.default-only.txt"
        sub_path.write_text(text, encoding="utf-8")
        print(f"  ✅ 字幕: {len(text)}字 → {sub_path.name}", flush=True)
    elif vtt_path and vtt_path.exists():
        sub_path = vtt_path
        print(f"  ✅ 字幕: {sub_path.name}", flush=True)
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
