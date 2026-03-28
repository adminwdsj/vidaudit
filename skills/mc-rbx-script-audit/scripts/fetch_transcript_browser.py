#!/usr/bin/env python3
"""Fetch YouTube subtitles via browser cookies.

- Uses browser_cookie3 to read Chrome/Chromium cookies
- Parses captionTracks from watch page
- Downloads VTT and converts to text with optional timestamps
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

import browser_cookie3

UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Fetch transcript via browser cookies")
    parser.add_argument("video", help="YouTube URL or video ID")
    parser.add_argument(
        "--lang",
        default="",
        help="Language candidates, comma-separated",
    )
    parser.add_argument("--timestamps", action="store_true", help="Output [MM:SS]")
    parser.add_argument(
        "--cookies-browser",
        default="",
        help="Browser hint like chrome:Default or chrome-dev:Profile 9",
    )
    parser.add_argument(
        "--profile-path",
        default="",
        help="Explicit profile path, e.g. /Users/.../Chrome Dev/Profile 9",
    )
    parser.add_argument("--output", default="", help="Output file (optional)")
    parser.add_argument("--json", action="store_true", help="Output JSON result")
    return parser.parse_args()


def to_video_id(raw: str) -> str:
    raw = raw.strip()
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", raw):
        return raw

    parsed = urllib.parse.urlparse(raw)
    host = parsed.netloc.lower()
    path = parsed.path

    if "youtu.be" in host:
        vid = path.strip("/")
        if re.fullmatch(r"[A-Za-z0-9_-]{11}", vid):
            return vid

    if "youtube.com" in host:
        if path == "/watch":
            vid = (urllib.parse.parse_qs(parsed.query).get("v") or [""])[0]
            if re.fullmatch(r"[A-Za-z0-9_-]{11}", vid):
                return vid
        if path.startswith("/embed/"):
            vid = path.split("/embed/")[-1].split("/")[0]
            if re.fullmatch(r"[A-Za-z0-9_-]{11}", vid):
                return vid

    raise ValueError("Invalid video id")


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


def resolve_profile_path(cookies_browser: str, profile_path: str) -> tuple[Path | None, str]:
    if profile_path:
        p = Path(profile_path).expanduser()
        return p, p.parent.name

    hint = (cookies_browser or "").strip()
    if not hint:
        return None, ""

    if ":" in hint:
        browser, profile = hint.split(":", 1)
        browser = browser.strip().lower()
        profile = profile.strip() or "Default"
    else:
        browser = hint.strip().lower()
        profile = "Default"

    home = Path.home()
    if browser in {"chrome-dev", "chromedev", "chrome-dev"}:
        base = home / "Library/Application Support/Google/Chrome Dev"
    elif browser in {"chrome", "google-chrome"}:
        base = home / "Library/Application Support/Google/Chrome"
    elif browser in {"chromium"}:
        base = home / "Library/Application Support/Chromium"
    else:
        return None, ""

    return base / profile, profile


def load_cookiejar(cookies_browser: str, profile_path: str) -> tuple[object | None, str]:
    profile_dir, profile_name = resolve_profile_path(cookies_browser, profile_path)
    if not profile_dir:
        return None, "profile_not_resolved"

    cookie_file = profile_dir / "Cookies"
    key_file = profile_dir.parent / "Local State"
    if not cookie_file.exists() or not key_file.exists():
        return None, f"profile_files_missing: {cookie_file}"

    try:
        jar = browser_cookie3.chrome(cookie_file=str(cookie_file), key_file=str(key_file))
        return jar, ""
    except Exception as exc:
        return None, str(exc)


def fetch_url(url: str, cookiejar) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": UA,
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookiejar))
    with opener.open(req, timeout=20) as resp:
        data = resp.read()
    return data.decode("utf-8", errors="ignore")


def extract_json_object(text: str, marker: str) -> dict | None:
    idx = text.find(marker)
    if idx < 0:
        return None
    start = text.find("{", idx)
    if start < 0:
        return None

    depth = 0
    in_str = False
    esc = False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        else:
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(text[start : i + 1])
                    except Exception:
                        return None
    return None


def extract_caption_tracks(html: str) -> list[dict]:
    obj = extract_json_object(html, "ytInitialPlayerResponse")
    if not obj:
        return []
    captions = obj.get("captions") or {}
    pr = captions.get("playerCaptionsTracklistRenderer") or {}
    tracks = pr.get("captionTracks") or []
    return tracks if isinstance(tracks, list) else []


def strip_translation_params(url: str) -> str:
    parts = urllib.parse.urlsplit(url)
    q = urllib.parse.parse_qs(parts.query, keep_blank_values=True)
    q.pop("tlang", None)
    q.pop("translate", None)
    q["fmt"] = ["vtt"]
    new_query = urllib.parse.urlencode(q, doseq=True)
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, new_query, parts.fragment))


def pick_track(tracks: list[dict], langs: list[str]) -> tuple[dict | None, list[str]]:
    available = []
    for t in tracks:
        code = (t.get("languageCode") or "").strip()
        if code and code not in available:
            available.append(code)

    if not langs:
        return (tracks[0] if tracks else None), available

    # prefer non-asr
    for t in tracks:
        code = (t.get("languageCode") or "").strip()
        if code in langs and t.get("kind") != "asr":
            return t, available

    for t in tracks:
        code = (t.get("languageCode") or "").strip()
        if code in langs:
            return t, available

    return None, available


def vtt_to_text(vtt: str, timestamps: bool) -> str:
    lines = vtt.splitlines()
    out: list[str] = []
    current_ts = ""
    last_text = ""

    for line in lines:
        s = line.strip()
        if not s:
            continue
        if s == "WEBVTT" or s.startswith("Kind:") or s.startswith("Language:"):
            continue
        if re.fullmatch(r"\d+", s):
            continue
        if "-->" in s:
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
        if text == last_text:
            continue
        last_text = text

        if timestamps and current_ts:
            out.append(f"{current_ts} {text}")
        else:
            out.append(text)

    return "\n".join(out).strip() + "\n"


def main() -> int:
    args = parse_args()
    try:
        video_id = to_video_id(args.video)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    langs = parse_langs(args.lang)

    cookiejar, cookie_err = load_cookiejar(args.cookies_browser, args.profile_path)
    if not cookiejar:
        payload = {
            "ok": False,
            "video_id": video_id,
            "error": "cookie_load_failed",
            "cookie_error": cookie_err,
            "available_langs": [],
        }
        if args.json:
            print(json.dumps(payload, ensure_ascii=False))
            return 1
        print(payload["error"], file=sys.stderr)
        return 1

    watch_url = f"https://www.youtube.com/watch?v={video_id}"
    try:
        html = fetch_url(watch_url, cookiejar)
    except Exception as exc:
        payload = {
            "ok": False,
            "video_id": video_id,
            "error": "watch_fetch_failed",
            "detail": str(exc),
            "available_langs": [],
        }
        if args.json:
            print(json.dumps(payload, ensure_ascii=False))
            return 1
        print(payload["error"], file=sys.stderr)
        return 1

    tracks = extract_caption_tracks(html)
    track, available = pick_track(tracks, langs)
    if not track:
        payload = {
            "ok": False,
            "video_id": video_id,
            "error": "no_caption_tracks",
            "available_langs": available,
        }
        if args.json:
            print(json.dumps(payload, ensure_ascii=False))
            return 1
        print(payload["error"], file=sys.stderr)
        return 1

    base_url = track.get("baseUrl") or ""
    if not base_url:
        payload = {
            "ok": False,
            "video_id": video_id,
            "error": "caption_base_url_missing",
            "available_langs": available,
        }
        if args.json:
            print(json.dumps(payload, ensure_ascii=False))
            return 1
        print(payload["error"], file=sys.stderr)
        return 1

    vtt_url = strip_translation_params(base_url)
    try:
        vtt = fetch_url(vtt_url, cookiejar)
    except Exception as exc:
        payload = {
            "ok": False,
            "video_id": video_id,
            "error": "caption_fetch_failed",
            "detail": str(exc),
            "available_langs": available,
        }
        if args.json:
            print(json.dumps(payload, ensure_ascii=False))
            return 1
        print(payload["error"], file=sys.stderr)
        return 1

    text = vtt_to_text(vtt, args.timestamps)
    payload = {
        "ok": True,
        "video_id": video_id,
        "selected_lang": (track.get("languageCode") or "").strip(),
        "available_langs": available,
        "text": text,
    }

    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
        payload["output"] = args.output

    if args.json:
        print(json.dumps(payload, ensure_ascii=False))
        return 0

    if args.output:
        return 0

    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
