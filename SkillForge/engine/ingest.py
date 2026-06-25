"""视频下载与数据采集——负责从 YouTube 链接拓字幕、元数据、封面。
也能处理本地视频文件（提取音频转文字）。
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

SKILLFORGE_ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = SKILLFORGE_ROOT / "cache"
CACHE_DIR.mkdir(parents=True, exist_ok=True)
_ENV_CACHE: dict[str, str] | None = None


def _load_env_file() -> dict[str, str]:
    global _ENV_CACHE
    if _ENV_CACHE is not None:
        return _ENV_CACHE

    data: dict[str, str] = {}
    env_path = SKILLFORGE_ROOT / ".env"
    if env_path.exists():
        for raw in env_path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            data[key.strip()] = value.strip()
    _ENV_CACHE = data
    return data


def _cfg(name: str) -> str:
    return (os.environ.get(name) or _load_env_file().get(name) or "").strip()


def _yt_dlp_base_cmd() -> list[str]:
    """统一拼 yt-dlp 参数，方便后面挂 cookies。"""
    cmd = ["yt-dlp"]
    cookie_file = _cfg("YTDLP_COOKIE_FILE")
    cookies_from_browser = _cfg("YTDLP_COOKIES_FROM_BROWSER")
    user_agent = _cfg("YTDLP_USER_AGENT")

    if cookie_file:
        cmd.extend(["--cookies", cookie_file])
    elif cookies_from_browser:
        cmd.extend(["--cookies-from-browser", cookies_from_browser])

    if user_agent:
        cmd.extend(["--user-agent", user_agent])

    return cmd


def extract_vid(url_or_id: str) -> str:
    """从 YouTube URL 或纯 vid 中提取视频 ID。"""
    text = url_or_id.strip()
    m = re.search(r'(?:v=|youtu\.be/|shorts/)([\w-]{11})', text)
    if m:
        return m.group(1)
    if re.match(r'^[\w-]{11}$', text):
        return text
    return text


def fetch_meta(vid: str) -> dict:
    """用 yt-dlp 获取视频元数据。"""
    url = f"https://www.youtube.com/watch?v={vid}"
    try:
        result = subprocess.run(
            [*_yt_dlp_base_cmd(), "--dump-json", "--no-download", url],
            capture_output=True, text=True, timeout=90,
        )
    except FileNotFoundError:
        raise RuntimeError("需要先安装 yt-dlp: pip install yt-dlp")
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"yt-dlp 超时 (90s): {vid}")
    if result.returncode != 0:
        stderr = (result.stderr or "")[:1200]
        stderr_lower = stderr.lower()
        if "not a bot" in stderr_lower or "cookies-from-browser" in stderr_lower:
            raise RuntimeError(
                "YouTube 现在拦了匿名抓取。请在 SkillForge/.env 里补一个可用设置："
                "YTDLP_COOKIES_FROM_BROWSER=chrome（或 safari），"
                "也可以用 YTDLP_COOKIE_FILE=/你的/cookies.txt。"
            )
        raise RuntimeError(f"yt-dlp 失败: {stderr}")
    return json.loads(result.stdout)


def download_subtitles(vid: str, yt_data: dict) -> Path | None:
    """下载字幕文件，返回字幕路径。"""
    url = f"https://www.youtube.com/watch?v={vid}"
    out_path = CACHE_DIR / f"{vid}.subs"

    subs = yt_data.get("subtitles") or {}
    auto_caps = yt_data.get("automatic_captions") or {}

    # 优先手动字幕，其次自动字幕
    for lang in ["en", "en-US", "en-GB"]:
        if lang in subs:
            cmd = [*_yt_dlp_base_cmd(), "--write-subs", "--sub-lang", lang,
                   "--sub-format", "vtt", "--skip-download",
                   "-o", str(out_path), url]
            subprocess.run(cmd, capture_output=True, timeout=60)
            vtt = CACHE_DIR / f"{vid}.subs.{lang}.vtt"
            if vtt.exists():
                return _vtt_to_txt(vtt, vid)

    for lang in ["en", "en-orig", "en-US"]:
        if lang in auto_caps:
            cmd = [*_yt_dlp_base_cmd(), "--write-auto-subs", "--sub-lang", lang,
                   "--sub-format", "vtt", "--skip-download",
                   "-o", str(out_path), url]
            subprocess.run(cmd, capture_output=True, timeout=60)
            vtt = CACHE_DIR / f"{vid}.subs.{lang}.vtt"
            if vtt.exists():
                return _vtt_to_txt(vtt, vid)

    return None


def _vtt_to_txt(vtt_path: Path, vid: str) -> Path:
    """简化 VTT 字幕为纯文本（带时间戳）。"""
    lines = []
    ts_pattern = re.compile(r'(\d{2}:\d{2}:\d{2})\.\d+')
    prev_text = ""
    for line in vtt_path.read_text("utf-8", errors="replace").splitlines():
        line = line.strip()
        if "-->" in line:
            m = ts_pattern.match(line)
            if m:
                h, mi, s = m.group(1).split(":")
                if int(h) == 0:
                    ts = f"[{int(mi)}:{s}]"
                else:
                    ts = f"[{h}:{mi}:{s}]"
                lines.append(f"\n{ts} ")
        elif line and not line.startswith("WEBVTT") and not line[0].isdigit():
            clean = re.sub(r'<[^>]+>', '', line)
            if clean and clean != prev_text:
                lines.append(clean)
                prev_text = clean
    txt_path = CACHE_DIR / f"{vid}.en.txt"
    txt_path.write_text(" ".join(lines).strip(), "utf-8")
    return txt_path


def download_thumbnail(vid: str, yt_data: dict) -> Path | None:
    """下载视频封面图片。"""
    thumb_url = yt_data.get("thumbnail") or ""
    if not thumb_url:
        thumbs = yt_data.get("thumbnails") or []
        if thumbs:
            thumb_url = thumbs[-1].get("url", "")
    if not thumb_url:
        return None

    ext = "jpg"
    out_path = CACHE_DIR / f"{vid}.thumb.{ext}"
    try:
        import urllib.request
        urllib.request.urlretrieve(thumb_url, str(out_path))
        return out_path
    except Exception:
        return None


def save_meta(vid: str, yt_data: dict) -> Path:
    """保存视频元数据到本地 JSON 文件。"""
    meta = {
        "vid": vid,
        "title": yt_data.get("title", vid),
        "channel": yt_data.get("channel") or yt_data.get("uploader", ""),
        "channel_id": yt_data.get("channel_id", ""),
        "duration": yt_data.get("duration", 0),
        "view_count": yt_data.get("view_count", 0),
        "like_count": yt_data.get("like_count", 0),
        "comment_count": yt_data.get("comment_count", 0),
        "upload_date": yt_data.get("upload_date", ""),
        "description": (yt_data.get("description") or "")[:500],
        "tags": (yt_data.get("tags") or [])[:20],
    }
    path = CACHE_DIR / f"{vid}.meta.json"
    path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), "utf-8")
    return path


def ingest_youtube(url_or_id: str) -> dict:
    """一键采集 YouTube 视频的所有数据。

    返回: {
        "vid": str,
        "meta": dict,
        "subtitles_path": Path | None,
        "thumbnail_path": Path | None,
        "meta_path": Path,
    }
    """
    vid = extract_vid(url_or_id)
    print(f"  → 采集视频数据: {vid}")

    yt_data = fetch_meta(vid)
    meta_path = save_meta(vid, yt_data)
    meta = json.loads(meta_path.read_text("utf-8"))

    print(f"    标题: {meta.get('title', '')}")
    print(f"    频道: {meta.get('channel', '')}")

    subs_path = download_subtitles(vid, yt_data)
    if subs_path:
        print(f"    字幕: ✓")
    else:
        print(f"    字幕: ✗ (未找到)")

    thumb_path = download_thumbnail(vid, yt_data)
    if thumb_path:
        print(f"    封面: ✓")

    return {
        "vid": vid,
        "meta": meta,
        "subtitles_path": subs_path,
        "thumbnail_path": thumb_path,
        "meta_path": meta_path,
    }


def find_local_sidecar_text(video_path: str) -> Path | None:
    """找视频旁边是否已经有同名脚本/字幕。"""
    video = Path(video_path)
    candidates = [
        video.with_suffix(".txt"),
        video.with_suffix(".md"),
        video.with_suffix(".srt"),
        video.with_suffix(".vtt"),
        video.with_suffix(".en.txt"),
    ]
    for candidate in candidates:
        if candidate.exists() and candidate.is_file() and candidate.stat().st_size > 0:
            return candidate
    return None


def extract_local_video_audio(video_path: str) -> Path | None:
    """从本地视频文件提取音频（用于后续语音转文字）。"""
    video = Path(video_path)
    if not video.exists():
        return None
    audio_path = CACHE_DIR / f"{video.stem}.audio.wav"
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(video), "-vn", "-acodec", "pcm_s16le",
             "-ar", "16000", "-ac", "1", str(audio_path)],
            capture_output=True, timeout=300,
        )
        if audio_path.exists():
            return audio_path
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass
    return None


def extract_local_video_frame(video_path: str, at_second: float = 1.0) -> Path | None:
    """从本地视频里截一张图，给封面/画面分析用。"""
    video = Path(video_path)
    if not video.exists():
        return None
    frame_path = CACHE_DIR / f"{video.stem}.frame.jpg"
    try:
        subprocess.run(
            [
                "ffmpeg", "-y",
                "-ss", str(max(0.0, at_second)),
                "-i", str(video),
                "-frames:v", "1",
                "-q:v", "2",
                str(frame_path),
            ],
            capture_output=True,
            timeout=120,
        )
        if frame_path.exists() and frame_path.stat().st_size > 0:
            return frame_path
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass
    return None
