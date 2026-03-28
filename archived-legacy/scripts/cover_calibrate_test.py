#!/usr/bin/env python3
"""
cover_calibrate_test.py — 用指定 prompt 版本重跑标注样本，对比人工一致率

用法：
  python3 scripts/cover_calibrate_test.py --prompt v10 --model gemini-3-free
  python3 scripts/cover_calibrate_test.py --prompt v8 --model gemini-3-free --workers 5

调用约束（按上游三模型规范）：
  - Claude-S46-F / Claude-S45-F 统一非流式，并由 `lib.llm_client` 自动补 reasoning
  - Gemini-3-Flash-F 不额外传 reasoning，统一保持非流式
  - 默认 `max_tokens=8000`、`timeout=300`，单样本截止时间放宽到 360 秒
"""
from __future__ import annotations

import argparse
import base64
import json
import re
import ssl
import sys
import time
import io
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from lib.llm_client import llm_chat_vision, get_models

TRAINING_DIR = BASE_DIR / "docs" / ".cover_training"
CALIB_DIR = TRAINING_DIR / "calibration"
ANNOT_PATH = CALIB_DIR / "annotation_samples.json"

sys.stdout.reconfigure(line_buffering=True)

try:
    _ssl_ctx = ssl._create_unverified_context()
except Exception:
    _ssl_ctx = None

GRADE_NUM = {"B-/C": 1, "B": 2, "B+": 3, "A-": 4, "A": 5, "A+": 6, "S": 7}
GRADE_ORDER = ["B-/C", "B", "B+", "A-", "A", "A+", "S"]
DEFAULT_WORKERS = 3
MAX_WORKERS = 6
PER_ITEM_DEADLINE = 360
DEFAULT_MODEL = "Gemini-3-Flash"
DEFAULT_MAX_TOKENS = 8000
DEFAULT_TIMEOUT = 300
DEFAULT_TEMPERATURE = 0.3


def normalize_workers(value: int) -> int:
    return max(1, min(value, MAX_WORKERS))


TRAINING_PROMPT_TEMPLATE = """你是一个做了10年YouTube运营的封面设计专家。你正在分析大量封面样本，提炼"什么样的封面能让人点击"的规律。
目标受众是6-12岁小朋友。

请对这张封面缩略图做简明分析，按以下格式输出 **纯 JSON**（不要 markdown 代码块、不要多余文字）。

## JSON 字段说明

```json
{{
  "scores": {{
    "visual_hook": 0-2,
    "curiosity": 0-2,
    "emotion": 0-2,
    "clarity": 0-2,
    "click_contract": 0-2
  }},
  "total_score": 0-10,
  "grade": "S/A+/A/A-/B+/B/B-/C",
  "composition": "大脸型/对抗型/场景型/极简文字型/混合型",
  "dominant_colors": ["红", "蓝"],
  "subject_type": "单人角色/多人角色/建筑/动物/物品/文字/无明确主体",
  "expression_level": "极度夸张/夸张/普通/平淡/无表情/无人脸",
  "text_on_cover": true/false,
  "text_readable_mobile": true/false/null,
  "red_lines": {{
    "raw_screenshot": false,
    "mobile_blur": false,
    "visual_junk": false
  }},
  "spike_override": null 或 "升1档，原因：极端尺寸对比",
  "one_line": "一句话总结"
}}
```

{calibration_block}

## 评分标准

每个维度 0-2 分（允许 0.5 步进）：

| 维度 | 0分 | 1分（这才是正常的"好"） | 2分（极强，前 10-15%） |
|------|-----|----------------------|----------------------|
| **visual_hook** | 无焦点，截图感 | 有主体和基本构图，但不够抓眼 | 0.5秒极强抓眼且缩小后仍醒目 |
| **curiosity** | 平淡，看完没有问号 | 有一点想点，但不够狠 | 封面+标题联手制造强烈的"必须点进去" |
| **emotion** | 无反应 | 有一点情绪但不强烈 | 极强情绪爆发，一眼就冲击到 |
| **clarity** | 缩小后看不懂 | 能看懂 | 一眼就懂且信息层级分明 |
| **click_contract** | 割裂 | 标题封面弱关联 | 标题+封面形成强承诺 |

## 评级映射

S=9.5-10分, A+=8.5-9, A=7-8, A-=5.5-6.5, B+=4-5, B=2.5-3.5, B-/C=0-2

## 破格升级机制（稀缺操作，100张中最多5-8张）
如果封面有"让你发出哇的单一创意概念"（极端反差/视觉禁忌/可视化选择/概念新鲜感），
且常规分≥5分，可在 grade 字段升级1档。在 spike_override 字段说明原因。
注意：常规的"有磁力元素""有对抗""有怪物"不算破格，那些是少儿封面标配。
破格要求的是"哇/什么?!/没见过"级别的单点突破。
没有破格则 spike_override 设为 null。

## 注意事项

- 输出纯 JSON，不要任何前后缀
- 站在6-12岁小朋友视角判断吸引力
- 在 168×94 移动端小卡片尺寸下判断
- 禁止输出"看不到图"
"""

