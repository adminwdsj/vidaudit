#!/usr/bin/env python3
"""
cover_calibrate.py — 封面评级校准：对比人工标注 vs AI 评级

用法：
  python3 scripts/cover_calibrate.py annotations.json
  python3 scripts/cover_calibrate.py docs/.cover_training/calibration/cover_annotations_*.json
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

GRADE_ORDER = ["B-/C", "B", "B+", "A-", "A", "A+", "S"]
GRADE_NUM = {g: i for i, g in enumerate(GRADE_ORDER)}


def load_annotations(path: str) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return [d for d in data if d.get("human_grade")]


def grade_distance(g1: str, g2: str) -> int:
    a = GRADE_NUM.get(g1)
    b = GRADE_NUM.get(g2)
    if a is None or b is None:
        return -1
    return b - a


def analyze(items: list[dict]) -> dict:
    n = len(items)
    exact = 0
    within_1 = 0
    ai_higher = 0
    ai_lower = 0
    diffs = []
    confusion = {}

    for item in items:
        hg = item["human_grade"]
        ag = item.get("ai_grade", "")
        dist = grade_distance(hg, ag)
        if dist == -1:
            continue
        diffs.append(dist)
        if dist == 0:
            exact += 1
        if abs(dist) <= 1:
            within_1 += 1
        if dist > 0:
            ai_higher += 1
        if dist < 0:
            ai_lower += 1

        key = (hg, ag)
        confusion[key] = confusion.get(key, 0) + 1

    valid = len(diffs)
    if valid == 0:
        return {"error": "no valid pairs"}

    avg_diff = sum(diffs) / valid
    abs_diff = sum(abs(d) for d in diffs) / valid

    false_pos = [i for i in items if i.get("_truth_group") == "bottom"
                 and GRADE_NUM.get(i.get("human_grade", ""), 0) >= GRADE_NUM["A"]]
    false_neg = [i for i in items if i.get("_truth_group") == "top"
                 and GRADE_NUM.get(i.get("human_grade", ""), 9) <= GRADE_NUM["B+"]]

    human_grades = Counter(i["human_grade"] for i in items)
    ai_grades = Counter(i.get("ai_grade", "") for i in items)

    return {
        "total_annotated": n,
        "valid_pairs": valid,
        "exact_match": exact,
        "exact_rate": round(exact / valid, 3),
        "within_1_match": within_1,
        "within_1_rate": round(within_1 / valid, 3),
        "ai_higher_count": ai_higher,
        "ai_higher_rate": round(ai_higher / valid, 3),
        "ai_lower_count": ai_lower,
        "ai_lower_rate": round(ai_lower / valid, 3),
        "avg_diff": round(avg_diff, 2),
        "avg_abs_diff": round(abs_diff, 2),
        "human_grade_dist": dict(sorted(human_grades.items(), key=lambda x: -GRADE_NUM.get(x[0], 0))),
        "ai_grade_dist": dict(sorted(ai_grades.items(), key=lambda x: -GRADE_NUM.get(x[0], 0))),
        "label_noise_false_pos": len(false_pos),
        "label_noise_false_neg": len(false_neg),
        "confusion_top10": sorted(confusion.items(), key=lambda x: -x[1])[:10],
    }


def print_report(stats: dict, items: list[dict]):
    print("=" * 60)
    print("  封面评级校准报告")
    print("=" * 60)
    print(f"\n标注数: {stats['total_annotated']}  有效对比: {stats['valid_pairs']}")
    print(f"\n{'指标':<20} {'值':<15} 说明")
    print("-" * 60)
    print(f"{'精确一致率':<18} {stats['exact_rate']*100:>5.1f}%{'':>8} 人工=AI 完全一样")
    print(f"{'±1档一致率':<18} {stats['within_1_rate']*100:>5.1f}%{'':>8} 差距在1档以内")
    print(f"{'AI偏高率':<19} {stats['ai_higher_rate']*100:>5.1f}%{'':>8} AI评级 > 人工评级")
    print(f"{'AI偏低率':<19} {stats['ai_lower_rate']*100:>5.1f}%{'':>8} AI评级 < 人工评级")
    print(f"{'平均偏差':<19} {stats['avg_diff']:>+5.2f}{'':>9} >0 表示 AI 系统性偏高")
    print(f"{'平均绝对偏差':<17} {stats['avg_abs_diff']:>5.2f}{'':>9} 越小越好（0=完美）")

    print(f"\n标签噪声检测:")
    print(f"  Bottom 你评为 A 及以上: {stats['label_noise_false_pos']} 个（封面好但播放差）")
    print(f"  Top 你评为 B+ 及以下:  {stats['label_noise_false_neg']} 个（封面差但播放好）")

    print(f"\n人工评级分布:")
    for g in GRADE_ORDER[::-1]:
        c = stats["human_grade_dist"].get(g, 0)
        bar = "█" * c
        print(f"  {g:>4}: {c:>3} {bar}")

    print(f"\nAI评级分布:")
    for g in GRADE_ORDER[::-1]:
        c = stats["ai_grade_dist"].get(g, 0)
        bar = "█" * c
        print(f"  {g:>4}: {c:>3} {bar}")

    print(f"\n人工 vs AI 混淆矩阵 (Top 10):")
    print(f"  {'人工':<6} {'AI':<6} {'数量'}")
    for (hg, ag), cnt in stats["confusion_top10"]:
        marker = " ✓" if hg == ag else (" ↑" if GRADE_NUM.get(ag, 0) > GRADE_NUM.get(hg, 0) else " ↓")
        print(f"  {hg:<6} {ag:<6} {cnt}{marker}")

    worst_ai_high = sorted(
        [i for i in items if grade_distance(i["human_grade"], i.get("ai_grade", "")) >= 2],
        key=lambda x: -grade_distance(x["human_grade"], x.get("ai_grade", "")),
    )[:5]
    worst_ai_low = sorted(
        [i for i in items if grade_distance(i["human_grade"], i.get("ai_grade", "")) <= -2],
        key=lambda x: grade_distance(x["human_grade"], x.get("ai_grade", "")),
    )[:5]

    if worst_ai_high:
        print(f"\nAI 最严重高估（差 ≥2 档）:")
        for i in worst_ai_high:
            d = grade_distance(i["human_grade"], i.get("ai_grade", ""))
            print(f"  人工={i['human_grade']:<4} AI={i.get('ai_grade','?'):<4} (+{d}) | {i.get('title','')[:50]}")
            if i.get("human_note"):
                print(f"    备注: {i['human_note']}")

    if worst_ai_low:
        print(f"\nAI 最严重低估（差 ≥2 档）:")
        for i in worst_ai_low:
            d = grade_distance(i["human_grade"], i.get("ai_grade", ""))
            print(f"  人工={i['human_grade']:<4} AI={i.get('ai_grade','?'):<4} ({d}) | {i.get('title','')[:50]}")
            if i.get("human_note"):
                print(f"    备注: {i['human_note']}")

    print("\n" + "=" * 60)


def main():
    if len(sys.argv) < 2:
        print("用法: python3 scripts/cover_calibrate.py <annotations.json>")
        print("  导出标注结果后运行此脚本")
        sys.exit(1)

    path = sys.argv[1]
    items = load_annotations(path)
    if not items:
        print(f"未找到有效标注数据: {path}")
        sys.exit(1)

    stats = analyze(items)
    print_report(stats, items)

    out_path = Path(path).with_suffix(".calibration.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"stats": stats, "items": items}, f, ensure_ascii=False, indent=2, default=str)
    print(f"\n详细结果已保存: {out_path}")


if __name__ == "__main__":
    main()
