#!/usr/bin/env python3
"""
封面训练数据采集：通过 YouTube Data API v3 从频道批量拉取视频列表，
按日均播放量排序，取 Top N（好封面）和 Bottom N（差封面），下载封面缩略图。

用法：
  python3 scripts/cover_training_ingest.py --channels channels.txt
  python3 scripts/cover_training_ingest.py --channels channels.txt --top 100 --bottom 100
  python3 scripts/cover_training_ingest.py --channel-url "https://www.youtube.com/@SomeChannel"
  python3 scripts/cover_training_ingest.py --api-key YOUR_KEY --channels channels.txt
"""
from __future__ import annotations

import argparse
import json
import os
import re
import ssl
import sys
import time
import urllib.request
import urllib.error
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_TRAINING_DIR = BASE_DIR / "docs" / ".cover_training"

def _get_round_dir(round_name: str) -> Path:
    if not round_name or round_name == "round1":
        return DEFAULT_TRAINING_DIR
    return DEFAULT_TRAINING_DIR / round_name

TRAINING_DIR = DEFAULT_TRAINING_DIR
THUMB_DIR = TRAINING_DIR / "thumbnails"
DATASET_PATH = TRAINING_DIR / "dataset.json"

TRAINING_DIR.mkdir(parents=True, exist_ok=True)
THUMB_DIR.mkdir(parents=True, exist_ok=True)

sys.stdout.reconfigure(line_buffering=True)

try:
    _ssl_ctx = ssl._create_unverified_context()
except Exception:
    _ssl_ctx = None

MIN_DURATION_SEC = 61
MIN_AGE_DAYS = 7
YT_API_BASE = "https://www.googleapis.com/youtube/v3"


# ── YouTube Data API v3 ──────────────────────────────────────

def _api_get(endpoint: str, params: dict, api_key: str) -> dict:
    """通用 YouTube Data API GET 请求。"""
    params["key"] = api_key
    qs = urllib.parse.urlencode(params)
    url = f"{YT_API_BASE}/{endpoint}?{qs}"
    req = urllib.request.Request(url, headers={"User-Agent": "CoverTraining/1.0"})
    ctx = _ssl_ctx or ssl.create_default_context()

    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30, context=ctx) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")[:500]
            if e.code >= 500 and attempt < 2:
                time.sleep(1 * (attempt + 1))
                continue
            raise RuntimeError(f"YouTube API {e.code}: {body}")
        except Exception as e:
            if attempt < 2:
                time.sleep(1)
                continue
            raise