CALIBRATION_V10 = """## ⚠️ 评分校准规则（必读）

经人工标注 140 个封面校准，发现两个问题：1）AI 存在评分通胀；2）矫正后 AI 又"不敢给高分"，把大量封面挤在 A 级（7-8 分）。你必须同时避免这两个陷阱。

### 抗通胀规则
1. **2 分是稀缺品，但真正突出时必须给**——前 15% 水平给 2 分，"还不错"= 1 分
2. **1 分是正常的"好"**——大多数不错的封面每个维度 1 分左右
3. **鲜艳/清晰/构图完整 不加分**——这些是基础，不是优势
4. **普通微笑 ≠ 强情绪**——少儿高点击标准是"极度夸张"
5. **多角色合照 ≠ 冲突**——要有方向感和张力

### 期望分布
S≈0-3%, A+≈10-15%, A≈18-22%, A-≈20-25%, B+≈18-22%, B≈15-20%, B-/C≈3-5%

### 区分度提醒
- 如果大量封面都给了 A（7-8分），你可能在"安全港回避"——该高不高，该低不低
- A+ 和 A 的区别：A+ 有极端创意概念或多个维度达 2 分；A 是"各方面不错但没惊喜"

### 磁力元素加分
6-12 岁孩子对以下元素有天然高吸引力。封面如果**可视化**了这些元素（不只是标题提到），在好奇驱动和视觉钩子上向上校准：
恐龙/鲨鱼/蛇/怪物、岩浆/灾难、屎尿屁/搞笑禁忌、恐怖猎奇/鬼屋、流行IP（Skibidi/Poppy/CatNap/鱿鱼游戏）、巨物/极端数量（100层/1000个）、宝藏/钻石、监狱/逃脱、爆炸/TNT、变身/超能力
"""

CALIBRATION_V8 = ""


def parse_json(text: str) -> dict | None:
    text = text.strip()
    m = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if m:
        text = m.group(1).strip()
    text = re.sub(r"^[^{]*", "", text, count=1)
    text = re.sub(r"[^}]*$", "", text, count=1)
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        text = re.sub(r",\s*}", "}", text)
        text = re.sub(r",\s*]", "]", text)
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return None


def analyze_one(sample: dict, system_prompt: str, model: str) -> dict:
    vid = sample["vid"]
    title = sample.get("title", "")

    thumb_path = TRAINING_DIR / "thumbnails" / f"{vid}.jpg"
    for rnd in ["", "round2", "round3"]:
        p = TRAINING_DIR / rnd / "thumbnails" / f"{vid}.jpg" if rnd else thumb_path
        if p.exists():
            thumb_path = p
            break

    if thumb_path.exists():
        b64 = base64.b64encode(thumb_path.read_bytes()).decode("ascii")
        image_url = f"data:image/jpeg;base64,{b64}"
    else:
        image_url = f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"

    user_msg = f"标题: {title}\n\n请分析这张封面。"

    t0 = time.time()
    try:
        out, elapsed, usage = llm_chat_vision(
            model,
            system_prompt,
            user_msg,
            image_url=image_url,
            max_tokens=DEFAULT_MAX_TOKENS,
            temperature=DEFAULT_TEMPERATURE,
            timeout=DEFAULT_TIMEOUT,
        )
        parsed = parse_json(out)
        return {
            "vid": vid,
            "status": "ok" if parsed else "parse_error",
            "ai_analysis": parsed or {},
            "raw_len": len(out),
            "elapsed": round(time.time() - t0, 1),
        }
    except Exception as e:
        return {"vid": vid, "status": "error", "error": str(e), "elapsed": round(time.time() - t0, 1)}


