#!/usr/bin/env python3
"""Fetch YouTube transcript using youtube-transcript-api.

Usage:
  python scripts/fetch_transcript.py "VIDEO_URL_OR_ID"
  python scripts/fetch_transcript.py "VIDEO_URL_OR_ID" --timestamps
  python scripts/fetch_transcript.py "VIDEO_URL_OR_ID" --lang en
  python scripts/fetch_transcript.py "VIDEO_URL_OR_ID" --output out.txt
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from youtube_transcript_api import YouTubeTranscriptApi
from youtube_transcript_api.formatters import TextFormatter


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Fetch transcript from YouTube video")
    parser.add_argument("video", help="YouTube URL or video ID")
    parser.add_argument("--timestamps", action="store_true", help="Include [MM:SS] timestamps")
    parser.add_argument("--lang", default="", help="Preferred language code, e.g. en, zh-Hans")
    parser.add_argument("--output", default="", help="Output file path")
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
            q = parse_qs(parsed.query)
            vid = (q.get("v") or [""])[0]
            if re.fullmatch(r"[A-Za-z0-9_-]{11}", vid):
                return vid

        if path.startswith("/embed/"):
            vid = path.split("/embed/")[-1].split("/")[0]
            if re.fullmatch(r"[A-Za-z0-9_-]{11}", vid):
                return vid

    raise ValueError("无法解析视频ID，请输入标准YouTube链接或11位视频ID")


def format_ts(seconds: float) -> str:
    total = int(seconds)
    h = total // 3600
    m = (total % 3600) // 60
    s = total % 60
    if h > 0:
        return f"[{h:02d}:{m:02d}:{s:02d}]"
    return f"[{m:02d}:{s:02d}]"


def fetch_segments(video_id: str, lang: str):
    api = YouTubeTranscriptApi()

    if lang:
        try:
            return api.fetch(video_id, languages=[lang])
        except Exception:
            pass

    # Fallback order: manual/auto handled by API internally.
    return api.fetch(video_id)


def render_text(segments, timestamps: bool) -> str:
    if timestamps:
        lines = []
        for seg in segments:
            text = (seg.text or "").replace("\n", " ").strip()
            if not text:
                continue
            lines.append(f"{format_ts(seg.start)} {text}")
        return "\n".join(lines).strip() + "\n"

    formatter = TextFormatter()
    # Keep content intact; only paragraph-join simple line breaks.
    raw = formatter.format_transcript([{"text": s.text, "start": s.start, "duration": s.duration} for s in segments])
    cleaned = re.sub(r"\n{3,}", "\n\n", raw.strip())
    return cleaned + "\n"


def main() -> int:
    args = parse_args()

    try:
        video_id = to_video_id(args.video)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    try:
        segments = fetch_segments(video_id, args.lang)
    except Exception as exc:
        print(f"字幕抓取失败: {exc}", file=sys.stderr)
        return 1

    text = render_text(segments, args.timestamps)

    output_path = Path(args.output) if args.output else Path(f"{video_id}-transcript.txt")
    output_path.write_text(text, encoding="utf-8")

    print(f"OK: {output_path}")
    print(f"segments: {len(segments)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
