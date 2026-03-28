#!/usr/bin/env python3
"""
封面训练洞察提炼：加载所有分析结果，统计 Top vs Bottom 差异，
调用 LLM 提炼规律，生成洞察报告 + 优化后的评分 prompt。

用法：
  python3 scripts/cover_training_insight.py
  python3 scripts/cover_training_insight.py --skip-llm   # 只做统计，不调用 LLM
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path
from statistics import mean, median, stdev

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from lib.llm_client import llm_chat, get_stage_config, get_stage_candidates, load_model_settings, get_llm_base_url, get_llm_api_key, resolve_endpoint


def resolve_text_model_candidates(preferred_model: str = "", stage_key: str = "step3") -> list[dict]:
    """解析洞察/蒸馏模型候选链。优先手动指定模型，否则走 step3 配置。"""
    if preferred_model:
        settings = load_model_settings()
        endpoints = settings.get("endpoints", []) if isinstance(settings, dict) else []
        if endpoints:
            first = endpoints[0]
            return [{
                "model": preferred_model,
                "endpoint": first.get("name", ""),
                "base_url": first.get("base_url", get_llm_base_url()),
                "api_key": first.get("api_key", get_llm_api_key()),
            }]
        return [{
            "model": preferred_model,
            "endpoint": "",
            "base_url": get_llm_base_url(),
            "api_key": get_llm_api_key(),
        }]

    candidates = get_stage_candidates(stage_key)
    if candidates:
        return candidates

    model, base_url, api_key = get_stage_config(stage_key)
    return [{"model": model, "base_url": base_url, "api_key": api_key}]

DEFAULT_TRAINING_DIR = BASE_DIR / "docs" / ".cover_training"
TRAINING_DIR = DEFAULT_TRAINING_DIR
DATASET_PATH = TRAINING_DIR / "dataset.json"
INSIGHT_PATH = TRAINING_DIR / "insight_report.md"
OPTIMIZED_PROMPT_PATH = BASE_DIR / "prompts" / "cover" / "analyst_generic_v9.md"

sys.stdout.reconfigure(line_buffering=True)


def _load_round_analyses(round_dir: Path) -> tuple[list[dict], list[dict]]:
    """加载单轮分析结果，按 rank_group 分组返回 (top_list, bottom_list)。"""
    dataset_path = round_dir / "dataset.json"
    if not dataset_path.exists():
        return [], []

    dataset = json.loads(dataset_path.read_text("utf-8"))
    videos = dataset.get("videos", [])
    vid_info = {v["vid"]: v for v in videos}

    top_results, bottom_results = [], []

    for path in sorted(round_dir.glob("*.analysis.json")):
        try:
            data = json.loads(path.read_text("utf-8"))
        except Exception:
            continue

        vid = data.get("vid", "")
        if data.get("status") != "ok":
            continue

        info = vid_info.get(vid, {})
        data["_meta"] = info

        group = info.get("rank_group", "")
        if group == "top":
            top_results.append(data)
        elif group == "bottom":
            bottom_results.append(data)

    return top_results, bottom_results


def load_all_analyses(merge_rounds: list[str] | None = None) -> tuple[list[dict], list[dict]]:
    """加载所有分析结果。如果 merge_rounds 非空，则合并多个轮次的数据。"""
    all_top, all_bottom = [], []
    seen_vids = set()

    dirs_to_scan = [DEFAULT_TRAINING_DIR]
    if merge_rounds:
        for rname in merge_rounds:
            rdir = DEFAULT_TRAINING_DIR / rname
            if rdir.exists() and rdir != DEFAULT_TRAINING_DIR:
                dirs_to_scan.append(rdir)

    for rdir in dirs_to_scan:
        t, b = _load_round_analyses(rdir)
        for item in t:
            vid = item.get("vid", "")
            if vid not in seen_vids:
                seen_vids.add(vid)
                all_top.append(item)
        for item in b:
            vid = item.get("vid", "")
            if vid not in seen_vids:
                seen_vids.add(vid)
                all_bottom.append(item)

    return all_top, all_bottom


def _safe_scores(item: dict) -> dict:
    ai = item.get("ai_analysis", {})
    scores = ai.get("scores", {})
    return {
        "visual_hook": scores.get("visual_hook", 0),
        "curiosity": scores.get("curiosity", 0),
        "emotion": scores.get("emotion", 0),
        "clarity": scores.get("clarity", 0),
        "click_contract": scores.get("click_contract", 0),
    }


def _safe_float_list(items: list[dict], key: str) -> list[float]:
    vals = []
    for item in items:
        v = item.get("pil_metrics", {}).get(key)
        if v is not None:
            try:
                vals.append(float(v))
            except (ValueError, TypeError):
                pass
    return vals


def _stat(values: list[float]) -> dict:
    if not values:
        return {"mean": 0, "median": 0, "std": 0, "min": 0, "max": 0, "n": 0}
    return {
        "mean": round(mean(values), 3),
        "median": round(median(values), 3),
        "std": round(stdev(values), 3) if len(values) > 1 else 0,
        "min": round(min(values), 3),
        "max": round(max(values), 3),
        "n": len(values),
    }


def _counter_pct(items: list[dict], field: str) -> list[tuple[str, float]]:
    c = Counter()
    total = 0
    for item in items:
        val = item.get("ai_analysis", {}).get(field)
        if val:
            c[str(val)] += 1
            total += 1
    return [(k, round(v / total * 100, 1)) for k, v in c.most_common()] if total else []


def _list_counter_pct(items: list[dict], field: str) -> list[tuple[str, float]]:
    c = Counter()
    total = len(items) or 1
    for item in items:
        vals = item.get("ai_analysis", {}).get(field, [])
        if isinstance(vals, list):
            for v in vals:
                c[str(v)] += 1
    return [(k, round(v / total * 100, 1)) for k, v in c.most_common(20)]


def _red_line_rate(items: list[dict]) -> dict[str, float]:
    if not items:
        return {}
    counts = Counter()
    for item in items:
        rl = item.get("ai_analysis", {}).get("red_lines", {})
        for k, v in rl.items():
            if v:
                counts[k] += 1
    return {k: round(v / len(items) * 100, 1) for k, v in counts.most_common()}


def compute_statistics(top: list[dict], bottom: list[dict]) -> dict:
    """计算 Top vs Bottom 的各项统计。"""
    dims = ["visual_hook", "curiosity", "emotion", "clarity", "click_contract"]
    pil_keys = ["edge_density", "color_fragments_total", "avg_brightness", "contrast"]

    score_stats = {}
    for dim in dims:
        top_vals = [_safe_scores(i)[dim] for i in top]
        bot_vals = [_safe_scores(i)[dim] for i in bottom]
        score_stats[dim] = {"top": _stat(top_vals), "bottom": _stat(bot_vals)}

    top_totals = [sum(_safe_scores(i).values()) for i in top]
    bot_totals = [sum(_safe_scores(i).values()) for i in bottom]
    score_stats["total_score"] = {"top": _stat(top_totals), "bottom": _stat(bot_totals)}

    pil_stats = {}
    for key in pil_keys:
        pil_stats[key] = {
            "top": _stat(_safe_float_list(top, key)),
            "bottom": _stat(_safe_float_list(bottom, key)),
        }

    return {
        "sample_size": {"top": len(top), "bottom": len(bottom)},
        "score_dimensions": score_stats,
        "pil_metrics": pil_stats,
        "composition": {
            "top": _counter_pct(top, "composition"),
            "bottom": _counter_pct(bottom, "composition"),
        },
        "subject_type": {
            "top": _counter_pct(top, "subject_type"),
            "bottom": _counter_pct(bottom, "subject_type"),
        },
        "expression_level": {
            "top": _counter_pct(top, "expression_level"),
            "bottom": _counter_pct(bottom, "expression_level"),
        },
        "text_on_cover": {
            "top": round(sum(1 for i in top if i.get("ai_analysis", {}).get("text_on_cover")) / max(len(top), 1) * 100, 1),
            "bottom": round(sum(1 for i in bottom if i.get("ai_analysis", {}).get("text_on_cover")) / max(len(bottom), 1) * 100, 1),
        },
        "red_line_rates": {
            "top": _red_line_rate(top),
            "bottom": _red_line_rate(bottom),
        },
        "strengths": {
            "top": _list_counter_pct(top, "strengths"),
            "bottom": _list_counter_pct(bottom, "strengths"),
        },
        "weaknesses": {
            "top": _list_counter_pct(top, "weaknesses"),
            "bottom": _list_counter_pct(bottom, "weaknesses"),
        },
        "grade_distribution": {
            "top": _counter_pct(top, "grade"),
            "bottom": _counter_pct(bottom, "grade"),
        },
    }


def format_stats_markdown(stats: dict) -> str:
    """将统计结果格式化为 Markdown。"""
    lines = []
    lines.append("# 封面训练数据统计分析\n")
    lines.append(f"样本量: Top {stats['sample_size']['top']} / Bottom {stats['sample_size']['bottom']}\n")

    lines.append("## 1. 五维评分对比\n")
    lines.append("| 维度 | Top 均分 | Top 中位 | Bottom 均分 | Bottom 中位 | 差距 |")
    lines.append("|------|---------|---------|------------|------------|------|")
    for dim in ["visual_hook", "curiosity", "emotion", "clarity", "click_contract", "total_score"]:
        d = stats["score_dimensions"].get(dim, {})
        t = d.get("top", {})
        b = d.get("bottom", {})
        gap = round(t.get("mean", 0) - b.get("mean", 0), 2)
        sign = "+" if gap > 0 else ""
        lines.append(f"| {dim} | {t.get('mean', 0)} | {t.get('median', 0)} | {b.get('mean', 0)} | {b.get('median', 0)} | {sign}{gap} |")

    lines.append("\n## 2. PIL 结构指标对比\n")
    lines.append("| 指标 | Top 均值 | Top 中位 | Bottom 均值 | Bottom 中位 |")
    lines.append("|------|---------|---------|------------|------------|")
    for key in ["edge_density", "color_fragments_total", "avg_brightness", "contrast"]:
        d = stats["pil_metrics"].get(key, {})
        t = d.get("top", {})
        b = d.get("bottom", {})
        lines.append(f"| {key} | {t.get('mean', 0)} | {t.get('median', 0)} | {b.get('mean', 0)} | {b.get('median', 0)} |")

    lines.append("\n## 3. 构图类型分布\n")
    lines.append("**Top:**")
    for name, pct in stats.get("composition", {}).get("top", []):
        lines.append(f"- {name}: {pct}%")
    lines.append("\n**Bottom:**")
    for name, pct in stats.get("composition", {}).get("bottom", []):
        lines.append(f"- {name}: {pct}%")

    lines.append("\n## 4. 主体类型分布\n")
    lines.append("**Top:**")
    for name, pct in stats.get("subject_type", {}).get("top", []):
        lines.append(f"- {name}: {pct}%")
    lines.append("\n**Bottom:**")
    for name, pct in stats.get("subject_type", {}).get("bottom", []):
        lines.append(f"- {name}: {pct}%")

    lines.append("\n## 5. 表情程度分布\n")
    lines.append("**Top:**")
    for name, pct in stats.get("expression_level", {}).get("top", []):
        lines.append(f"- {name}: {pct}%")
    lines.append("\n**Bottom:**")
    for name, pct in stats.get("expression_level", {}).get("bottom", []):
        lines.append(f"- {name}: {pct}%")

    lines.append("\n## 6. 封面文字使用率\n")
    tc = stats.get("text_on_cover", {})
    lines.append(f"- Top: {tc.get('top', 0)}%")
    lines.append(f"- Bottom: {tc.get('bottom', 0)}%")

    lines.append("\n## 7. 红线命中率\n")
    lines.append("**Top:**")
    for name, pct in stats.get("red_line_rates", {}).get("top", {}).items():
        lines.append(f"- {name}: {pct}%")
    if not stats.get("red_line_rates", {}).get("top"):
        lines.append("- (无)")
    lines.append("\n**Bottom:**")
    for name, pct in stats.get("red_line_rates", {}).get("bottom", {}).items():
        lines.append(f"- {name}: {pct}%")
    if not stats.get("red_line_rates", {}).get("bottom"):
        lines.append("- (无)")

    lines.append("\n## 8. 评级分布\n")
    lines.append("**Top:**")
    for name, pct in stats.get("grade_distribution", {}).get("top", []):
        lines.append(f"- {name}: {pct}%")
    lines.append("\n**Bottom:**")
    for name, pct in stats.get("grade_distribution", {}).get("bottom", []):
        lines.append(f"- {name}: {pct}%")

    lines.append("\n## 9. 优势关键词 Top 10\n")
    lines.append("**Top 组高频优势:**")
    for name, pct in stats.get("strengths", {}).get("top", [])[:10]:
        lines.append(f"- {name}: {pct}%")
    lines.append("\n**Bottom 组高频优势:**")
    for name, pct in stats.get("strengths", {}).get("bottom", [])[:10]:
        lines.append(f"- {name}: {pct}%")

    lines.append("\n## 10. 劣势关键词 Top 10\n")
    lines.append("**Top 组高频劣势:**")
    for name, pct in stats.get("weaknesses", {}).get("top", [])[:10]:
        lines.append(f"- {name}: {pct}%")
    lines.append("\n**Bottom 组高频劣势:**")
    for name, pct in stats.get("weaknesses", {}).get("bottom", [])[:10]:
        lines.append(f"- {name}: {pct}%")

    return "\n".join(lines)


def _pick_examples(items: list[dict], n: int = 5) -> list[dict]:
    """选取代表性样本摘要。"""
    examples = []
    for item in items[:n]:
        ai = item.get("ai_analysis", {})
        meta = item.get("_meta", {})
        examples.append({
            "vid": item.get("vid"),
            "title": meta.get("title", "")[:80],
            "daily_views": meta.get("daily_views", 0),
            "total_score": ai.get("total_score"),
            "grade": ai.get("grade"),
            "composition": ai.get("composition"),
            "expression_level": ai.get("expression_level"),
            "strengths": ai.get("strengths", []),
            "weaknesses": ai.get("weaknesses", []),
            "one_line": ai.get("one_line", ""),
        })
    return examples


def generate_insight_with_llm(stats: dict, top: list[dict], bottom: list[dict], preferred_model: str = "") -> str:
    """调用 LLM 根据统计数据 + 样本生成洞察报告。"""
    sorted_top = sorted(top, key=lambda x: x.get("_meta", {}).get("daily_views", 0), reverse=True)
    sorted_bottom = sorted(bottom, key=lambda x: x.get("_meta", {}).get("daily_views", 0))

    top_examples = _pick_examples(sorted_top, 8)
    bottom_examples = _pick_examples(sorted_bottom, 8)

    stats_md = format_stats_markdown(stats)

    system_prompt = (
        "你是一个资深的 YouTube 内容运营专家和封面设计顾问。\n"
        "你正在基于大量真实数据分析什么样的封面能带来高点击率。\n"
        "目标受众是 6-12 岁小朋友的 YouTube 频道。\n"
        "频道类型覆盖：游戏（Minecraft/Roblox/恐怖）、玩具开箱、手工DIY、动画、真人剧情、宠物、早教等少儿赛道。\n\n"
        "请基于以下统计数据和样本，输出一份完整的洞察报告。"
    )

    user_prompt = (
        "# 封面训练数据分析\n\n"
        "以下是对 YouTube 频道视频封面的统计分析结果。\n"
        "**Top 组** = 日均播放量最高的视频（好封面），**Bottom 组** = 日均播放量最低的视频（差封面）。\n\n"
        f"{stats_md}\n\n"
        "---\n\n"
        "## Top 组代表性样本\n\n"
        f"```json\n{json.dumps(top_examples, ensure_ascii=False, indent=2)}\n```\n\n"
        "## Bottom 组代表性样本\n\n"
        f"```json\n{json.dumps(bottom_examples, ensure_ascii=False, indent=2)}\n```\n\n"
        "---\n\n"
        "请输出以下内容（用 Markdown 格式）：\n\n"
        "## 一、核心发现（5-8 条）\n"
        "好封面和差封面之间最显著的差异是什么？用数据佐证。\n\n"
        "## 二、好封面的黄金法则（5-8 条）\n"
        "从数据中提炼出的、可复用的封面设计原则。每条配一个具体案例说明。\n\n"
        "## 三、差封面的常见陷阱（5-8 条）\n"
        "差封面最常犯的错误，以及为什么这些错误会降低点击率。\n\n"
        "## 四、PIL 结构指标的价值判断\n"
        "edge_density 和 color_fragments 指标与封面质量之间的真实关系是什么？\n"
        "当前阈值是否合理？有什么调整建议？\n\n"
        "## 五、评分体系优化建议\n"
        "基于数据，当前 5 维评分体系有哪些盲区？\n"
        "有没有应该增加的维度？各维度权重是否需要调整？\n"
        "红线规则是否需要修改？\n\n"
        "## 六、可行动的改进清单\n"
        "如果只能做 3 件事来提升封面质量，应该做什么？\n\n"
        "要求：\n"
        "- 用大白话，不要空话\n"
        "- 每条结论都必须有数据支撑\n"
        "- 具体、可操作\n"
    )

    candidates = resolve_text_model_candidates(preferred_model, stage_key="step3")

    primary = candidates[0]
    print(f"  🧠 调用 LLM 生成洞察报告... (模型: {primary.get('model', '?')})", flush=True)

    out, elapsed, usage = llm_chat(
        primary.get("model", ""),
        system_prompt,
        user_prompt,
        max_tokens=8000,
        temperature=0.3,
        timeout=300,
        base_url=primary.get("base_url"),
        api_key=primary.get("api_key"),
        candidates=candidates,
    )

    tokens = usage.get("total_tokens", "?")
    print(f"  ✅ 洞察报告生成完成 | {len(out)}字 | {elapsed:.1f}s | tokens: {tokens}", flush=True)
    return out


def generate_optimized_prompt_with_llm(stats: dict, insight_report: str, preferred_model: str = "") -> str:
    """调用 LLM 根据洞察报告生成优化后的评分 prompt。"""
    v8_path = BASE_DIR / "prompts" / "cover" / "analyst_generic_v8.md"
    current_prompt_path = v8_path if v8_path.exists() else BASE_DIR / "prompts" / "cover" / "analyst_generic.md"
    current_prompt = current_prompt_path.read_text("utf-8") if current_prompt_path.exists() else ""

    system_prompt = (
        "你是一个 prompt 工程专家，专门优化 AI 图片分析的提示词。\n"
        "你的任务是基于大量真实数据的洞察，改进封面评分提示词，让评分更准确。"
    )

    user_prompt = (
        "# 任务：优化封面评分提示词\n\n"
        "## 当前使用的提示词 (v8)\n\n"
        f"```\n{current_prompt}\n```\n\n"
        "## 基于真实数据的统计洞察\n\n"
        f"{insight_report}\n\n"
        "---\n\n"
        "请输出一个**完整的、可直接使用的**封面评分提示词 v9。\n\n"
        "要求：\n"
        "1. 保持 v8 的基本框架（角色设定、6维评分、红线机制、输出格式分为 Part1 评分卡 + Part2 分析报告）\n"
        "2. 根据数据洞察优化评分标准（比如调整维度权重、细化判定标准、增减红线）\n"
        "3. 把数据发现的规律融入判定标准中\n"
        "4. 这一轮数据覆盖了全球搜索（英文/印地语/阿拉伯语等多语言），评分标准需要适配不同文化背景的少儿内容\n"
        "5. 输出格式保持 Markdown，可直接作为 system prompt 使用\n"
        "6. 不要加任何前后说明，直接输出提示词内容\n"
    )

    candidates = resolve_text_model_candidates(preferred_model, stage_key="step3")

    primary = candidates[0]
    print(f"  🧠 调用 LLM 生成优化 prompt... (模型: {primary.get('model', '?')})", flush=True)

    out, elapsed, usage = llm_chat(
        primary.get("model", ""),
        system_prompt,
        user_prompt,
        max_tokens=8000,
        temperature=0.3,
        timeout=300,
        base_url=primary.get("base_url"),
        api_key=primary.get("api_key"),
        candidates=candidates,
    )

    tokens = usage.get("total_tokens", "?")
    print(f"  ✅ 优化 prompt 生成完成 | {len(out)}字 | {elapsed:.1f}s | tokens: {tokens}", flush=True)
    return out


def main():
    parser = argparse.ArgumentParser(description="封面训练洞察提炼")
    parser.add_argument("--skip-llm", action="store_true", help="只做统计分析，不调用 LLM")
    parser.add_argument("--model", type=str, default="", help="指定洞察模型（如 gpt-5.4）")
    parser.add_argument("--round", type=str, default="", dest="round_name", help="指定当前轮次输出目录")
    parser.add_argument("--merge-rounds", nargs="*", default=[], help="合并哪些轮次数据（如 round2 round3）")
    args = parser.parse_args()

    global TRAINING_DIR, DATASET_PATH, INSIGHT_PATH
    if args.round_name:
        TRAINING_DIR = DEFAULT_TRAINING_DIR / args.round_name
        DATASET_PATH = TRAINING_DIR / "dataset.json"
        INSIGHT_PATH = TRAINING_DIR / "insight_report.md"
        TRAINING_DIR.mkdir(parents=True, exist_ok=True)

    print("🚀 封面训练洞察提炼", flush=True)

    merge_list = args.merge_rounds if args.merge_rounds else ([args.round_name] if args.round_name else [])
    top, bottom = load_all_analyses(merge_rounds=merge_list if merge_list else None)
    print(f"   加载分析结果: Top {len(top)} / Bottom {len(bottom)}", flush=True)
    if merge_list:
        print(f"   合并轮次: {', '.join(['round1'] + merge_list)}", flush=True)

    if not top and not bottom:
        print("❌ 没有分析结果。请先运行: python3 scripts/cover_training_analyze.py")
        sys.exit(1)

    stats = compute_statistics(top, bottom)

    stats_json_path = TRAINING_DIR / "statistics.json"
    stats_json_path.write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"   统计数据已保存: {stats_json_path}", flush=True)

    stats_md = format_stats_markdown(stats)
    stats_md_path = TRAINING_DIR / "statistics.md"
    stats_md_path.write_text(stats_md, encoding="utf-8")
    print(f"   统计报告已保存: {stats_md_path}", flush=True)

    if args.skip_llm:
        print("\n⏭ 跳过 LLM 洞察生成（--skip-llm）", flush=True)
        print(f"\n统计报告: {stats_md_path}", flush=True)
        return

    insight_report = generate_insight_with_llm(stats, top, bottom, preferred_model=args.model)

    full_report = (
        "# 封面评分模型训练 — 洞察报告\n\n"
        f"> 生成时间: {time.strftime('%Y-%m-%d %H:%M')}\n"
        f"> 样本量: Top {len(top)} / Bottom {len(bottom)}\n\n"
        "---\n\n"
        f"{insight_report}\n\n"
        "---\n\n"
        "# 附录：统计数据\n\n"
        f"{stats_md}\n"
    )

    INSIGHT_PATH.write_text(full_report, encoding="utf-8")
    print(f"\n📄 洞察报告已保存: {INSIGHT_PATH}", flush=True)

    optimized_prompt = generate_optimized_prompt_with_llm(stats, insight_report, preferred_model=args.model)
    OPTIMIZED_PROMPT_PATH.write_text(optimized_prompt, encoding="utf-8")
    print(f"📄 优化 prompt 已保存: {OPTIMIZED_PROMPT_PATH}", flush=True)

    print(f"\n{'═' * 60}", flush=True)
    print("✅ 洞察提炼完成！", flush=True)
    print(f"   1. 洞察报告: {INSIGHT_PATH}", flush=True)
    print(f"   2. 优化 prompt: {OPTIMIZED_PROMPT_PATH}", flush=True)
    print(f"   3. 统计数据: {stats_json_path}", flush=True)
    print(f"\n下一步: 打开 cover_training_dashboard.html 查看可视化对比", flush=True)


if __name__ == "__main__":
    main()