def run(args):
    with open(ANNOT_PATH, encoding="utf-8") as f:
        samples = json.load(f)

    with open(args.annotations, encoding="utf-8") as f:
        annot_data = json.load(f)
    annot_map = {d["vid"]: d for d in annot_data if d.get("human_grade")}

    samples = [s for s in samples if s["vid"] in annot_map]
    print(f"标注样本: {len(samples)}")

    calib = CALIBRATION_V10 if args.prompt == "v10" else CALIBRATION_V8
    system_prompt = TRAINING_PROMPT_TEMPLATE.format(calibration_block=calib)

    model = args.model
    print(f"模型: {model}, Prompt: {args.prompt}")

    out_dir = CALIB_DIR / f"test_{args.prompt}"
    out_dir.mkdir(parents=True, exist_ok=True)

    results = []
    done = 0

    def worker(s):
        cached = out_dir / f"{s['vid']}.json"
        if cached.exists() and not args.force:
            with open(cached) as f:
                return json.load(f)
        r = analyze_one(s, system_prompt, model)
        with open(cached, "w") as f:
            json.dump(r, f, ensure_ascii=False, indent=2)
        return r

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futs = {pool.submit(worker, s): s for s in samples}
        for fut in as_completed(futs, timeout=max(len(samples) * PER_ITEM_DEADLINE, 1800)):
            done += 1
            try:
                r = fut.result(timeout=PER_ITEM_DEADLINE)
            except Exception as e:
                s = futs[fut]
                r = {"vid": s["vid"], "status": "timeout", "error": str(e), "elapsed": 0, "ai_analysis": {}}
            results.append(r)
            ai = r.get("ai_analysis", {})
            grade = ai.get("grade", "?")
            score = ai.get("total_score", "?")
            vid = r["vid"]
            hg = annot_map.get(vid, {}).get("human_grade", "?")
            status = "✓" if grade == hg else ("↑" if GRADE_NUM.get(str(grade), 0) > GRADE_NUM.get(str(hg), 0) else "↓")
            print(f"  [{done}/{len(samples)}] {vid} AI={grade}({score}) 人工={hg} {status} ({r.get('elapsed',0):.1f}s)")

    exact, within1, ai_higher, ai_lower, valid = 0, 0, 0, 0, 0
    from collections import Counter
    ai_dist = Counter()
    for r in results:
        ai = r.get("ai_analysis", {})
        ag = str(ai.get("grade", ""))
        vid = r["vid"]
        hg = annot_map.get(vid, {}).get("human_grade", "")
        a = GRADE_NUM.get(ag, -1)
        h = GRADE_NUM.get(hg, -1)
        if a < 0 or h < 0:
            continue
        valid += 1
        ai_dist[ag] += 1
        d = a - h
        if d == 0:
            exact += 1
        if abs(d) <= 1:
            within1 += 1
        if d > 0:
            ai_higher += 1
        if d < 0:
            ai_lower += 1

    print(f"\n{'='*50}")
    print(f"  {args.prompt} prompt 校准结果 (model={model})")
    print(f"{'='*50}")
    print(f"有效: {valid}")
    print(f"精确一致率: {exact/valid*100:.1f}%")
    print(f"±1档一致率: {within1/valid*100:.1f}%")
    print(f"AI偏高率:   {ai_higher/valid*100:.1f}%")
    print(f"AI偏低率:   {ai_lower/valid*100:.1f}%")
    print(f"\nAI评级分布:")
    for g in GRADE_ORDER[::-1]:
        c = ai_dist.get(g, 0)
        bar = "█" * c
        print(f"  {g:>4}: {c:>3} {bar}")

    summary = {
        "prompt": args.prompt,
        "model": model,
        "valid": valid,
        "exact_rate": round(exact / valid, 3) if valid else 0,
        "within1_rate": round(within1 / valid, 3) if valid else 0,
        "ai_higher_rate": round(ai_higher / valid, 3) if valid else 0,
        "ai_lower_rate": round(ai_lower / valid, 3) if valid else 0,
        "ai_dist": dict(ai_dist),
    }
    with open(CALIB_DIR / f"test_{args.prompt}_summary.json", "w") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print(f"\n结果已保存: {CALIB_DIR / f'test_{args.prompt}_summary.json'}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--prompt", default="v10", choices=["v8", "v10"])
    p.add_argument("--model", default=DEFAULT_MODEL)
    p.add_argument("--workers", type=int, default=DEFAULT_WORKERS, help="并发数（默认3，建议 2-3，最大 6）")
    p.add_argument("--force", action="store_true")
    p.add_argument("--annotations", default=str(CALIB_DIR / "annotation_samples.json"))
    args = p.parse_args()
    args.workers = normalize_workers(args.workers)
    run(args)


if __name__ == "__main__":
    main()
