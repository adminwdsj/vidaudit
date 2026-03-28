#!/usr/bin/env python3
"""YouTube Transcript API 子程序。

- 仅按给定语言列表抓取（不自动兜底到其他语言）
- 支持输出 JSON 供主流程解析
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from urllib.parse import parse_qs, urlparse

from youtube_transcript_api import YouTubeTranscriptApi


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Fetch transcript via YouTubeTranscriptApi")
    parser.add_argument("video", help="YouTube URL or video ID")
    parser.add_argument(
        "--lang",
        default="",
        help="语言候选列表，逗号分隔（按顺序尝试）",
    )
    parser.add_argument("--timestamps", action="store_true", help="输出 [MM:SS] 时间戳")
    parser.add_argument(
        "--proxy",
        default="",
        help="可选：代理地址（如 http://user:pass@host:port）",
    )
    parser.add_argument("--output", default="", help="输出文件路径（可选）")
    parser.add_argument("--json", action="store_true", help="以 JSON 形式输出结果")
    return parser.parse_args()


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

    seen: set[str] = set()
    out: list[str] = []
    for lang in langs:
        if lang not in seen:
            seen.add(lang)
            out.append(lang)
    return out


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
        if text == last_text:
            continue
        last_text = text

        if timestamps:
            lines.append(f"{format_ts(seg.start)} {text}")
        else:
            lines.append(text)

    return "\n".join(lines).strip() + "\n"


def sanitize_proxy(raw: str) -> str:
    return (raw or "").strip()


def list_available_langs(video_id: str, proxy: str) -> tuple[list[str], str]:
    try:
        transcripts = YouTubeTranscriptApi.list_transcripts(video_id)
        langs: list[str] = []
        for t in transcripts:
            code = (getattr(t, "language_code", "") or "").strip()
            if code and code not in langs:
                langs.append(code)
        return langs, ""
    except Exception as exc:
        return [], str(exc)


def fetch_transcript(video_id: str, langs: list[str], timestamps: bool, proxy: str) -> tuple[str, str, str]:
    api = YouTubeTranscriptApi()
    proxy_value = sanitize_proxy(proxy)
    if proxy_value:
        try:
            api.set_proxies({"http": proxy_value, "https": proxy_value})
        except Exception:
            pass

    last_error = ""
    for lang in langs:
        try:
            segments = api.fetch(video_id, languages=[lang])
            return render_from_api(segments, timestamps), lang, ""
        except Exception as exc:
            last_error = str(exc)
    return "", "", last_error


def main() -> int:
    args = parse_args()
    try:
        video_id = to_video_id(args.video)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    langs = parse_langs(args.lang)

    proxy = sanitize_proxy(args.proxy)

    available_langs, list_error = list_available_langs(video_id, proxy)

    text = ""
    selected_lang = ""
    last_error = ""
    if langs:
        text, selected_lang, last_error = fetch_transcript(video_id, langs, args.timestamps, proxy)

    ok = bool(text)
    payload = {
        "ok": ok,
        "video_id": video_id,
        "selected_lang": selected_lang,
        "available_langs": available_langs,
        "list_error": list_error,
        "error": "" if ok else "api_default_lang_not_found",
        "last_error": last_error,
    }

    if ok and args.output:
        output_path = args.output
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(text)
        payload["output"] = output_path

    if args.json:
        print(json.dumps(payload, ensure_ascii=False))
        return 0

    if not ok:
        print(payload["error"], file=sys.stderr)
        return 1

    if args.output:
        return 0

    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
