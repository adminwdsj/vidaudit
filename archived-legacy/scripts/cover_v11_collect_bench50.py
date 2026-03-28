#!/usr/bin/env python3
"""对 bench50 全部 50 个样本采集 v11 六维分数。

跳过已有 v11 数据的样本，只采集缺失的。
每条之间由 llm_client 的全局冷却自动控制间隔。

用法:
    python scripts/cover_v11_collect_bench50.py
    python scripts/cover_v11_collect_bench50.py --dry-run   # 只列出待采样本
"""
from __future__ import annotations

import argparse
import json
import re
import time
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from lib.cover_analysis import _format_structural_metrics_for_cover
from lib.llm_client import (
    get_stage_candidates,
    llm_chat_vision,
    load_title,
    resolve_cover_prompt_for_video,
)

CALIB = ROOT / "docs" / ".cover_training" / "calibration"
V11_DIR = CALIB / "v11_collect"
V11_DIR.mkdir(parents=True, exist_ok=True)
BENCH50_RESULTS = ROOT / "docs" / ".sub_cache" / "cover_bench50_results.json"
ANNOTATION_PATH = CALIB / "annotation_samples.json"

SYSTEM_V11 = '''你是少儿视频封面评审专家。目标受众6-12岁。
请基于封面图+标题+（如有）开头字幕，按"6维评分"输出。

必须输出以下两段：

1) 一个JSON块（必须可被json.loads解析）
用下面结构，字段名必须一致：
{
  "scores": {
    "visual_hook": 0-2,
    "curiosity": 0-2,
    "emotion": 0-2,
    "conflict": 0-2,
    "mobile_clarity": 0-1,
    "click_contract": 0-1
  },
  "notes": {
    "visual_hook": "一句话",
    "curiosity": "一句话",
    "emotion": "一句话",
    "conflict": "一句话",
    "mobile_clarity": "一句话",
    "click_contract": "一句话"
  }
}

2) 一个markdown评分表（方便人工读）

规则：
- 分数只能用 0,0.5,1,1.5,2（2分维）和 0,0.5,1（1分维）
- 不要输出与任务无关内容
- 不要输出emoji
'''

JSON_BLOCK_RE = re.compile(
    r'\{\s*"scores"\s*:\s*\{.*?\}\s*,\s*"notes"\s*:\s*\{.*?\}\s*\}', re.S
)
NEEDED_KEYS = ["visual_hook", "curiosity", "emotion", "conflict", "mobile_clarity", "click_contract"]


def _extract_json(text: str) -> dict | None:
    if not text:
        return None
    m = JSON_BLOCK_RE.search(text)
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
    except Exception:
        return None
    s = obj.get("scores", {})
    if not all(k in s for k in NEEDED_KEYS):
        return None
    return obj


def _load_already_collected() -> set[str]:
    collected = set()
    for p in V11_DIR.glob("collect_*.json"):
        data = json.loads(p.read_text("utf-8"))
        for row in data.get("rows", []):
            if row.get("ok") and row.get("parsed"):
                collected.add(row["vid"])
    return collected


def _load_bench50_vids() -> list[dict]:
    data = json.loads(BENCH50_RESULTS.read_text("utf-8"))
    return data.get("results", [])


def _load_annotations_map() -> dict[str, dict]:
    data = json.loads(ANNOTATION_PATH.read_text("utf-8"))
    return {d["vid"]: d for d in data if d.get("vid")}


