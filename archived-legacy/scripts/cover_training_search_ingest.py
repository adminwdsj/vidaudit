#!/usr/bin/env python3
"""
封面训练数据采集（搜索模式）：通过 YouTube Search API 按关键词搜索视频，
分别取"高播放量"和"最新上传"两种排序，合并去重后按日均播放量排序，
取 Top N（好封面）和 Bottom N（差封面），下载封面缩略图。

支持多语言/多区域搜索，不限定单一语言。

用法：
  python3 scripts/cover_training_search_ingest.py --round round3
  python3 scripts/cover_training_search_ingest.py --round round3 --top 100 --bottom 100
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
from concurrent.futures import ThreadPoolExecutor, as_completed

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_TRAINING_DIR = BASE_DIR / "docs" / ".cover_training"

sys.stdout.reconfigure(line_buffering=True)

try:
    _ssl_ctx = ssl._create_unverified_context()
except Exception:
    _ssl_ctx = None

MIN_DURATION_SEC = 61
MIN_AGE_DAYS = 7
YT_API_BASE = "https://www.googleapis.com/youtube/v3"

SEARCH_QUERIES = [
    {"q": "Minecraft", "label": "Minecraft"},
    {"q": "Roblox", "label": "Roblox"},
    {"q": "Kids color", "label": "Kids color"},
    {"q": "Minecraft for kids", "label": "Minecraft-kids"},
    {"q": "Roblox for kids", "label": "Roblox-kids"},
    {"q": "Kids coloring", "label": "Kids-coloring"},
]

RELEVANCE_LANGUAGES = [
    None,       # 不限语言（全球）
    "en",       # 英文
    "hi",       # 印地语
    "ar",       # 阿拉伯语
]


def _api_get(endpoint: str, params: dict, api_key: str) -> dict:
    params["key"] = api_key
    qs = urllib.parse.urlencode(params)
    url = f"{YT_API_BASE}/{endpoint}?{qs}"
    req = urllib.request.Request(url, headers={"User-Agent": "CoverTraining/2.0"})
    ctx = _ssl_ctx or ssl.create_default_context()

    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30, context=ctx) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")[:500]
            if e.code == 403 and "quotaExceeded" in body:
                raise RuntimeError(f"YouTube API 配额已耗尽: {body}")
            if e.code >= 500 and attempt < 2:
                time.sleep(2 * (attempt + 1))
                continue
            raise RuntimeError(f"YouTube API {e.code}: {body}")
        except Exception:
            if attempt < 2:
                time.sleep(1)
                continue
            raise


def _parse_iso_duration(iso: str) -> int:
    m = re.match(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$", iso or "", re.I)
    if not m:
        return 0
    return int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + int(m.group(3) or 0)


def search_videos(query: str, order: str, api_key: str,
                  max_results: int = 500, relevance_language: str | None = None) -> list[str]:
    """搜索视频，返回 video ID 列表。order = 'viewCount' 或 'date'"""
    video_ids = []
    page_token = None
    per_page = 50

    while len(video_ids) < max_results:
        params = {
            "part": "id",
            "q": query,
            "type": "video",
            "videoCategoryId": "24",  # Entertainment（少儿内容多在此分类）
            "order": order,
            "maxResults": min(per_page, max_results - len(video_ids)),
        }
        if relevance_language:
            params["relevanceLanguage"] = relevance_language
        if page_token:
            params["pageToken"] = page_token

        try:
            data = _api_get("search", params, api_key)
        except RuntimeError as e:
            if "quotaExceeded" in str(e):
                raise
            print(f"    ⚠ 搜索请求失败: {e}", flush=True)
            break

        for item in data.get("items", []):
            vid = item.get("id", {}).get("videoId")
            if vid:
                video_ids.append(vid)

        page_token = data.get("nextPageToken")
        if not page_token:
            break
        time.sleep(0.1)

    return video_ids


def fetch_videos_details(video_ids: list[str], api_key: str) -> list[dict]:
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


def compute_daily_views(view_count: int, published_at: str) -> float:
    try:
        pub = datetime.fromisoformat(published_at.replace("Z", "+00:00"))
        now = datetime.now(timezone.utc)
        age_days = max(1, (now - pub).days)
        return view_count / age_days
    except Exception:
        return 0.0


def process_search_results(video_ids: list[str], api_key: str, existing_vids: set[str]) -> list[dict]:
    """拉取视频详情并过滤。"""
    new_ids = [v for v in video_ids if v not in existing_vids]
    if not new_ids:
        return []

    details = fetch_videos_details(new_ids, api_key)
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

        candidates.append({
            "vid": vid,
            "title": snippet.get("title", ""),
            "channel": snippet.get("channelTitle", ""),
            "view_count": view_count,
            "upload_date": pub_dt.strftime("%Y%m%d"),
            "published_at": published_at,
            "duration": duration_sec,
            "daily_views": round(daily_views, 2),
            "age_days": age_days,
            "like_count": int(stats.get("likeCount", 0)),
            "comment_count": int(stats.get("commentCount", 0)),
            "default_language": snippet.get("defaultLanguage", ""),
            "default_audio_language": snippet.get("defaultAudioLanguage", ""),
        })
        existing_vids.add(vid)

    return candidates


def select_top_bottom(all_candidates: list[dict], top_n: int, bottom_n: int) -> list[dict]:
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


def download_thumbnail(vid: str, thumb_dir: Path) -> Path | None:
    dest = thumb_dir / f"{vid}.jpg"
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


def download_all_thumbnails(dataset: list[dict], thumb_dir: Path, base_dir: Path) -> int:
    ok = 0
    for i, item in enumerate(dataset):
        vid = item["vid"]
        path = download_thumbnail(vid, thumb_dir)
        if path:
            item["thumbnail_path"] = str(path.relative_to(base_dir))
            ok += 1
        else:
            item["thumbnail_path"] = ""
        if (i + 1) % 50 == 0:
            print(f"    封面下载进度: {i + 1}/{len(dataset)} (成功 {ok})", flush=True)
    return ok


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


def _load_api_key(cli_key: str | None) -> str:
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
    raise RuntimeError("缺少 YouTube API Key")


def main():
    parser = argparse.ArgumentParser(description="封面训练数据采集（搜索模式）")
    parser.add_argument("--top", type=int, default=100, help="取日均播放量最高的 N 个（默认 100）")
    parser.add_argument("--bottom", type=int, default=100, help="取日均播放量最低的 N 个（默认 100）")
    parser.add_argument("--max-search", type=int, default=500, help="每个关键词+排序的最大搜索量（默认 500）")
    parser.add_argument("--skip-thumbnails", action="store_true")
    parser.add_argument("--api-key", type=str, default="")
    parser.add_argument("--round", type=str, default="round3", dest="round_name")
    args = parser.parse_args()

    api_key = _load_api_key(args.api_key or None)

    training_dir = DEFAULT_TRAINING_DIR / args.round_name
    thumb_dir = training_dir / "thumbnails"
    dataset_path = training_dir / "dataset.json"
    training_dir.mkdir(parents=True, exist_ok=True)
    thumb_dir.mkdir(parents=True, exist_ok=True)

    print(f"🚀 封面训练数据采集（搜索模式）", flush=True)
    print(f"   搜索关键词: {[q['label'] for q in SEARCH_QUERIES]}", flush=True)
    print(f"   语言覆盖: 全球(无限制), en, hi, ar", flush=True)
    print(f"   排序: viewCount + date，每组最多 {args.max_search} 个", flush=True)
    print(f"   Top: {args.top} / Bottom: {args.bottom}", flush=True)
    print(f"   输出: {dataset_path}", flush=True)
    print(flush=True)

    all_candidates: list[dict] = []
    existing_vids: set[str] = set()
    search_stats: list[dict] = []

    for sq in SEARCH_QUERIES:
        query = sq["q"]
        label = sq["label"]

        for order, order_label in [("viewCount", "高播放"), ("date", "最新")]:
            for lang in RELEVANCE_LANGUAGES:
                lang_label = lang or "全球"
                tag = f"{label} | {order_label} | {lang_label}"
                print(f"{'═' * 60}", flush=True)
                print(f"🔍 {tag}", flush=True)

                try:
                    vids = search_videos(query, order, api_key,
                                         max_results=args.max_search,
                                         relevance_language=lang)
                    print(f"   搜索到 {len(vids)} 个视频 ID", flush=True)
                except RuntimeError as e:
                    if "quotaExceeded" in str(e):
                        print(f"   ❌ API 配额已耗尽，停止搜索", flush=True)
                        print(f"   当前已采集 {len(all_candidates)} 个候选", flush=True)
                        goto_select = True
                        break
                    print(f"   ❌ 搜索失败: {e}", flush=True)
                    continue

                if not vids:
                    continue

                candidates = process_search_results(vids, api_key, existing_vids)
                all_candidates.extend(candidates)
                print(f"   有效候选: {len(candidates)} 个（去重+过滤后）", flush=True)

                search_stats.append({
                    "query": query, "order": order, "language": lang_label,
                    "raw_results": len(vids), "valid_candidates": len(candidates),
                })
                time.sleep(0.2)
            else:
                continue
            break
        else:
            continue
        break

    print(f"\n{'═' * 60}", flush=True)
    print(f"📊 搜索完成，共 {len(all_candidates)} 个有效候选视频", flush=True)

    if not all_candidates:
        print("❌ 没有获取到任何有效视频")
        sys.exit(1)

    dataset = select_top_bottom(all_candidates, args.top, args.bottom)
    top_count = sum(1 for d in dataset if d.get("rank_group") == "top")
    bottom_count = sum(1 for d in dataset if d.get("rank_group") == "bottom")
    print(f"   选中: Top {top_count} + Bottom {bottom_count} = {len(dataset)} 个", flush=True)

    langs = {}
    for d in dataset:
        lang = d.get("default_audio_language") or d.get("default_language") or "unknown"
        lang_short = lang.split("-")[0] if "-" in lang else lang
        langs[lang_short] = langs.get(lang_short, 0) + 1
    print(f"   语言分布: {dict(sorted(langs.items(), key=lambda x: -x[1]))}", flush=True)

    if not args.skip_thumbnails:
        print(f"\n📥 下载封面缩略图...", flush=True)
        ok = download_all_thumbnails(dataset, thumb_dir, BASE_DIR)
        print(f"   封面下载完成: {ok}/{len(dataset)} 成功", flush=True)

    top_items = [d for d in dataset if d.get("rank_group") == "top"]
    bottom_items = [d for d in dataset if d.get("rank_group") == "bottom"]

    summary = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "mode": "search",
        "search_queries": [q["q"] for q in SEARCH_QUERIES],
        "languages": ["global", "en", "hi", "ar"],
        "total_candidates": len(all_candidates),
        "top_count": len(top_items),
        "bottom_count": len(bottom_items),
        "language_distribution": langs,
        "search_stats": search_stats,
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
    _atomic_write_json(dataset_path, output)
    print(f"\n✅ 数据集已保存: {dataset_path}", flush=True)

    if top_items:
        print(f"\n🏆 Top 5 日均播放量最高:", flush=True)
        for d in top_items[:5]:
            lang = d.get("default_audio_language") or d.get("default_language") or "?"
            print(f"   {d['daily_views']:>12,.0f}/天 | {lang:>5} | {d['title'][:55]}", flush=True)

    if bottom_items:
        print(f"\n📉 Bottom 5 日均播放量最低:", flush=True)
        for d in bottom_items[-5:]:
            lang = d.get("default_audio_language") or d.get("default_language") or "?"
            print(f"   {d['daily_views']:>12,.0f}/天 | {lang:>5} | {d['title'][:55]}", flush=True)


if __name__ == "__main__":
    main()
