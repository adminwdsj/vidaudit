#!/usr/bin/env python3
"""
封面训练批量分析：对 dataset.json 中所有视频封面做 Vision API + PIL 分析。

用法：
  python3 scripts/cover_training_analyze.py                       # 分析全部
  python3 scripts/cover_training_analyze.py --limit 10            # 只分析前10个
  python3 scripts/cover_training_analyze.py --skip-existing       # 跳过已分析过的
  python3 scripts/cover_training_analyze.py --concurrency 3       # 并发数

调用约束（按上游三模型规范）：
  - Claude-S46-F / Claude-S45-F 统一非流式，并由 `lib.llm_client` 自动补 reasoning
  - Gemini-3-Flash-F 不额外传 reasoning，统一保持非流式
  - Vision 训练脚本继续复用候选链与上游重试逻辑
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import math
import io
import ssl
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from lib.llm_client import (
    llm_chat_vision,
    get_stage_config,
    get_stage_candidates,
)

DEFAULT_TRAINING_DIR = BASE_DIR / "docs" / ".cover_training"
TRAINING_DIR = DEFAULT_TRAINING_DIR
DATASET_PATH = TRAINING_DIR / "dataset.json"
PROMPT_PATH = BASE_DIR / "prompts" / "cover" / "training_analysis.md"
DEFAULT_WORKERS = 3
MAX_WORKERS = 6
DEFAULT_MAX_TOKENS = 8000
DEFAULT_TIMEOUT = 300
DEFAULT_TEMPERATURE = 0.3

sys.stdout.reconfigure(line_buffering=True)

try:
    _ssl_ctx = ssl._create_unverified_context()
except Exception:
    _ssl_ctx = None


def normalize_workers(value: int) -> int:
    return max(1, min(value, MAX_WORKERS))


def _thumb_metrics(vid: str) -> dict | None:
    """计算缩略图 PIL 结构指标（复用 cover_analysis 的逻辑）。"""
    try:
        from PIL import Image

        thumb_path = TRAINING_DIR / "thumbnails" / f"{vid}.jpg"
        if thumb_path.exists():
            image = Image.open(thumb_path).convert("RGB").resize((168, 94))
        else:
            url = f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
            ctx = _ssl_ctx or ssl.create_default_context()
            data = urllib.request.urlopen(url, timeout=20, context=ctx).read()
            image = Image.open(io.BytesIO(data)).convert("RGB").resize((168, 94))

        w, h = image.size
        rgb_values = list(image.getdata())
        gray_values = list(image.convert("L").getdata())

        def _gradient_density(vals, ww, hh, threshold=28.0):
            count = 0
            for y in range(hh):
                for x in range(ww):
                    idx = y * ww + x
                    curr = vals[idx]
                    left = vals[y * ww + (x - 1 if x > 0 else x)]
                    top = vals[(y - 1 if y > 0 else y) * ww + x]
                    if math.hypot(curr - left, curr - top) > threshold:
                        count += 1
            return count / (ww * hh) if ww * hh else 0.0

        def _quant_colors(vals, step=48):
            return len({(r // step, g // step, b // step) for r, g, b in vals})

        split_x = w // 2
        rgb_l, rgb_r, gray_l, gray_r = [], [], [], []
        for y in range(h):
            for x in range(w):
                idx = y * w + x
                (rgb_l if x < split_x else rgb_r).append(rgb_values[idx])
                (gray_l if x < split_x else gray_r).append(gray_values[idx])

        avg_brightness = sum(gray_values) / len(gray_values) if gray_values else 128
        contrast = (max(gray_values) - min(gray_values)) if gray_values else 0

        return {
            "edge_density": round(_gradient_density(gray_values, w, h), 4),
            "edge_left": round(_gradient_density(gray_l, split_x, h), 4),
            "edge_right": round(_gradient_density(gray_r, w - split_x, h), 4),
            "color_fragments_left": _quant_colors(rgb_l),
            "color_fragments_right": _quant_colors(rgb_r),
            "color_fragments_total": _quant_colors(rgb_l) + _quant_colors(rgb_r),
            "avg_brightness": round(avg_brightness, 1),
            "contrast": contrast,
        }
    except Exception as e:
        print(f"    ⚠ PIL 指标计算失败 [{vid}]: {e}", flush=True)
        return None


def _parse_json_response(text: str) -> dict | None:
    """从 LLM 回复中提取 JSON。"""
    text = text.strip()
    m = re.search(r'```(?:json)?\s*([\s\S]*?)```', text)
    if m:
        text = m.group(1).strip()

    text = re.sub(r'^[^{]*', '', text, count=1)
    text = re.sub(r'[^}]*$', '', text, count=1)

    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        text = re.sub(r',\s*}', '}', text)
        text = re.sub(r',\s*]', ']', text)
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return None


def _format_views(n: int | float) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}K"
    return str(int(n))


def analyze_one(item: dict, system_prompt: str, cover_candidates: list[dict]) -> dict:
    """分析单张封面，返回结果。"""
    vid = item["vid"]
    title = item.get("title", "")

    thumb_path = TRAINING_DIR / "thumbnails" / f"{vid}.jpg"
    if thumb_path.exists():
        import base64
        data = thumb_path.read_bytes()
        b64 = base64.b64encode(data).decode("ascii")
        image_url = f"data:image/jpeg;base64,{b64}"
    else:
        image_url = f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"

    rank_group = item.get("rank_group", "unknown")
    daily_views = item.get("daily_views", 0)
    view_count = item.get("view_count", 0)
    age_days = item.get("age_days", 0)
    channel = item.get("channel", "")

    user_msg = (
        f"## 视频信息\n"
        f"- 标题: {title}\n"
        f"- 频道: {channel}\n"
        f"- 总播放量: {_format_views(view_count)}\n"
        f"- 日均播放量: {_format_views(daily_views)}\n"
        f"- 上线天数: {age_days} 天\n"
        f"- 数据分组: {rank_group}（{'日均播放量最高的视频' if rank_group == 'top' else '日均播放量最低的视频'}）\n\n"
        f"请分析这张封面。注意：你的评分应该基于封面本身的视觉质量，不要因为播放量高就给高分。"
    )

    cover_primary = cover_candidates[0]
    cover_model = str(cover_primary.get("model") or "")

    try:
        out, elapsed, usage = llm_chat_vision(
            cover_model,
            system_prompt,
            user_msg,
            image_url,
            max_tokens=DEFAULT_MAX_TOKENS,
            temperature=DEFAULT_TEMPERATURE,
            timeout=DEFAULT_TIMEOUT,
            base_url=cover_primary.get("base_url"),
            api_key=cover_primary.get("api_key"),
            candidates=cover_candidates,
        )

        parsed = _parse_json_response(out)
        if parsed:
            result = {
                "vid": vid,
                "status": "ok",
                "ai_analysis": parsed,
                "raw_response_length": len(out),
                "elapsed_sec": round(elapsed, 2),
                "model": str(usage.get("_used_model") or cover_model),
            }
        else:
            result = {
                "vid": vid,
                "status": "parse_error",
                "raw_response": out[:2000],
                "elapsed_sec": round(elapsed, 2),
                "model": str(usage.get("_used_model") or cover_model),
            }

    except Exception as e:
        result = {
            "vid": vid,
            "status": "error",
            "error": str(e)[:500],
        }

    # 保存数据集元信息到分析结果中
    result["dataset_meta"] = {
        "rank_group": rank_group,
        "daily_views": daily_views,
        "view_count": view_count,
        "age_days": age_days,
        "channel": channel,
        "title": title,
    }

    pil = _thumb_metrics(vid)
    if pil:
        result["pil_metrics"] = pil

    return result


def main():
    parser = argparse.ArgumentParser(description="封面训练批量分析")
    parser.add_argument("--limit", type=int, default=0, help="只分析前 N 个（0=全部）")
    parser.add_argument("--skip-existing", action="store_true", help="跳过已有分析结果的视频")
    parser.add_argument("--concurrency", type=int, default=DEFAULT_WORKERS, help="并发数（默认3，建议 2-3，最大 6）")
    parser.add_argument("--group", choices=["top", "bottom", "all"], default="all", help="只分析某个组")
    parser.add_argument("--model", type=str, default="", help="指定模型（如 gemini-3-free），不指定则用 cover stage 候选链")
    parser.add_argument("--round", type=str, default="", dest="round_name", help="训练轮次名（如 round2）")
    args = parser.parse_args()

    args.concurrency = normalize_workers(args.concurrency)

    global TRAINING_DIR, DATASET_PATH
    if args.round_name:
        TRAINING_DIR = DEFAULT_TRAINING_DIR / args.round_name
        DATASET_PATH = TRAINING_DIR / "dataset.json"

    if not DATASET_PATH.exists():
        print(f"❌ 数据集不存在: {DATASET_PATH}")
        print("   请先运行: python3 scripts/cover_training_ingest.py")
        sys.exit(1)

    dataset = json.loads(DATASET_PATH.read_text("utf-8"))
    videos = dataset.get("videos", [])

    if args.group != "all":
        videos = [v for v in videos if v.get("rank_group") == args.group]

    if args.limit > 0:
        videos = videos[:args.limit]

    if not PROMPT_PATH.exists():
        print(f"❌ 分析 prompt 不存在: {PROMPT_PATH}")
        sys.exit(1)
    system_prompt = PROMPT_PATH.read_text("utf-8")

    if args.model:
        from lib.llm_client import resolve_endpoint, load_model_settings
        settings = load_model_settings()
        # 查找模型对应的端点
        base_url, api_key = None, None
        for ep in settings.get("endpoints", []):
            base_url = ep.get("base_url", "")
            api_key = ep.get("api_key", "")
            break
        if not base_url:
            from lib.llm_client import get_llm_base_url, get_llm_api_key
            base_url = get_llm_base_url()
            api_key = get_llm_api_key()
        cover_candidates = [{"model": args.model, "base_url": base_url, "api_key": api_key}]
    else:
        cover_candidates = get_stage_candidates("cover")
        if not cover_candidates:
            model, base_url, api_key = get_stage_config("cover")
            cover_candidates = [{"model": model, "base_url": base_url, "api_key": api_key}]

    existing_vids: set[str] = set()
    if args.skip_existing:
        for p in TRAINING_DIR.glob("*.analysis.json"):
            existing_vids.add(p.stem.replace(".analysis", ""))

    todo = [v for v in videos if v["vid"] not in existing_vids]
    skipped = len(videos) - len(todo)
    if skipped > 0:
        print(f"  ⏭ 跳过已分析: {skipped} 个", flush=True)

    print(f"🚀 封面批量分析", flush=True)
    print(f"   待分析: {len(todo)} 个", flush=True)
    print(f"   模型: {cover_candidates[0].get('model', '?')}", flush=True)
    print(f"   并发: {args.concurrency}", flush=True)
    print(flush=True)

    results_summary = {"ok": 0, "parse_error": 0, "error": 0}
    start_time = time.time()

    def _process(item):
        r = analyze_one(item, system_prompt, cover_candidates)
        out_path = TRAINING_DIR / f"{r['vid']}.analysis.json"
        out_path.write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")
        return r

    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        futures = {pool.submit(_process, item): item for item in todo}
        for i, future in enumerate(as_completed(futures), 1):
            item = futures[future]
            try:
                r = future.result()
                status = r.get("status", "error")
                results_summary[status] = results_summary.get(status, 0) + 1

                group = item.get("rank_group", "?")
                if status == "ok":
                    grade = r.get("ai_analysis", {}).get("grade", "?")
                    score = r.get("ai_analysis", {}).get("total_score", "?")
                    print(f"  ✓ [{i}/{len(todo)}] {item['vid']} [{group}] → {grade} ({score}分) | {r.get('elapsed_sec', 0):.1f}s", flush=True)
                else:
                    print(f"  ⚠ [{i}/{len(todo)}] {item['vid']} [{group}] → {status}", flush=True)
            except Exception as e:
                print(f"  ❌ [{i}/{len(todo)}] {item['vid']} → {e}", flush=True)
                results_summary["error"] += 1

            if i % 10 == 0:
                elapsed = time.time() - start_time
                rate = i / elapsed * 60 if elapsed > 0 else 0
                remaining = (len(todo) - i) / rate if rate > 0 else 0
                print(f"    --- 进度: {i}/{len(todo)} | {rate:.1f}个/分 | 预计剩余 {remaining:.0f}分 ---", flush=True)

    elapsed_total = time.time() - start_time
    print(f"\n{'═' * 60}", flush=True)
    print(f"📊 分析完成 ({elapsed_total:.0f}s)", flush=True)
    print(f"   成功: {results_summary['ok']}", flush=True)
    print(f"   解析错误: {results_summary['parse_error']}", flush=True)
    print(f"   失败: {results_summary['error']}", flush=True)
    print(f"\n   结果保存在: {TRAINING_DIR}/*.analysis.json", flush=True)
    print(f"\n下一步: python3 scripts/cover_training_insight.py", flush=True)


if __name__ == "__main__":
    main()