def run_one(vid: str, ann: dict, cover_candidates: list[dict]) -> dict:
    title = load_title(vid) or ann.get("title", "")
    meta = {
        "title": title,
        "channel": ann.get("channel", ""),
        "view_count": ann.get("_daily_views", 0),
        "duration": 0,
    }
    prompt_text, profile, prompt_name = resolve_cover_prompt_for_video(title, meta)
    struct_info = _format_structural_metrics_for_cover(vid, profile)

    user_msg = (
        f"## 视频信息\n"
        f"- 标题: {title}\n"
        f"- 频道: {meta.get('channel','')}\n"
        f"- 封面路由: {profile}\n"
        f"- 参考提示词: {prompt_name}\n\n"
    )
    if struct_info:
        user_msg += struct_info + "\n\n"
    user_msg += "请按6维评分输出JSON+表格。"

    thumb_url = f"https://i.ytimg.com/vi/{vid}/sddefault.jpg"
    primary = cover_candidates[0]
    out, elapsed, usage = llm_chat_vision(
        str(primary.get("model") or ""),
        SYSTEM_V11,
        user_msg,
        thumb_url,
        max_tokens=8000,
        temperature=0.2,
        timeout=300,
        base_url=primary.get("base_url"),
        api_key=primary.get("api_key"),
        candidates=cover_candidates,
    )
    parsed = _extract_json(out)
    return {
        "vid": vid,
        "title": title,
        "truth_group": ann.get("_truth_group", ""),
        "daily_views": ann.get("_daily_views", 0),
        "elapsed_sec": round(elapsed, 1),
        "tokens": usage.get("total_tokens", 0),
        "used_model": usage.get("_used_model") or primary.get("model"),
        "raw_text": out,
        "parsed": parsed,
        "ok": parsed is not None,
        "collected_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    bench50 = _load_bench50_vids()
    ann_map = _load_annotations_map()
    already = _load_already_collected()

    to_collect = []
    for item in bench50:
        vid = item["vid"]
        if vid not in already:
            to_collect.append(vid)

    print(f"bench50 总计: {len(bench50)}")
    print(f"已有 v11 数据: {len(already & {i['vid'] for i in bench50})}")
    print(f"待采集: {len(to_collect)}")

    if args.dry_run:
        for v in to_collect:
            ann = ann_map.get(v, {})
            print(f"  {v}  {ann.get('_truth_group','?'):>7}  {ann.get('title','')[:50]}")
        return

    cover_candidates = get_stage_candidates("cover")
    ts = time.strftime("%Y%m%d_%H%M%S")
    out_json = V11_DIR / f"collect_bench50_{ts}.json"

    rows = []
    ok_count = 0
    fail_count = 0
    start_time = time.time()

    for i, vid in enumerate(to_collect, 1):
        ann = ann_map.get(vid, {})
        group = ann.get("_truth_group", "?")
        print(f"[{i}/{len(to_collect)}] {vid} ({group})", flush=True)
        try:
            row = run_one(vid, ann, cover_candidates)
            rows.append(row)
            if row["ok"]:
                ok_count += 1
                sc = row["parsed"]["scores"]
                total = sum(sc.values())
                print(f"  -> ok  {row['used_model']}  {row['elapsed_sec']}s  "
                      f"sum={total:.1f}  hook={sc['visual_hook']} cur={sc['curiosity']} "
                      f"emo={sc['emotion']} con={sc['conflict']} "
                      f"cla={sc['mobile_clarity']} click={sc['click_contract']}",
                      flush=True)
            else:
                fail_count += 1
                print(f"  -> FAIL  解析失败  {row['elapsed_sec']}s", flush=True)
        except Exception as e:
            fail_count += 1
            rows.append({"vid": vid, "truth_group": group, "ok": False, "error": str(e)})
            print(f"  -> ERROR  {e}", flush=True)

        if i % 10 == 0:
            elapsed_min = (time.time() - start_time) / 60
            print(f"--- 进度: {i}/{len(to_collect)}  ok={ok_count} fail={fail_count}  "
                  f"耗时 {elapsed_min:.1f}min ---", flush=True)

    summary = {
        "total": len(rows),
        "ok": ok_count,
        "failed": fail_count,
        "rows": rows,
    }
    out_json.write_text(json.dumps(summary, ensure_ascii=False, indent=2), "utf-8")
    elapsed_total = (time.time() - start_time) / 60
    print(f"\n完成: ok={ok_count}, fail={fail_count}, 耗时 {elapsed_total:.1f}min")
    print(f"保存: {out_json}")


if __name__ == "__main__":
    main()