def _parse_iso_duration(iso: str) -> int:
    """ISO 8601 时长 → 秒。PT1H2M3S → 3723"""
    m = re.match(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$", iso or "", re.I)
    if not m:
        return 0
    return int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + int(m.group(3) or 0)


def resolve_channel_id(handle_or_url: str, api_key: str) -> tuple[str, str]:
    """将频道 URL/@handle/UC... 解析为 (channel_id, channel_title)。"""
    s = handle_or_url.strip().rstrip("/")

    # 已经是 UC 开头的 channel ID
    if re.match(r"^UC[-\w]{22}$", s):
        data = _api_get("channels", {"part": "snippet", "id": s}, api_key)
        items = data.get("items", [])
        title = items[0]["snippet"]["title"] if items else s
        return s, title

    # 从 URL 中提取 @handle 或 /channel/UC...
    m_handle = re.search(r"@([\w.-]+)", s)
    m_channel = re.search(r"/channel/(UC[-\w]{22})", s)

    if m_channel:
        cid = m_channel.group(1)
        data = _api_get("channels", {"part": "snippet", "id": cid}, api_key)
        items = data.get("items", [])
        title = items[0]["snippet"]["title"] if items else cid
        return cid, title

    if m_handle:
        handle = m_handle.group(1)
    else:
        handle = s

    # forHandle 查询
    data = _api_get("channels", {"part": "snippet,contentDetails", "forHandle": handle}, api_key)
    items = data.get("items", [])
    if items:
        return items[0]["id"], items[0]["snippet"]["title"]

    # 兜底: search 查询
    data = _api_get("search", {"part": "snippet", "q": handle, "type": "channel", "maxResults": 1}, api_key)
    items = data.get("items", [])
    if items:
        cid = items[0]["snippet"]["channelId"]
        return cid, items[0]["snippet"]["title"]

    raise RuntimeError(f"无法解析频道: {handle_or_url}")


def get_uploads_playlist_id(channel_id: str, api_key: str) -> str:
    """获取频道的 uploads playlist ID（UU 前缀）。"""
    data = _api_get("channels", {"part": "contentDetails", "id": channel_id}, api_key)
    items = data.get("items", [])
    if not items:
        raise RuntimeError(f"频道不存在: {channel_id}")
    return items[0]["contentDetails"]["relatedPlaylists"]["uploads"]


def fetch_playlist_video_ids(playlist_id: str, api_key: str, max_items: int = 2000) -> list[str]:
    """从 playlist 分页拉取所有 video ID。"""
    video_ids = []
    page_token = None

    while len(video_ids) < max_items:
        params = {
            "part": "contentDetails",
            "playlistId": playlist_id,
            "maxResults": 50,
        }
        if page_token:
            params["pageToken"] = page_token

        data = _api_get("playlistItems", params, api_key)

        for item in data.get("items", []):
            vid = item.get("contentDetails", {}).get("videoId")
            if vid:
                video_ids.append(vid)

        page_token = data.get("nextPageToken")
        if not page_token:
            break

    return video_ids


def fetch_videos_details(video_ids: list[str], api_key: str) -> list[dict]:
    """批量拉取视频详情（每次 50 个）。"""
    results = []
    for i in range(0, len(video_ids), 50):
        batch = video_ids[i:i + 50]
        data = _api_get("videos", {
            "part": "snippet,contentDetails,statistics",
            "id": ",".join(batch),
        }, api_key)
        results.extend(data.get("items", []))
        if i + 50 < len(video_ids):
            time.sleep(0.1)
    return results


# ── 数据处理 ──────────────────────────────────────

def _atomic_write_json(path: Path, data) -> None:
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


def compute_daily_views(view_count: int, published_at: str) -> float:
    """计算日均播放量。"""
    try:
        pub = datetime.fromisoformat(published_at.replace("Z", "+00:00"))
        now = datetime.now(timezone.utc)
        age_days = max(1, (now - pub).days)
        return view_count / age_days
    except Exception:
        return 0.0


def process_channel(channel_url: str, api_key: str, existing_vids: set[str]) -> list[dict]:
    """处理单个频道：解析 ID → 拉视频列表 → 拉详情 → 过滤筛选。"""
    channel_id, channel_title = resolve_channel_id(channel_url, api_key)
    print(f"  📺 频道: {channel_title} ({channel_id})", flush=True)

    uploads_id = get_uploads_playlist_id(channel_id, api_key)
    print(f"  📋 拉取视频列表...", flush=True)

    video_ids = fetch_playlist_video_ids(uploads_id, api_key, max_items=2000)
    new_ids = [v for v in video_ids if v not in existing_vids]
    print(f"    → 总计 {len(video_ids)} 个视频, 去重后 {len(new_ids)} 个待处理", flush=True)

    if not new_ids:
        return []

    print(f"  📊 拉取视频详情 ({len(new_ids)} 个)...", flush=True)
    details = fetch_videos_details(new_ids, api_key)
    print(f"    → 获取到 {len(details)} 个视频详情", flush=True)

    now = datetime.now(timezone.utc)
    candidates = []

    for video in details:
        vid = video.get("id", "")
        if vid in existing_vids:
            continue

        snippet = video.get("snippet", {})
        content = video.get("contentDetails", {})
        stats = video.get("statistics", {})

        duration_sec = _parse_iso_duration(content.get("duration", ""))
        if duration_sec < MIN_DURATION_SEC:
            continue

        published_at = snippet.get("publishedAt", "")
        if not published_at:
            continue

        try:
            pub_dt = datetime.fromisoformat(published_at.replace("Z", "+00:00"))
            age_days = (now - pub_dt).days
        except Exception:
            continue

        if age_days < MIN_AGE_DAYS:
            continue

        view_count = int(stats.get("viewCount", 0))
        daily_views = compute_daily_views(view_count, published_at)

        upload_date = pub_dt.strftime("%Y%m%d")

        candidates.append({
            "vid": vid,
            "title": snippet.get("title", ""),
            "channel": snippet.get("channelTitle", channel_title),
            "view_count": view_count,
            "upload_date": upload_date,
            "published_at": published_at,
            "duration": duration_sec,
            "daily_views": round(daily_views, 2),
            "age_days": age_days,
            "like_count": int(stats.get("likeCount", 0)),
            "comment_count": int(stats.get("commentCount", 0)),
        })
        existing_vids.add(vid)

    print(f"    ✅ 有效候选: {len(candidates)} 个（过滤掉 Shorts + 太新的视频）", flush=True)
    return candidates


def select_top_bottom(all_candidates: list[dict], top_n: int, bottom_n: int) -> list[dict]:
    """按日均播放量排序，取 Top N 和 Bottom N。"""
    sorted_list = sorted(all_candidates, key=lambda x: x["daily_views"], reverse=True)

    top = sorted_list[:top_n]
    bottom = sorted_list[-bottom_n:] if len(sorted_list) > top_n + bottom_n else sorted_list[top_n:]

    top_vids = {v["vid"] for v in top}
    for item in top:
        item["rank_group"] = "top"
    for item in bottom:
        if item["vid"] not in top_vids:
            item["rank_group"] = "bottom"

    selected = top + [b for b in bottom if b["vid"] not in top_vids]
    return selected


def download_thumbnail(vid: str) -> Path | None:
    """下载视频封面到本地。"""
    dest = THUMB_DIR / f"{vid}.jpg"
    if dest.exists() and dest.stat().st_size > 1000:
        return dest

    urls = [
        f"https://i.ytimg.com/vi/{vid}/maxresdefault.jpg",
        f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
        f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg",
    ]

    for thumb_url in urls:
        try:
            req = urllib.request.Request(thumb_url, headers={"User-Agent": "Mozilla/5.0"})
            ctx = _ssl_ctx or ssl.create_default_context()
            with urllib.request.urlopen(req, timeout=20, context=ctx) as resp:
                data = resp.read()
            if len(data) > 1000:
                dest.write_bytes(data)
                return dest
        except Exception:
            continue

    return None


def download_all_thumbnails(dataset: list[dict]) -> int:
    """下载所有视频封面。"""
    ok = 0
    for i, item in enumerate(dataset):
        vid = item["vid"]
        path = download_thumbnail(vid)
        if path:
            item["thumbnail_path"] = str(path.relative_to(BASE_DIR))
            ok += 1
        else:
            item["thumbnail_path"] = ""
            print(f"    ⚠ 封面下载失败: {vid}", flush=True)
        if (i + 1) % 50 == 0:
            print(f"    封面下载进度: {i + 1}/{len(dataset)} (成功 {ok})", flush=True)
    return ok


def _load_api_key(cli_key: str | None) -> str:
    """优先 CLI 参数 > 环境变量 > .env 文件。"""
    if cli_key:
        return cli_key

    env_key = os.environ.get("YOUTUBE_API_KEY", "")
    if env_key:
        return env_key

    env_path = BASE_DIR / ".env"
    if env_path.exists():
        for line in env_path.read_text("utf-8").splitlines():
            line = line.strip()
            if line.startswith("YOUTUBE_API_KEY="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")

    raise RuntimeError(
        "缺少 YouTube API Key。请通过以下方式之一提供：\n"
        "  1. --api-key 参数\n"
        "  2. 环境变量 YOUTUBE_API_KEY\n"
        "  3. 项目根目录 .env 文件中 YOUTUBE_API_KEY=xxx"
    )


def main():
    parser = argparse.ArgumentParser(description="封面训练数据采集：通过 YouTube Data API 从频道拉取视频")
    parser.add_argument("--channels", type=str, help="频道列表文件（每行一个频道 URL / @handle / UC...）")
    parser.add_argument("--channel-url", nargs="*", default=[], help="频道 URL 或 ID（可多个）")
    parser.add_argument("--top", type=int, default=100, help="取日均播放量最高的 N 个（默认 100）")
    parser.add_argument("--bottom", type=int, default=100, help="取日均播放量最低的 N 个（默认 100）")
    parser.add_argument("--skip-thumbnails", action="store_true", help="跳过封面下载")
    parser.add_argument("--api-key", type=str, default="", help="YouTube Data API v3 Key")
    parser.add_argument("--round", type=str, default="", dest="round_name", help="训练轮次名（如 round2），不同轮次数据隔离")
    args = parser.parse_args()

    global TRAINING_DIR, THUMB_DIR, DATASET_PATH
    if args.round_name:
        TRAINING_DIR = _get_round_dir(args.round_name)
        THUMB_DIR = TRAINING_DIR / "thumbnails"
        DATASET_PATH = TRAINING_DIR / "dataset.json"
        TRAINING_DIR.mkdir(parents=True, exist_ok=True)
        THUMB_DIR.mkdir(parents=True, exist_ok=True)

    api_key = _load_api_key(args.api_key or None)

    channel_urls: list[str] = list(args.channel_url)
    if args.channels:
        fp = Path(args.channels)
        if not fp.exists():
            print(f"❌ 频道列表文件不存在: {fp}")
            sys.exit(1)
        for line in fp.read_text("utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                channel_urls.append(line)

    if not channel_urls:
        parser.print_help()
        print("\n示例:")
        print('  python3 scripts/cover_training_ingest.py --channel-url "https://www.youtube.com/@SomeChannel"')
        print("  python3 scripts/cover_training_ingest.py --channels channels.txt --top 100 --bottom 100")
        sys.exit(1)

    print(f"🚀 封面训练数据采集 (YouTube Data API)", flush=True)
    print(f"   频道数: {len(channel_urls)}", flush=True)
    print(f"   Top: {args.top} / Bottom: {args.bottom}", flush=True)
    print(f"   输出: {DATASET_PATH}", flush=True)
    print(flush=True)

    all_candidates: list[dict] = []
    existing_vids: set[str] = set()

    for i, url in enumerate(channel_urls, 1):
        print(f"\n{'═' * 60}", flush=True)
        print(f"📡 频道 {i}/{len(channel_urls)}: {url}", flush=True)
        try:
            videos = process_channel(url, api_key, existing_vids)
            all_candidates.extend(videos)
        except Exception as e:
            print(f"  ❌ 频道处理失败: {e}", flush=True)

    print(f"\n{'═' * 60}", flush=True)
    print(f"📊 所有频道共 {len(all_candidates)} 个有效视频", flush=True)

    if not all_candidates:
        print("❌ 没有获取到任何有效视频")
        sys.exit(1)

    dataset = select_top_bottom(all_candidates, args.top, args.bottom)
    top_count = sum(1 for d in dataset if d.get("rank_group") == "top")
    bottom_count = sum(1 for d in dataset if d.get("rank_group") == "bottom")
    print(f"   选中: Top {top_count} + Bottom {bottom_count} = {len(dataset)} 个", flush=True)

    if not args.skip_thumbnails:
        print(f"\n📥 下载封面缩略图...", flush=True)
        ok = download_all_thumbnails(dataset)
        print(f"   封面下载完成: {ok}/{len(dataset)} 成功", flush=True)

    top_items = [d for d in dataset if d.get("rank_group") == "top"]
    bottom_items = [d for d in dataset if d.get("rank_group") == "bottom"]

    summary = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "channels": channel_urls,
        "total_candidates": len(all_candidates),
        "top_count": len(top_items),
        "bottom_count": len(bottom_items),
        "top_daily_views_range": {
            "min": round(min(d["daily_views"] for d in top_items), 2) if top_items else 0,
            "max": round(max(d["daily_views"] for d in top_items), 2) if top_items else 0,
        },
        "bottom_daily_views_range": {
            "min": round(min(d["daily_views"] for d in bottom_items), 2) if bottom_items else 0,
            "max": round(max(d["daily_views"] for d in bottom_items), 2) if bottom_items else 0,
        },
    }

    output = {"summary": summary, "videos": dataset}
    _atomic_write_json(DATASET_PATH, output)
    print(f"\n✅ 数据集已保存: {DATASET_PATH}", flush=True)

    if top_items:
        print(f"\n🏆 Top 5 日均播放量最高:", flush=True)
        for d in top_items[:5]:
            print(f"   {d['daily_views']:>12,.0f}/天 | {d['view_count']:>15,} 总 | {d['title'][:50]}", flush=True)

    if bottom_items:
        print(f"\n📉 Bottom 5 日均播放量最低:", flush=True)
        for d in bottom_items[-5:]:
            print(f"   {d['daily_views']:>12,.0f}/天 | {d['view_count']:>15,} 总 | {d['title'][:50]}", flush=True)


if __name__ == "__main__":
    main()
