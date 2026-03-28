#!/usr/bin/env python3
"""YouTube 字幕抓取脚本（默认字幕优先 + 轻量回退）

策略：
A. YouTube API 识别默认语言（defaultAudioLanguage/defaultLanguage）
B. 若 A 失败，yt-dlp 识别默认字幕语言
C. youtube-transcript-api 按默认语言抓取
D. 若 C 失败，yt-dlp 按默认语言抓取 vtt

说明：
- 不再注入 zh-Hans/zh-Hant 固定候选，不主动抓中文字幕轨道。
- 不再启用 --sub-langs all 终极兜底，避免拿到非默认语言字幕。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from importlib import metadata
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

from youtube_transcript_api import YouTubeTranscriptApi

SCRIPT_DIR = Path(__file__).resolve().parent
YTA_SCRIPT = SCRIPT_DIR / "fetch_transcript_yta.py"
BROWSER_SCRIPT = SCRIPT_DIR / "fetch_transcript_browser.py"

SCRIPT_PATH = Path(__file__).resolve()
PROJECT_ROOT = SCRIPT_PATH.parents[3]
ENV_PATH = PROJECT_ROOT / "audit-api-rust" / ".env"


def read_json(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def get_pkg_version(name: str) -> str:
    try:
        return metadata.version(name)
    except Exception:
        return ""


def maybe_update_package(name: str, ttl_hours: int = 72, enabled: bool = False) -> tuple[str, str]:
    """尝试低频更新指定包，返回(当前版本, 结果标记)。

    结果标记: skipped/updated/failed/disabled
    """
    if not enabled:
        return get_pkg_version(name), "disabled"

    cache_dir = SCRIPT_DIR / ".cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    stamp_path = cache_dir / f"update-{name}.json"
    now = int(time.time())

    stamp = read_json(stamp_path)
    last = int(stamp.get("ts") or 0)
    if now - last < ttl_hours * 3600:
        return get_pkg_version(name), "skipped"

    cmd = [sys.executable, "-m", "pip", "install", "--upgrade", name]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        stamp["ts"] = now
        stamp["status"] = "failed"
        stamp["stderr"] = (proc.stderr or proc.stdout or "").strip()
        write_json(stamp_path, stamp)
        return get_pkg_version(name), "failed"

    stamp["ts"] = now
    stamp["status"] = "updated"
    write_json(stamp_path, stamp)
    return get_pkg_version(name), "updated"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Fetch transcript from YouTube video")
    parser.add_argument("video", help="YouTube URL or video ID")
    parser.add_argument(
        "--mode",
        default="auto",
        choices=["auto", "api", "ytdlp"],
        help="auto=按 prefer 顺序尝试, api=仅API, ytdlp=仅yt-dlp",
    )
    parser.add_argument("--timestamps", action="store_true", help="输出 [MM:SS] 时间戳")
    parser.add_argument(
        "--lang",
        default="",
        help="额外语言候选，逗号分隔，例如: en,zh-Hans,zh-Hant",
    )
    parser.add_argument(
        "--cookies-browser",
        default="auto",
        help=(
            "yt-dlp cookies 来源；支持 auto 或逗号分隔候选，"
            "如: chrome:Default,chrome:Profile 1,safari,none"
        ),
    )
    parser.add_argument(
        "--proxy",
        default="",
        help="可选：代理地址（如 http://user:pass@host:port）",
    )
    parser.add_argument(
        "--prefer",
        default="ytdlp",
        choices=["ytdlp", "api"],
        help="auto 模式优先顺序：ytdlp 或 api",
    )
    parser.add_argument("--output", default="", help="输出文件路径")
    parser.add_argument("--meta-output", default="", help="可选：写入抓取元数据 JSON 文件")
    parser.add_argument(
        "--browser",
        action="store_true",
        help="优先使用浏览器接口抓取字幕",
    )
    parser.add_argument(
        "--profile-path",
        default="",
        help="浏览器 Profile 路径（用于浏览器接口抓取）",
    )
    parser.add_argument(
        "--auto-update",
        action="store_true",
        help="启动时自动检测并更新 youtube-transcript-api（低频）",
    )
    parser.add_argument(
        "--auto-update-ttl",
        type=int,
        default=72,
        help="自动更新冷却时间（小时）",
    )
    parser.add_argument(
        "--youtube-api-key",
        default="",
        help="可选：YouTube Data API Key（用于默认语言识别回退）",
    )
    return parser.parse_args()


def load_env_key(name: str) -> str:
    """从 audit-api-rust/.env 读取键值（不覆盖系统环境变量）。"""
    if not ENV_PATH.exists():
        return ""
    try:
        for raw in ENV_PATH.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() == name:
                return v.strip()
    except Exception:
        return ""
    return ""


def to_video_id(raw: str) -> str:
    raw = raw.strip()
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", raw):
        return raw

    parsed = urlparse(raw)
    host = parsed.netloc.lower()
    path = parsed.path

    if "youtu.be" in host:
        vid = path.strip("/")
        if re.fullmatch(r"[A-Za-z0-9_-]{11}", vid):
            return vid

    if "youtube.com" in host:
        if path == "/watch":
            vid = (parse_qs(parsed.query).get("v") or [""])[0]
            if re.fullmatch(r"[A-Za-z0-9_-]{11}", vid):
                return vid
        if path.startswith("/embed/"):
            vid = path.split("/embed/")[-1].split("/")[0]
            if re.fullmatch(r"[A-Za-z0-9_-]{11}", vid):
                return vid

    raise ValueError("无法解析视频ID，请输入标准YouTube链接或11位视频ID")


def parse_langs(raw: str) -> list[str]:
    if raw.strip():
        langs = [x.strip() for x in raw.split(",") if x.strip()]
    else:
        langs = []

    # 去重并保序
    seen: set[str] = set()
    out: list[str] = []
    for lang in langs:
        if lang not in seen:
            seen.add(lang)
            out.append(lang)
    return out


def stable_dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if not item or item in seen:
            continue
        seen.add(item)
        out.append(item)
    return out


def language_variants(lang: str) -> list[str]:
    if not lang:
        return []
    out = [lang]
    short = lang.split("-")[0]
    if short and short != lang:
        out.append(short)
    return stable_dedupe(out)


def combine_lang_priority(default_lang: str, extras: list[str]) -> list[str]:
    """只围绕默认字幕语言构建抓取优先级。

    不注入 zh-Hans/zh-Hant 等固定列表，避免误抓中文字幕轨道。
    """
    base: list[str] = []
    if default_lang:
        base.extend(language_variants(default_lang))

    for lang in extras:
        base.extend(language_variants(lang))

    return stable_dedupe(base)


def format_ts(seconds: float) -> str:
    total = int(seconds)
    h = total // 3600
    m = (total % 3600) // 60
    s = total % 60
    if h > 0:
        return f"[{h:02d}:{m:02d}:{s:02d}]"
    return f"[{m:02d}:{s:02d}]"


def render_from_api(segments, timestamps: bool) -> str:
    lines: list[str] = []
    last_text = ""
    for seg in segments:
        text = (seg.text or "").replace("\n", " ").strip()
        if not text:
            continue
        # 自动字幕常见连续重复，按文本去重
        if text == last_text:
            continue
        last_text = text

        if timestamps:
            lines.append(f"{format_ts(seg.start)} {text}")
        else:
            lines.append(text)

    return "\n".join(lines).strip() + "\n"


def normalize_cookie_target(raw: str) -> str:
    s = (raw or "").strip()
    if not s:
        return ""
    low = s.lower()
    if low in {"none", "off", "false", "no"}:
        return "none"
    if low == "auto":
        return "auto"
    return s


def parse_cookie_targets(raw: str) -> list[str]:
    """解析 cookies 候选链。

    - auto: 使用内置候选链
    - 逗号分隔: 按用户给定顺序尝试
    """
    value = normalize_cookie_target(raw)
    if value == "auto" or not value:
        # 优先 chrome 常见 profile，再 safari/firefox，最后 none。
        return [
            "chrome:Default",
            "chrome:Profile 1",
            "chrome",
            "safari",
            "firefox",
            "none",
        ]

    out: list[str] = []
    for item in raw.split(","):
        token = normalize_cookie_target(item)
        if token:
            out.append(token)
    if not out:
        return ["none"]
    if "none" not in out:
        out.append("none")
    return stable_dedupe(out)


def build_cookie_args(cookie_target: str) -> list[str]:
    target = normalize_cookie_target(cookie_target)
    if not target or target == "none":
        return []

    # yt-dlp 格式：--cookies-from-browser BROWSER[:PROFILE]
    return ["--cookies-from-browser", target]


def run_yt_dlp_with_cookie_fallback(base_cmd: list[str], cookies_browser: str, proxy: str = "") -> tuple[int, str, str]:
    """按 cookies 候选链重试，失败最后回退无 cookies。"""
    candidates = parse_cookie_targets(cookies_browser)
    proxy_value = sanitize_proxy(proxy)

    seen: set[tuple[str, ...]] = set()
    last_code = 1
    last_output = ""
    last_mode = "none"

    for target in candidates:
        args = build_cookie_args(target)
        key = tuple(args)
        if key in seen:
            continue
        seen.add(key)

        mode = target if target else "none"
        cmd = base_cmd[:3] + args + base_cmd[3:-1]
        if proxy_value:
            cmd.extend(["--proxy", proxy_value])
        cmd.extend(["--", base_cmd[-1]])
        code, output = run_cmd(cmd)
        if code == 0:
            return code, output, mode

        last_code = code
        last_output = output
        last_mode = mode

    return last_code, last_output, last_mode


def normalize_lang_tag(lang: str) -> str:
    return (lang or "").strip().replace("_", "-")


def sanitize_proxy(raw: str) -> str:
    return (raw or "").strip()


def detect_default_language_ytdlp(video: str, cookies_browser: str, proxy: str = "") -> str:
    """用 yt-dlp 探测默认字幕语言：优先 subtitles，再 fallback automatic_captions。"""
    video_ref = f"https://www.youtube.com/watch?v={to_video_id(video)}"
    base_cmd = [
        sys.executable,
        "-m",
        "yt_dlp",
        "-J",
        "--skip-download",
        video_ref,
    ]
    code, output, mode = run_yt_dlp_with_cookie_fallback(base_cmd, cookies_browser, proxy)
    if code != 0:
        raise RuntimeError(f"yt-dlp 探测默认语言失败(cookies={mode}):\n{output}")

    data = json.loads(output)

    def pick_from_tracks(tracks: dict) -> str:
        # 优先 language 字段带 is_original 的轨道
        for _, entries in tracks.items():
            if not isinstance(entries, list):
                continue
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                if entry.get("is_original"):
                    lang = (entry.get("language") or "").strip()
                    if lang:
                        return lang

        # 再用 language_preference 最高（越大越优先）
        best_lang = ""
        best_score = -10**9
        for key, entries in tracks.items():
            if not isinstance(entries, list):
                continue
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                score = int(entry.get("language_preference") or 0)
                lang = (entry.get("language") or key or "").strip()
                if lang and score > best_score:
                    best_score = score
                    best_lang = lang
        if best_lang:
            return best_lang

        # 最后回退 key
        for key in tracks.keys():
            if key:
                return str(key)
        return ""

    subs = data.get("subtitles") if isinstance(data, dict) else None
    if isinstance(subs, dict) and subs:
        picked = pick_from_tracks(subs)
        if picked:
            return picked

    autos = data.get("automatic_captions") if isinstance(data, dict) else None
    if isinstance(autos, dict) and autos:
        picked = pick_from_tracks(autos)
        if picked:
            return picked

    return ""


def detect_default_language_youtube_api(video_id: str, youtube_api_key: str) -> str:
    """用 YouTube Data API 回退识别默认语言。"""
    api_key = (youtube_api_key or "").strip()
    if not api_key:
        api_key = os.getenv("YOUTUBE_API_KEY", "").strip()
    if not api_key:
        api_key = load_env_key("YOUTUBE_API_KEY")
    if not api_key:
        return ""

    params = urlencode({
        "part": "snippet",
        "id": video_id,
        "key": api_key,
    })
    url = f"https://www.googleapis.com/youtube/v3/videos?{params}"

    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.load(resp)

    items = data.get("items") or []
    if not items:
        return ""

    snippet = (items[0] or {}).get("snippet") or {}
    lang = snippet.get("defaultAudioLanguage") or snippet.get("defaultLanguage") or ""
    return normalize_lang_tag(lang)


def call_yta_subprocess(video: str, langs: list[str], timestamps: bool, proxy: str = "") -> tuple[str, str, list[str], str, str]:
    """调用 YouTubeTranscriptApi 子程序，返回 (text, selected_lang, available_langs, list_error, raw_error)。"""
    if not YTA_SCRIPT.exists():
        return "", "", [], "yta_script_missing", ""

    args = [
        sys.executable,
        str(YTA_SCRIPT),
        video,
        "--json",
    ]
    if langs:
        args.append(f"--lang={','.join(langs)}")
    if timestamps:
        args.append("--timestamps")
    proxy_value = sanitize_proxy(proxy)
    if proxy_value:
        args.append(f"--proxy={proxy_value}")

    proc = subprocess.run(args, capture_output=True, text=True)
    if proc.returncode != 0:
        return "", "", [], "", (proc.stderr or proc.stdout or "").strip()

    try:
        payload = json.loads((proc.stdout or "").strip())
    except Exception:
        return "", "", [], "", (proc.stdout or proc.stderr or "").strip()

    if not payload.get("ok"):
        return "", "", payload.get("available_langs") or [], payload.get("list_error") or "", payload.get("last_error") or payload.get("error") or ""

    # 需要正文时，主进程仍用 fetch_via_api / ytdlp，子程序只提供可用语言清单
    return "", payload.get("selected_lang") or "", payload.get("available_langs") or [], payload.get("list_error") or "", ""


def call_browser_subprocess(
    video: str,
    langs: list[str],
    timestamps: bool,
    cookies_browser: str,
    profile_path: str,
) -> tuple[str, str, list[str], str]:
    """调用浏览器接口子程序，返回 (text, selected_lang, available_langs, error)。"""
    if not BROWSER_SCRIPT.exists():
        return "", "", [], "browser_script_missing"

    args = [
        sys.executable,
        str(BROWSER_SCRIPT),
        video,
        "--json",
    ]
    if langs:
        args.append(f"--lang={','.join(langs)}")
    if timestamps:
        args.append("--timestamps")
    if cookies_browser:
        args.append(f"--cookies-browser={cookies_browser}")
    if profile_path:
        args.append(f"--profile-path={profile_path}")

    proc = subprocess.run(args, capture_output=True, text=True)
    if proc.returncode != 0:
        return "", "", [], (proc.stderr or proc.stdout or "").strip()

    try:
        payload = json.loads((proc.stdout or "").strip())
    except Exception:
        return "", "", [], (proc.stdout or proc.stderr or "").strip()

    if not payload.get("ok"):
        return "", "", payload.get("available_langs") or [], payload.get("error") or "browser_fetch_failed"

    return (
        payload.get("text") or "",
        payload.get("selected_lang") or "",
        payload.get("available_langs") or [],
        "",
    )


def classify_block_reason(detail: str) -> str:
    msg = (detail or "").lower()
    if not msg:
        return "unknown"
    if "sign in to confirm you" in msg or "not a bot" in msg:
        return "bot-check"
    if "cookies are no longer valid" in msg or "provided youtube account cookies" in msg:
        return "invalid-cookies"
    if "there are no subtitles for the requested languages" in msg:
        return "no-default-subtitles"
    if "api_default_lang_not_found" in msg:
        return "api-no-default-subtitles"
    if "requestblocked" in msg or "ipblocked" in msg or "blocking requests from your ip" in msg:
        return "ip-blocked"
    if "handshake operation timed out" in msg or "timed out" in msg:
        return "network-timeout"
    return "unknown"


def detect_default_language(video: str, video_id: str, cookies_browser: str, youtube_api_key: str, proxy: str = "") -> tuple[str, str, str]:
    """默认语言识别：YouTube API 优先，失败再 yt-dlp。"""
    errors: list[str] = []

    try:
        lang = detect_default_language_youtube_api(video_id, youtube_api_key)
        if lang:
            return lang, "youtube-api", ""
        errors.append("youtube-api:empty")
    except Exception as exc:
        errors.append(f"youtube-api:{exc}")

    try:
        lang = normalize_lang_tag(detect_default_language_ytdlp(video, cookies_browser, proxy))
        if lang:
            return lang, "yt-dlp", ""
        errors.append("yt-dlp:empty")
    except Exception as exc:
        errors.append(f"yt-dlp:{exc}")

    return "", "unknown", " | ".join(errors)


def fetch_via_api(video_id: str, langs: list[str], timestamps: bool, proxy: str = "") -> tuple[str, str | None]:
    api = YouTubeTranscriptApi()

    if proxy:
        try:
            api.set_proxies({"http": proxy, "https": proxy})
        except Exception:
            pass

    # 逐语言尝试（默认语言及其变体）
    for lang in langs:
        try:
            segments = api.fetch(video_id, languages=[lang])
            return render_from_api(segments, timestamps), lang
        except Exception:
            continue

    raise RuntimeError("api_default_lang_not_found")


def run_cmd(cmd: list[str]) -> tuple[int, str]:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    merged = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
    return proc.returncode, merged


def read_vtt_to_text(path: Path, timestamps: bool) -> str:
    raw_lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    out: list[str] = []
    current_ts = ""
    last_text = ""

    for line in raw_lines:
        s = line.strip()
        if not s:
            continue
        if s == "WEBVTT" or s.startswith("Kind:") or s.startswith("Language:"):
            continue
        if re.fullmatch(r"\d+", s):
            continue
        if "-->" in s:
            # 读取 cue 起始时间
            start = s.split("-->", 1)[0].strip()
            mmss = re.match(r"(?:(\d+):)?(\d+):(\d+)\.(\d+)", start)
            if mmss:
                h = int(mmss.group(1) or 0)
                m = int(mmss.group(2))
                sec = int(mmss.group(3))
                if h > 0:
                    current_ts = f"[{h:02d}:{m:02d}:{sec:02d}]"
                else:
                    current_ts = f"[{m:02d}:{sec:02d}]"
            continue

        text = re.sub(r"<[^>]+>", "", s)
        text = re.sub(r"\s+", " ", text).strip()
        if not text:
            continue

        # 自动字幕常见连续重复，按文本去重
        if text == last_text:
            continue
        last_text = text

        if timestamps and current_ts:
            out.append(f"{current_ts} {text}")
        else:
            out.append(text)

    return "\n".join(out).strip() + "\n"


def pick_best_vtt(work_dir: Path, video_id: str, langs: list[str]) -> Path | None:
    candidates = sorted(work_dir.glob(f"{video_id}*.vtt"))
    if not candidates:
        return None

    # 语言优先选择
    priority: list[str] = []
    for lang in langs:
        priority.append(f".{lang}.vtt")
        short = lang.split("-")[0]
        priority.append(f".{short}.vtt")

    for suffix in priority:
        for file in candidates:
            if file.name.endswith(suffix):
                return file

    return candidates[0]


def extract_lang_from_vtt_filename(path: Path) -> str:
    name = path.name
    # 常见格式：<id>.<lang>.vtt
    # 兼容带 .orig/.auto 后缀：<id>.<lang>.orig.vtt
    m = re.match(r"^[A-Za-z0-9_-]{11}\.([^.]+)(?:\.[^.]+)?\.vtt$", name)
    if not m:
        return ""
    return m.group(1)


def fetch_via_ytdlp_default_lang(
    video: str,
    video_id: str,
    default_lang: str,
    timestamps: bool,
    cookies_browser: str,
    work_dir: Path,
    proxy: str = "",
) -> tuple[str, str]:
    """只抓默认语言（及其短码变体），不走 all 兜底。"""
    if not default_lang:
        raise RuntimeError("default_lang_missing")

    video_ref = f"https://www.youtube.com/watch?v={video_id}"
    lang_candidates = language_variants(default_lang)
    sub_langs = []
    for lang in lang_candidates:
        sub_langs.append(lang)
        sub_langs.append(f"{lang}.*")

    base_cmd = [
        sys.executable,
        "-m",
        "yt_dlp",
        "--skip-download",
        "--ignore-no-formats-error",
        "--write-auto-subs",
        "--write-subs",
        "--sub-langs",
        ",".join(stable_dedupe(sub_langs)),
        "--sub-format",
        "vtt",
        "--output",
        str(work_dir / "%(id)s.%(ext)s"),
        video_ref,
    ]

    code, output, mode = run_yt_dlp_with_cookie_fallback(base_cmd, cookies_browser, proxy)
    if code != 0:
        raise RuntimeError(f"yt-dlp(default lang)抓取失败(cookies={mode}):\n{output}")

    vtt = pick_best_vtt(work_dir, video_id, lang_candidates)
    if not vtt:
        raise RuntimeError("yt-dlp执行成功但未找到默认语言字幕文件")

    selected_lang = extract_lang_from_vtt_filename(vtt)
    return read_vtt_to_text(vtt, timestamps), selected_lang


def fetch_via_ytdlp_any_lang(
    video: str,
    video_id: str,
    timestamps: bool,
    cookies_browser: str,
    work_dir: Path,
) -> tuple[str, str]:
    """终极兜底：用 --sub-langs all 获取任何可用语言的字幕"""
    cmd = [
        sys.executable,
        "-m",
        "yt_dlp",
        "--cookies-from-browser",
        cookies_browser,
        "--skip-download",
        "--ignore-no-formats-error",
        "--write-auto-subs",
        "--write-subs",
        "--sub-langs",
        "all",
        "--sub-format",
        "vtt",
        "--output",
        str(work_dir / "%(id)s.%(ext)s"),
        video,
    ]

    code, output = run_cmd(cmd)
    if code != 0:
        raise RuntimeError(f"yt-dlp(any lang)抓取失败:\n{output}")

    candidates = sorted(work_dir.glob(f"{video_id}*.vtt"))
    if not candidates:
        raise RuntimeError("yt-dlp(any lang)执行成功但未找到字幕文件")

    picked = candidates[0]
    selected_lang = extract_lang_from_vtt_filename(picked)
    return read_vtt_to_text(picked, timestamps), selected_lang


def write_meta_if_needed(meta_output: str, payload: dict) -> None:
    if not meta_output:
        return
    meta_path = Path(meta_output)
    meta_path.parent.mkdir(parents=True, exist_ok=True)
    meta_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    args = parse_args()

    # 可选：低频自动更新 youtube-transcript-api
    yta_version, yta_update_status = maybe_update_package(
        "youtube-transcript-api",
        ttl_hours=args.auto_update_ttl,
        enabled=args.auto_update,
    )

    try:
        video_id = to_video_id(args.video)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    out_path = Path(args.output) if args.output else Path(f"{video_id}-transcript.txt")
    work_dir = out_path.parent if out_path.parent.exists() else Path.cwd()

    user_langs = parse_langs(args.lang)

    proxy = sanitize_proxy(args.proxy)

    default_lang = ""
    default_lang_source = "unknown"
    default_detect_error = ""
    default_lang, default_lang_source, default_detect_error = detect_default_language(
        args.video,
        video_id,
        args.cookies_browser,
        args.youtube_api_key,
        proxy,
    )

    # 仅默认语言 + 用户显式候选（不注入固定语言列表）
    langs = combine_lang_priority(default_lang, user_langs)

    text = ""
    tried: list[str] = []
    selected_lang = ""
    browser_error = ""
    browser_available_langs: list[str] = []

    # 可选：优先浏览器接口抓取
    if args.browser:
        tried.append("browser")
        text, selected_lang, browser_available_langs, browser_error = call_browser_subprocess(
            args.video,
            langs,
            args.timestamps,
            args.cookies_browser,
            args.profile_path,
        )


    api_error = ""
    ytdlp_error = ""

    # A: API（仅默认语言）
    if not text and args.mode in {"auto", "api"} and langs and args.prefer == "api":
        tried.append("api-default")
        try:
            text, api_lang = fetch_via_api(video_id, langs, args.timestamps, proxy)
            if api_lang:
                selected_lang = api_lang
        except Exception as exc:
            api_error = str(exc)
            if args.mode == "api":
                print(f"字幕抓取失败(api): {exc}", file=sys.stderr)

    # B: yt-dlp + cookies（仅默认语言）
    if not text and args.mode in {"auto", "ytdlp"} and (args.prefer == "ytdlp" or args.mode == "ytdlp"):
        tried.append("ytdlp-default")
        try:
            text, ytdlp_lang = fetch_via_ytdlp_default_lang(
                video=args.video,
                video_id=video_id,
                default_lang=default_lang,
                timestamps=args.timestamps,
                cookies_browser=args.cookies_browser,
                work_dir=work_dir,
                proxy=proxy,
            )
            if ytdlp_lang:
                selected_lang = ytdlp_lang
        except Exception as exc:
            ytdlp_error = str(exc)
            if args.mode == "ytdlp":
                print(f"字幕抓取失败(ytdlp-default): {exc}", file=sys.stderr)

    # 如果 prefer=ytdlp 但失败，再补一次 API
    if not text and args.mode == "auto" and args.prefer == "ytdlp" and langs:
        tried.append("api-default")
        try:
            text, api_lang = fetch_via_api(video_id, langs, args.timestamps, proxy)
            if api_lang:
                selected_lang = api_lang
        except Exception as exc:
            api_error = str(exc)

    # 如果 prefer=api 但失败，再补一次 yt-dlp
    if not text and args.mode == "auto" and args.prefer == "api":
        tried.append("ytdlp-default")
        try:
            text, ytdlp_lang = fetch_via_ytdlp_default_lang(
                video=args.video,
                video_id=video_id,
                default_lang=default_lang,
                timestamps=args.timestamps,
                cookies_browser=args.cookies_browser,
                work_dir=work_dir,
                proxy=proxy,
            )
            if ytdlp_lang:
                selected_lang = ytdlp_lang
        except Exception as exc:
            ytdlp_error = str(exc)

    # 不再走 ytdlp-any-lang，避免抓到非默认语言（尤其中文字幕机翻）

    block_detail = " | ".join(
        [x for x in [browser_error, default_detect_error, api_error, ytdlp_error] if x]
    )
    blocked_reason = classify_block_reason(block_detail)

    if not selected_lang:
        selected_lang = default_lang

    meta = {
        "video_id": video_id,
        "default_lang": default_lang,
        "default_lang_source": default_lang_source,
        "default_detect_error": default_detect_error,
        "browser_error": browser_error,
        "browser_available_langs": browser_available_langs,
        "api_error": api_error,
        "ytdlp_error": ytdlp_error,
        "proxy": proxy,
        "blocked_reason": blocked_reason,
        "selected_lang": selected_lang,
        "langs_priority": langs,
        "strategy": tried,
        "output": str(out_path),
        "ok": bool(text),
        "yta_version": yta_version,
        "yta_update_status": yta_update_status,
    }

    if not text:
        write_meta_if_needed(args.meta_output, meta)
        print(
            "字幕抓取失败：未获取到默认语言字幕"
            f"（default_lang={default_lang or 'unknown'}, source={default_lang_source}, reason={blocked_reason}, detect_err={default_detect_error or 'none'}, api_err={api_error or 'none'}, ytdlp_err={ytdlp_error or 'none'}）",
            file=sys.stderr,
        )
        return 1

    out_path.write_text(text, encoding="utf-8")

    write_meta_if_needed(args.meta_output, meta)

    # 单行成功输出，便于调用方解析
    print(
        "OK"
        f" output={out_path}"
        f" default_lang={default_lang or 'unknown'}"
        f" default_lang_source={default_lang_source}"
        f" selected_lang={selected_lang or 'unknown'}"
        f" strategy={','.join(tried)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
