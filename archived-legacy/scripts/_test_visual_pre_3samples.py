#!/usr/bin/env python3
"""对 3 个遗留样本跑画面预评估 + ops 评分，验证 Step 1C-pre 效果。"""
import json, sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from lib.llm_client import llm_chat, format_count, format_duration
from lib.anchor_scores import compute_anchor_scores, format_anchor_scores
from lib.heatmap import load_heatmap_points
from scripts.ops_train_analyze import (
    build_ops_user_msg, build_visual_pre_user_msg, run_visual_pre,
    load_ops_prompt, parse_ops_scores, v6_grade, parse_v6_burst_block,
    VISUAL_PRE_PROMPT, CACHE_DIR,
)

TARGET_VIDS = ["8NBvKMbQqug", "7ahP8Mt8sFA", "AkyOS1_wWU4"]
MODEL = "Gemini-3-Flash"
DEFAULT_TIMEOUT = 300
DEFAULT_TEMPERATURE = 0.3
MIN_RESULT_LEN = 1500

EXPECTED = {
    "8NBvKMbQqug": "当前 C/B/A/B/C → 目标至少 A",
    "7ahP8Mt8sFA": "当前 B/A/A/A/A → 目标稳 A 冲 S",
    "AkyOS1_wWU4": "当前 SSS/SSS/SSS/S/SSS → 目标回落 A/B",
}


def run_one(vid: str):
    meta_path = CACHE_DIR / f"{vid}.meta.json"
    story_path = CACHE_DIR / f"{vid}.step1_story.md"
    data_path = CACHE_DIR / f"{vid}.step1_data.md"
    cover_path = CACHE_DIR / f"{vid}.step1_cover.md"

    if not meta_path.exists() or not story_path.exists() or not data_path.exists():
        print(f"  ❌ {vid}: 缺少必要文件")
        return

    meta = json.loads(meta_path.read_text("utf-8"))
    story_out = story_path.read_text("utf-8")
    data_out = data_path.read_text("utf-8")
    cover_out = cover_path.read_text("utf-8") if cover_path.exists() else ""
    anchors = compute_anchor_scores(vid, meta)

    title = meta.get("title", vid)
    print(f"\n{'='*60}")
    print(f"  {title} ({vid})")
    print(f"  预期: {EXPECTED.get(vid, '?')}")
    print(f"{'='*60}")

    # Step 1: 画面预评估
    print("\n  [Phase 1.5] 画面预评估...")
    visual_pre_out = run_visual_pre(vid, MODEL, meta, story_out, data_out, timeout=DEFAULT_TIMEOUT)
    if visual_pre_out:
        print(f"\n  --- 预评估输出 ---")
        for line in visual_pre_out.strip().splitlines():
            print(f"  | {line}")
        print(f"  --- end ---\n")
    else:
        print("  ⚠️ 预评估无输出\n")

    # Step 2: 运营综合评分
    print("  [Phase 2] 运营综合评分...")
    ops_prompt = load_ops_prompt("v3")
    user_msg = build_ops_user_msg(vid, meta, story_out, data_out, cover_out, anchors, visual_pre=visual_pre_out)

    try:
        ops_out, elapsed, usage = llm_chat(
            MODEL, ops_prompt, user_msg,
            max_tokens=8000,
            temperature=DEFAULT_TEMPERATURE,
            timeout=DEFAULT_TIMEOUT,
            min_result_len=MIN_RESULT_LEN,
        )
        print(f"    ✓ {len(ops_out)}字 | {elapsed:.1f}s | tokens: {usage.get('total_tokens', '?')}")
    except Exception as e:
        print(f"    ❌ LLM 失败: {e}")
        return

    # 解析评分
    scores = parse_ops_scores(ops_out, v6=True)
    burst = parse_v6_burst_block(ops_out)
    if burst.get("m1_score") is not None:
        scores["M1"] = float(burst["m1_score"])
    if burst.get("m2_score") is not None:
        scores["M2"] = float(burst["m2_score"])
    if burst.get("r1_score") is not None:
        scores["R1"] = float(burst["r1_score"])

    result = v6_grade(scores)

    print(f"\n  --- 评分结果 ---")
    print(f"  维度: G1={scores.get('G1','?')} G2={scores.get('G2','?')} B1={scores.get('B1','?')} R1={scores.get('R1','?')} M1={scores.get('M1','?')} M2={scores.get('M2','?')}")
    print(f"  基础分={result['base_score']} × 节奏={result['rhythm_factor']} × 爆发={result['burst_factor']} = 最终分={result['final_score']}")
    print(f"  评级: {result['grade']}" + (f" (门槛: {result['gate_reason']})" if result['gate_reason'] else ""))
    print(f"  预期: {EXPECTED.get(vid, '?')}")
    print(f"  --- end ---")


def main():
    print(f"\n{'#'*60}")
    print(f"  Step 1C-pre 画面预评估验证 — 3 个遗留样本")
    print(f"  模型: {MODEL}")
    print(f"{'#'*60}")

    for vid in TARGET_VIDS:
        run_one(vid)

    print(f"\n{'#'*60}")
    print(f"  验证完成")
    print(f"{'#'*60}\n")


if __name__ == "__main__":
    main()
