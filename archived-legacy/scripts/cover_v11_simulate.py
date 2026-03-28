#!/usr/bin/env python3
"""Phase 1.5 Task 1 — 封面 v11 公式纯数值模拟。

用已有样本的六维分数（或近似映射），搜索乘法公式的系数组合，
确认 top/bottom 组评级分离度。零 LLM 调用。

用法:
    python scripts/cover_v11_simulate.py
    python scripts/cover_v11_simulate.py --top-n 5   # 只打印前 5 个最优系数组合
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CALIB = ROOT / "docs" / ".cover_training" / "calibration"
ANNOTATION_PATH = CALIB / "annotation_samples.json"
HUMAN_GRADES_PATH = CALIB / "cover_annotations_2026-03-15.json"
V11_COLLECT_DIR = CALIB / "v11_collect"

GRADE_THRESHOLDS = [(9.0, "SSS"), (7.5, "S"), (6.0, "A"), (4.5, "B"), (3.0, "C")]
GRADE_ORDER = ["SSS", "S", "A", "B", "C", "D"]


def grade_from_score(score: float) -> str:
    for threshold, token in GRADE_THRESHOLDS:
        if score >= threshold:
            return token
    return "D"


def grade_idx(g: str) -> int:
    try:
        return GRADE_ORDER.index(g)
    except ValueError:
        return len(GRADE_ORDER) - 1


@dataclass
class Sample:
    vid: str
    truth_group: str
    daily_views: float = 0.0
    visual_hook: float = 0.0
    curiosity: float = 0.0
    emotion: float = 0.0
    conflict: float = 0.0
    mobile_clarity: float = 0.0
    click_contract: float = 0.0
    human_grade: str = ""
    source: str = ""


def _load_human_grades() -> dict[str, str]:
    """从 cover_annotations_2026-03-15.json 加载 vid -> human_grade 映射。"""
    if not HUMAN_GRADES_PATH.exists():
        return {}
    data = json.loads(HUMAN_GRADES_PATH.read_text("utf-8"))
    return {d["vid"]: d["human_grade"] for d in data if d.get("vid") and d.get("human_grade")}


def load_v11_samples() -> list[Sample]:
    """v11 采集的 20 样本，有完整 6 维。"""
    samples = []
    annotations = json.loads(ANNOTATION_PATH.read_text("utf-8"))
    ann_map = {d["vid"]: d for d in annotations if d.get("vid")}
    human_map = _load_human_grades()

    for p in sorted(V11_COLLECT_DIR.glob("collect_*.json")):
        data = json.loads(p.read_text("utf-8"))
        for row in data.get("rows", []):
            if not row.get("ok") or not row.get("parsed"):
                continue
            sc = row["parsed"]["scores"]
            ann = ann_map.get(row["vid"], {})
            samples.append(Sample(
                vid=row["vid"],
                truth_group=row.get("truth_group") or ann.get("_truth_group", ""),
                daily_views=row.get("daily_views") or ann.get("_daily_views", 0),
                visual_hook=sc.get("visual_hook", 0),
                curiosity=sc.get("curiosity", 0),
                emotion=sc.get("emotion", 0),
                conflict=sc.get("conflict", 0),
                mobile_clarity=sc.get("mobile_clarity", 0),
                click_contract=sc.get("click_contract", 0),
                human_grade=human_map.get(row["vid"], ""),
                source="v11",
            ))
    return samples


def load_legacy_samples() -> list[Sample]:
    """旧 99 样本，5 维。做近似映射：
    - emotion(旧 0-2) -> emotion=emotion*0.6, conflict=emotion*0.4 （粗略拆分）
    - clarity(旧 0-2) -> mobile_clarity = min(clarity/2, 1)
    """
    annotations = json.loads(ANNOTATION_PATH.read_text("utf-8"))
    human_map = _load_human_grades()
    samples = []
    for d in annotations:
        sc = d.get("ai_scores")
        if not sc:
            continue
        emo_raw = sc.get("emotion", 0)
        clarity_raw = sc.get("clarity", 0)
        samples.append(Sample(
            vid=d["vid"],
            truth_group=d.get("_truth_group", ""),
            daily_views=d.get("_daily_views", 0),
            visual_hook=sc.get("visual_hook", 0),
            curiosity=sc.get("curiosity", 0),
            emotion=emo_raw * 0.6,
            conflict=emo_raw * 0.4,
            mobile_clarity=min(clarity_raw / 2, 1.0),
            click_contract=sc.get("click_contract", 0),
            human_grade=human_map.get(d["vid"], ""),
            source="legacy_approx",
        ))
    return samples


def compute_score_v1(s: Sample, k_e: float, k_c: float) -> float:
    """原始方案：base = (hook+curiosity)/4 * 10, burst 乘法。"""
    base = (s.visual_hook + s.curiosity) / 4.0 * 10.0
    burst = 1.0 + (s.emotion - 1.0) * k_e + (s.conflict - 1.0) * k_c
    return min(base * max(burst, 0.5), 10.0)


def compute_score_v2(s: Sample, k_e: float, k_c: float) -> float:
    """方案 B：4 维全参与 base，门槛维度只做 cap。
    base = (hook + curiosity + emotion + conflict) / 8 * 10
    burst 不用了，改为"如果情绪+冲突同时 >= 1.5，给加成"。
    """
    raw = s.visual_hook + s.curiosity + s.emotion + s.conflict
    base = raw / 8.0 * 10.0
    high_burst = (s.emotion >= 1.5 and s.conflict >= 1.5)
    bonus = k_e if high_burst else 0.0
    return min(base + bonus, 10.0)


def compute_score_v3(s: Sample, k_e: float, k_c: float) -> float:
    """方案 C：底盘用全 4 维加权，爆发用 bounded 乘法。
    base = (hook*w1 + curiosity*w2 + emotion*w3 + conflict*w4) / 8 * 10
    burst = 1 + max(0, avg_burst_raw - 1) * k_e  (受限放大)
    """
    base = (s.visual_hook + s.curiosity) / 4.0 * 10.0
    burst_raw = (s.emotion + s.conflict) / 2.0
    burst = 1.0 + max(0, burst_raw - 1.0) * k_e
    burst = min(burst, 1.0 + k_c)  # cap 爆发系数上限
    return min(base * burst, 10.0)


def compute_score_v4(s: Sample, k_e: float, k_c: float) -> float:
    """方案 D：参照主线 ops v7 结构。
    base = (hook + curiosity) / 4 * 10   — 底盘
    rhythm_factor = 0.7 + (emotion / 2) * 0.3  — 情绪当"节奏"
    burst = 1.0 + max(0, conflict - 1) * k_e   — 冲突当爆发
    final = base * rhythm_factor * burst
    """
    base = (s.visual_hook + s.curiosity) / 4.0 * 10.0
    rhythm = 0.7 + (s.emotion / 2.0) * 0.3
    burst = 1.0 + max(0, s.conflict - 1.0) * k_e
    return min(base * rhythm * burst, 10.0)


def compute_score_v5(s: Sample, k_e: float, k_c: float) -> float:
    """方案 E：加权平均 + 爆发加分（非乘法）。
    base = (hook*2.5 + curiosity*2.5 + emotion*1.5 + conflict*1.5) / (2.5+2.5+1.5+1.5) * 10 / 2
    = 加权平均后标准化到 0-10
    burst_bonus = max(0, (emotion+conflict)/2 - 1) * k_e  — 爆发给加分而非乘法
    """
    weighted = (s.visual_hook * 2.5 + s.curiosity * 2.5 +
                s.emotion * 1.5 + s.conflict * 1.5)
    base = weighted / 8.0 * 10.0 / 2.0
    burst_avg = (s.emotion + s.conflict) / 2.0
    bonus = max(0, burst_avg - 1.0) * k_e
    return min(base + bonus, 10.0)


FORMULAS = {
    "v1_orig": compute_score_v1,
    "v2_4dim_bonus": compute_score_v2,
    "v3_bounded_burst": compute_score_v3,
    "v4_ops_style": compute_score_v4,
    "v5_weighted_additive": compute_score_v5,
}


def compute_score(s: Sample, k_e: float, k_c: float, formula: str = "v1_orig") -> float:
    return FORMULAS[formula](s, k_e, k_c)


def gate_cap(grade: str, s: Sample) -> str:
    if s.mobile_clarity == 0 or s.click_contract == 0:
        idx = max(grade_idx(grade), grade_idx("B"))
        return GRADE_ORDER[idx]
    if s.mobile_clarity + s.click_contract < 1.0:
        idx = max(grade_idx(grade), grade_idx("A"))
        return GRADE_ORDER[idx]
    return grade


@dataclass
class SimResult:
    k_e: float
    k_c: float
    top_avg_idx: float = 0.0
    bot_avg_idx: float = 0.0
    separation: float = 0.0
    top_grade_dist: dict = field(default_factory=dict)
    bot_grade_dist: dict = field(default_factory=dict)
    bot_leak_high: int = 0  # bottom 组被评为 S/SSS 的数量
    human_exact_rate: float = 0.0
    human_pm1_rate: float = 0.0


V10_TO_6TIER = {
    "S": "SSS", "A+": "S", "A": "A", "A-": "B",
    "B+": "B", "B": "C", "B-/C": "D", "B-": "D", "C": "D",
}


def simulate(samples: list[Sample], k_e: float, k_c: float, formula: str = "v1_orig") -> SimResult:
    top_indices = []
    bot_indices = []
    top_dist: dict[str, int] = {}
    bot_dist: dict[str, int] = {}
    bot_leak = 0
    exact = 0
    pm1 = 0
    human_total = 0

    for s in samples:
        score = compute_score(s, k_e, k_c, formula)
        grade = grade_from_score(score)
        grade = gate_cap(grade, s)
        idx = grade_idx(grade)

        if s.truth_group == "top":
            top_indices.append(idx)
            top_dist[grade] = top_dist.get(grade, 0) + 1
        elif s.truth_group == "bottom":
            bot_indices.append(idx)
            bot_dist[grade] = bot_dist.get(grade, 0) + 1
            if grade in ("SSS", "S"):
                bot_leak += 1

        if s.human_grade:
            mapped_human = V10_TO_6TIER.get(s.human_grade, s.human_grade)
            human_idx = grade_idx(mapped_human)
            human_total += 1
            if idx == human_idx:
                exact += 1
            if abs(idx - human_idx) <= 1:
                pm1 += 1

    top_avg = sum(top_indices) / max(len(top_indices), 1)
    bot_avg = sum(bot_indices) / max(len(bot_indices), 1)

    return SimResult(
        k_e=k_e,
        k_c=k_c,
        top_avg_idx=round(top_avg, 3),
        bot_avg_idx=round(bot_avg, 3),
        separation=round(bot_avg - top_avg, 3),
        top_grade_dist=top_dist,
        bot_grade_dist=bot_dist,
        bot_leak_high=bot_leak,
        human_exact_rate=round(exact / max(human_total, 1) * 100, 1),
        human_pm1_rate=round(pm1 / max(human_total, 1) * 100, 1),
    )


def grid_search(samples: list[Sample], formula: str = "v1_orig") -> list[SimResult]:
    results = []
    for k_e_x100 in range(0, 51, 2):  # 0.00 ~ 0.50, step 0.02
        for k_c_x100 in range(0, 51, 2):
            k_e = k_e_x100 / 100.0
            k_c = k_c_x100 / 100.0
            r = simulate(samples, k_e, k_c, formula)
            results.append(r)
    results.sort(key=lambda r: (-r.human_pm1_rate, -r.human_exact_rate, -r.separation, r.bot_leak_high))
    return results


def print_result(r: SimResult, rank: int = 0):
    prefix = f"#{rank}" if rank else ""
    print(f"  {prefix} k_e={r.k_e:.2f} k_c={r.k_c:.2f} | "
          f"分离度={r.separation:.3f} (top_avg={r.top_avg_idx:.2f} bot_avg={r.bot_avg_idx:.2f}) | "
          f"bot漏高={r.bot_leak_high} | "
          f"人工精确={r.human_exact_rate}% ±1档={r.human_pm1_rate}%")
    print(f"      top分布: {r.top_grade_dist}")
    print(f"      bot分布: {r.bot_grade_dist}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--top-n", type=int, default=5)
    ap.add_argument("--v11-only", action="store_true", help="只用 v11 采集的 20 样本")
    ap.add_argument("--formula", type=str, default="all", choices=["all"] + list(FORMULAS.keys()))
    args = ap.parse_args()

    v11 = load_v11_samples()
    legacy = load_legacy_samples()
    print(f"v11 样本: {len(v11)}, 旧样本(近似映射): {len(legacy)}")

    if args.v11_only:
        samples = v11
        print(f"-- 仅使用 v11 样本 ({len(samples)}) --")
    else:
        v11_vids = {s.vid for s in v11}
        merged = v11 + [s for s in legacy if s.vid not in v11_vids]
        samples = merged
        print(f"-- 合并去重后: {len(samples)} 样本 --")

    top_count = sum(1 for s in samples if s.truth_group == "top")
    bot_count = sum(1 for s in samples if s.truth_group == "bottom")
    human_count = sum(1 for s in samples if s.human_grade)
    print(f"top: {top_count}, bottom: {bot_count}, 有人工评级: {human_count}")

    formulas_to_test = list(FORMULAS.keys()) if args.formula == "all" else [args.formula]
    all_formula_results: dict[str, list[SimResult]] = {}

    for formula in formulas_to_test:
        print(f"\n{'='*60}")
        print(f"公式: {formula}")
        print(f"{'='*60}")
        results = grid_search(samples, formula)
        all_formula_results[formula] = results

        no_leak = [r for r in results if r.bot_leak_high == 0]
        pool = no_leak if len(no_leak) >= 3 else results
        print(f"  无 bot 漏高: {len(no_leak)}/{len(results)}")
        print(f"  前 {args.top_n} 个最优:")
        for i, r in enumerate(pool[:args.top_n], 1):
            print_result(r, i)

    print(f"\n{'='*60}")
    print("各公式最优对比汇总")
    print(f"{'='*60}")
    print(f"{'公式':>22} {'k_e':>5} {'k_c':>5} {'分离':>6} {'精确%':>6} {'±1%':>6} {'bot漏':>5}")

    summary_rows = []
    for formula, results in all_formula_results.items():
        no_leak = [r for r in results if r.bot_leak_high == 0]
        pool = no_leak if len(no_leak) >= 3 else results
        best = pool[0]
        print(f"{formula:>22} {best.k_e:>5.2f} {best.k_c:>5.2f} {best.separation:>6.3f} "
              f"{best.human_exact_rate:>5.1f}% {best.human_pm1_rate:>5.1f}% {best.bot_leak_high:>5}")
        summary_rows.append({
            "formula": formula, "k_e": best.k_e, "k_c": best.k_c,
            "separation": best.separation, "exact": best.human_exact_rate,
            "pm1": best.human_pm1_rate, "bot_leak": best.bot_leak_high,
            "top_dist": best.top_grade_dist, "bot_dist": best.bot_grade_dist,
        })

    overall_best_formula = max(summary_rows, key=lambda x: (x["pm1"], x["exact"], x["separation"]))
    print(f"\n总冠军: {overall_best_formula['formula']} "
          f"(±1档={overall_best_formula['pm1']}%, 精确={overall_best_formula['exact']}%)")

    best_f = overall_best_formula["formula"]
    best_ke = overall_best_formula["k_e"]
    best_kc = overall_best_formula["k_c"]

    print(f"\n===== {best_f} k_e={best_ke:.2f} k_c={best_kc:.2f} 逐样本明细 (前 30) =====")
    details = []
    for s in samples:
        score = compute_score(s, best_ke, best_kc, best_f)
        grade = grade_from_score(score)
        grade = gate_cap(grade, s)
        mapped_human = V10_TO_6TIER.get(s.human_grade, s.human_grade) if s.human_grade else ""
        details.append({
            "vid": s.vid, "group": s.truth_group, "score": round(score, 2),
            "grade": grade, "human": mapped_human, "src": s.source,
        })
    details.sort(key=lambda d: -d["score"])
    print(f"{'vid':>15} {'group':>7} {'score':>6} {'grade':>5} {'human':>5} {'src':>14}")
    for d in details[:30]:
        match_mark = "=" if d["grade"] == d["human"] else ("~" if d["human"] and abs(grade_idx(d["grade"]) - grade_idx(d["human"])) <= 1 else " ")
        print(f"{d['vid']:>15} {d['group']:>7} {d['score']:>6.2f} {d['grade']:>5} {d['human']:>5} {d['src']:>14} {match_mark}")

    out_path = CALIB / "v11_simulate_results.json"
    out_data = {
        "best_formula": best_f,
        "recommended": {"k_e": best_ke, "k_c": best_kc},
        "summary": summary_rows,
        "sample_details": details,
    }
    out_path.write_text(json.dumps(out_data, ensure_ascii=False, indent=2), "utf-8")
    print(f"\n结果已保存: {out_path}")


if __name__ == "__main__":
    main()
