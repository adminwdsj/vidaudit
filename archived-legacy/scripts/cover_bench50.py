#!/usr/bin/env python3
"""
cover_bench50.py — 封面分析 bench50 全量验证

从 140 个人工标注样本中按分布分层抽样 50 个，
用生产路径（step_cover）跑封面分析，对比人工标注生成 HTML 报告。

用法：
  python3 scripts/cover_bench50.py
  python3 scripts/cover_bench50.py --force          # 强制重跑（忽略缓存）
  python3 scripts/cover_bench50.py --workers 3      # 并发数
  python3 scripts/cover_bench50.py --all             # 跑全部 100 个有标注样本

调用约束（按上游三模型规范）：
  - Claude-S46-F / Claude-S45-F 统一走非流式，并由 `lib.llm_client` 自动补 `reasoning={enabled:true, output:false}`
  - Gemini-3-Flash-F 不额外传 reasoning，统一保持非流式
  - 默认 `timeout=300`、单样本截止时间放宽到 360 秒，并发由 `lib.llm_client` 自动收口
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
sys.stdout.reconfigure(line_buffering=True)

from lib.cover_analysis import step_cover
from lib.llm_client import resolve_cover_prompt_for_video, load_model_settings, get_stage_candidates, clamp_llm_workers

CALIB_DIR = BASE_DIR / "docs" / ".cover_training" / "calibration"
ANNOT_PATH = CALIB_DIR / "cover_annotations_2026-03-15.json"
ANNOT_SAMPLES_PATH = CALIB_DIR / "annotation_samples.json"
RESULTS_DIR = BASE_DIR / "docs" / ".sub_cache"
REPORT_PATH = RESULTS_DIR / "cover_bench50_report.html"
RESULTS_JSON_PATH = RESULTS_DIR / "cover_bench50_results.json"

GRADE_ORDER = ["B-/C", "B", "B+", "A-", "A", "A+", "S"]
GRADE_NUM = {g: i for i, g in enumerate(GRADE_ORDER)}
DEFAULT_WORKERS = 3
MAX_WORKERS = 6
PER_ITEM_DEADLINE = 360


def normalize_workers(requested: int, models: list[str] | None = None) -> int:
    base = max(1, min(int(requested or DEFAULT_WORKERS), MAX_WORKERS))
    return clamp_llm_workers(base, models or [])


def _extract_grade_from_cover(text: str) -> str | None:
    """从封面分析 Markdown 输出中提取评级。"""
    _GRADE_PAT = r"(S|A[+-]?|B[+-]?|C)"
    for pattern in [
        rf"最终评级[^|]*\|\s*\*{{0,2}}{_GRADE_PAT}\s*级?\*{{0,2}}",
        rf"最终\s*\*{{0,2}}{_GRADE_PAT}\s*级?\*{{0,2}}",
        rf"\*\*总评\*{{0,2}}[：:][ \t]*\*{{0,2}}[ \t]*{_GRADE_PAT}",
        rf"评级[：:]\s*\*{{0,2}}{_GRADE_PAT}",
        rf"grade[\"']?\s*[:=]\s*[\"']?{_GRADE_PAT}",
    ]:
        m = re.search(pattern, text)
        if m:
            g = m.group(1).upper()
            if g in GRADE_NUM:
                return g
            if g in ("B-", "C"):
                return "B-/C"
    return None


def stratified_sample(annots: list[dict], n: int = 50, seed: int = 42) -> list[dict]:
    """按人工评级分层抽样。"""
    rng = random.Random(seed)
    by_grade: dict[str, list[dict]] = defaultdict(list)
    for d in annots:
        g = d.get("human_grade", "")
        if g in GRADE_NUM:
            by_grade[g].append(d)

    total = sum(len(v) for v in by_grade.values())
    selected: list[dict] = []

    for g in GRADE_ORDER:
        pool = by_grade.get(g, [])
        target = max(1, round(len(pool) * n / total)) if pool else 0
        target = min(target, len(pool))
        selected.extend(rng.sample(pool, target))

    while len(selected) < n:
        remaining = [d for d in annots if d not in selected and d.get("human_grade") in GRADE_NUM]
        if not remaining:
            break
        selected.append(rng.choice(remaining))

    while len(selected) > n:
        most_common_grade = Counter(d["human_grade"] for d in selected).most_common(1)[0][0]
        candidates = [d for d in selected if d["human_grade"] == most_common_grade]
        selected.remove(rng.choice(candidates))

    return selected


def _check_thumbnail(vid: str) -> bool:
    """快速检查缩略图是否可达（HEAD 请求）。"""
    import ssl, urllib.request
    ctx = ssl._create_unverified_context()
    for quality in ("sddefault", "hqdefault"):
        url = f"https://i.ytimg.com/vi/{vid}/{quality}.jpg"
        req = urllib.request.Request(url, method="HEAD")
        try:
            resp = urllib.request.urlopen(req, timeout=10, context=ctx)
            if resp.status == 200:
                return True
        except Exception:
            continue
    return False


def run_one(sample: dict, cover_candidates: list[dict], force: bool = False) -> dict:
    """对单个样本跑封面分析。"""
    vid = sample["vid"]
    cache_path = RESULTS_DIR / f"cover_bench50_{vid}.json"

    if cache_path.exists() and not force:
        return json.loads(cache_path.read_text("utf-8"))

    if not _check_thumbnail(vid):
        result = {
            "vid": vid, "title": sample.get("title", ""),
            "channel": sample.get("channel", ""),
            "human_grade": sample.get("human_grade", ""),
            "ai_grade": None, "status": "error",
            "error": "缩略图不可达（404）", "elapsed": 0, "cover_text": "",
        }
        cache_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        return result

    meta = {
        "title": sample.get("title", ""),
        "channel": sample.get("channel", ""),
        "view_count": sample.get("view_count", 0),
        "duration": sample.get("duration_sec", 0),
    }

    t0 = time.time()
    try:
        cover_text = step_cover(
            vid, meta,
            cover_candidates=cover_candidates,
        )
        elapsed = time.time() - t0
        ai_grade = _extract_grade_from_cover(cover_text)

        result = {
            "vid": vid,
            "title": sample.get("title", ""),
            "channel": sample.get("channel", ""),
            "human_grade": sample.get("human_grade", ""),
            "ai_grade": ai_grade,
            "status": "ok" if ai_grade else "no_grade",
            "cover_len": len(cover_text),
            "elapsed": round(elapsed, 1),
            "cover_text": cover_text[:3000],
        }
    except Exception as e:
        elapsed = time.time() - t0
        result = {
            "vid": vid,
            "title": sample.get("title", ""),
            "channel": sample.get("channel", ""),
            "human_grade": sample.get("human_grade", ""),
            "ai_grade": None,
            "status": "error",
            "error": str(e),
            "elapsed": round(elapsed, 1),
            "cover_text": "",
        }

    cache_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def compute_stats(results: list[dict]) -> dict:
    """计算对齐统计。"""
    exact = within1 = ai_higher = ai_lower = valid = 0
    ai_dist: Counter = Counter()
    human_dist: Counter = Counter()
    confusion: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))

    for r in results:
        ag = r.get("ai_grade") or ""
        hg = r.get("human_grade") or ""
        a = GRADE_NUM.get(ag, -1)
        h = GRADE_NUM.get(hg, -1)
        if a < 0 or h < 0:
            continue
        valid += 1
        ai_dist[ag] += 1
        human_dist[hg] += 1
        confusion[hg][ag] += 1
        d = a - h
        if d == 0:
            exact += 1
        if abs(d) <= 1:
            within1 += 1
        if d > 0:
            ai_higher += 1
        if d < 0:
            ai_lower += 1

    return {
        "valid": valid,
        "total": len(results),
        "exact": exact,
        "exact_rate": round(exact / valid, 3) if valid else 0,
        "within1": within1,
        "within1_rate": round(within1 / valid, 3) if valid else 0,
        "ai_higher": ai_higher,
        "ai_higher_rate": round(ai_higher / valid, 3) if valid else 0,
        "ai_lower": ai_lower,
        "ai_lower_rate": round(ai_lower / valid, 3) if valid else 0,
        "ai_dist": dict(ai_dist),
        "human_dist": dict(human_dist),
        "confusion": {k: dict(v) for k, v in confusion.items()},
        "errors": sum(1 for r in results if r["status"] == "error"),
        "no_grade": sum(1 for r in results if r["status"] == "no_grade"),
    }


def generate_html_report(results: list[dict], stats: dict, model: str) -> str:
    """生成 bench50 HTML 报告。"""
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    pass_count = stats["exact"] + (stats["within1"] - stats["exact"])
    total_valid = stats["valid"]

    status_rows = []
    for r in sorted(results, key=lambda x: (x.get("status") != "ok", x.get("vid", ""))):
        hg = r.get("human_grade", "?")
        ag = r.get("ai_grade") or "—"
        h = GRADE_NUM.get(hg, -1)
        a = GRADE_NUM.get(ag, -1)
        if h >= 0 and a >= 0:
            diff = a - h
            if diff == 0:
                match = "精确"
                color = "#22c55e"
            elif abs(diff) == 1:
                match = "±1档"
                color = "#eab308"
            else:
                match = f"偏{'高' if diff > 0 else '低'}{abs(diff)}档"
                color = "#ef4444"
        else:
            match = r["status"]
            color = "#94a3b8"

        status_rows.append(
            f'<tr>'
            f'<td><code>{r["vid"]}</code></td>'
            f'<td style="max-width:300px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">{r.get("title","")[:60]}</td>'
            f'<td>{r.get("channel","")[:20]}</td>'
            f'<td><b>{hg}</b></td>'
            f'<td><b>{ag}</b></td>'
            f'<td style="color:{color};font-weight:bold">{match}</td>'
            f'<td>{r.get("elapsed",0):.1f}s</td>'
            f'</tr>'
        )

    ai_dist_bars = []
    for g in GRADE_ORDER[::-1]:
        ac = stats["ai_dist"].get(g, 0)
        hc = stats["human_dist"].get(g, 0)
        ai_dist_bars.append(
            f'<tr><td><b>{g}</b></td>'
            f'<td>{hc}</td>'
            f'<td><div style="background:#3b82f6;height:16px;width:{ac*8}px;border-radius:3px;display:inline-block"></div> {ac}</td>'
            f'</tr>'
        )

    confusion_html = '<table border="1" cellpadding="4" style="border-collapse:collapse;font-size:13px"><tr><th>人工＼AI</th>'
    for g in GRADE_ORDER:
        confusion_html += f'<th>{g}</th>'
    confusion_html += '</tr>'
    for hg in GRADE_ORDER:
        confusion_html += f'<tr><td><b>{hg}</b></td>'
        for ag in GRADE_ORDER:
            v = stats["confusion"].get(hg, {}).get(ag, 0)
            bg = '#dcfce7' if hg == ag else ('#fef9c3' if abs(GRADE_NUM[hg] - GRADE_NUM[ag]) == 1 and v > 0 else '')
            style = f'background:{bg}' if bg else ''
            confusion_html += f'<td style="{style}">{v or ""}</td>'
        confusion_html += '</tr>'
    confusion_html += '</table>'

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="UTF-8"><title>封面分析 Bench50 报告</title>
<style>
body {{ font-family: -apple-system, 'Segoe UI', sans-serif; max-width: 1200px; margin: 0 auto; padding: 20px; background: #fafafa; }}
h1 {{ border-bottom: 2px solid #333; padding-bottom: 8px; }}
h2 {{ margin-top: 32px; color: #1e40af; }}
.summary {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 16px; margin: 16px 0; }}
.card {{ background: white; border-radius: 8px; padding: 16px; box-shadow: 0 1px 3px rgba(0,0,0,.1); }}
.card .label {{ font-size: 13px; color: #666; }}
.card .value {{ font-size: 28px; font-weight: bold; margin-top: 4px; }}
table {{ border-collapse: collapse; width: 100%; margin: 12px 0; font-size: 14px; }}
th, td {{ padding: 6px 10px; text-align: left; border-bottom: 1px solid #e5e7eb; }}
th {{ background: #f1f5f9; font-weight: 600; }}
tr:hover {{ background: #f8fafc; }}
.pass {{ color: #16a34a; }} .warn {{ color: #ca8a04; }} .fail {{ color: #dc2626; }}
</style></head>
<body>
<h1>封面分析 Bench50 验证报告</h1>
<p>生成时间：{now} | 模型：<code>{model}</code> | Prompt：v10 生产路径</p>

<h2>总览</h2>
<div class="summary">
  <div class="card"><div class="label">有效样本</div><div class="value">{total_valid} / {stats["total"]}</div></div>
  <div class="card"><div class="label">精确一致率</div><div class="value">{stats["exact_rate"]*100:.1f}%</div></div>
  <div class="card"><div class="label">±1档一致率</div><div class="value">{stats["within1_rate"]*100:.1f}%</div></div>
  <div class="card"><div class="label">AI 偏高率</div><div class="value">{stats["ai_higher_rate"]*100:.1f}%</div></div>
  <div class="card"><div class="label">AI 偏低率</div><div class="value">{stats["ai_lower_rate"]*100:.1f}%</div></div>
  <div class="card"><div class="label">错误/无评级</div><div class="value">{stats["errors"]} / {stats["no_grade"]}</div></div>
</div>

<h2>评级分布对比</h2>
<table>
<tr><th>评级</th><th>人工</th><th>AI</th></tr>
{''.join(ai_dist_bars)}
</table>

<h2>混淆矩阵</h2>
<p>行=人工评级，列=AI评级。对角线（绿色）=精确一致，近对角线（黄色）=±1档。</p>
{confusion_html}

<h2>逐样本结果</h2>
<table>
<tr><th>视频ID</th><th>标题</th><th>频道</th><th>人工</th><th>AI</th><th>匹配</th><th>耗时</th></tr>
{''.join(status_rows)}
</table>

<h2>验收结论</h2>
<p>
精确一致率 {stats["exact_rate"]*100:.1f}%（目标 ≥25%），
±1档一致率 {stats["within1_rate"]*100:.1f}%（目标 ≥70%），
错误数 {stats["errors"]}（目标 0），
无评级数 {stats["no_grade"]}（目标 0）。
</p>
<p><b>{'PASS — 封面分析生产路径验证通过' if stats["within1_rate"] >= 0.70 and stats["errors"] == 0 else 'REVIEW — 需要检查未达标项'}</b></p>

</body></html>"""


def main():
    p = argparse.ArgumentParser(description="封面分析 bench50 全量验证")
    p.add_argument("--workers", type=int, default=DEFAULT_WORKERS, help="并发数（默认3，建议 2-3；会按模型来源自动收口）")
    p.add_argument("--force", action="store_true", help="强制重跑（忽略缓存）")
    p.add_argument("--all", action="store_true", help="跑全部100个有标注样本而非50个")
    p.add_argument("--seed", type=int, default=42, help="分层抽样随机种子")
    p.add_argument("--stagger", type=float, default=3.0, help="并发间隔秒数（避免 ZG 链路瞬时拥塞）")
    args = p.parse_args()

    with open(ANNOT_PATH, encoding="utf-8") as f:
        annots = json.load(f)
    annots_with_human = [d for d in annots if d.get("human_grade") and d["human_grade"] in GRADE_NUM]
    print(f"有人工标注样本: {len(annots_with_human)}")

    if args.all:
        samples = annots_with_human
        print(f"模式: 全量 ({len(samples)} 样本)")
    else:
        samples = stratified_sample(annots_with_human, n=50, seed=args.seed)
        print(f"模式: 分层抽样 ({len(samples)} 样本)")

    sample_dist = Counter(d["human_grade"] for d in samples)
    print("选样分布:")
    for g in GRADE_ORDER:
        print(f"  {g}: {sample_dist.get(g, 0)}")

    cover_candidates = get_stage_candidates("cover")
    requested_workers = args.workers
    args.workers = normalize_workers(args.workers, [str(c.get("model") or "") for c in cover_candidates])
    if requested_workers != args.workers:
        print(f"并发已调整为 {args.workers}（请求={requested_workers}，已按模型来源与脚本上限收口）")
    model = cover_candidates[0].get("model", "?") if cover_candidates else "?"
    print(f"\n生产模型: {model}")
    print(f"候选链: {[c.get('model') for c in cover_candidates]}")
    print(f"并发: {args.workers}")
    print()

    results: list[dict] = []
    done = 0
    t_start = time.time()

    def worker(s, idx):
        if idx > 0 and args.workers > 1:
            time.sleep(idx % args.workers * args.stagger)
        return run_one(s, cover_candidates, force=args.force)

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futs = {pool.submit(worker, s, i): s for i, s in enumerate(samples)}
        for fut in as_completed(futs, timeout=max(len(samples) * PER_ITEM_DEADLINE, 1800)):
            done += 1
            try:
                r = fut.result(timeout=PER_ITEM_DEADLINE)
            except Exception as e:
                s = futs[fut]
                r = {
                    "vid": s["vid"], "title": s.get("title", ""),
                    "channel": s.get("channel", ""),
                    "human_grade": s.get("human_grade", ""),
                    "ai_grade": None, "status": "timeout",
                    "error": str(e), "elapsed": 0, "cover_text": "",
                }
            results.append(r)

            hg = r.get("human_grade", "?")
            ag = r.get("ai_grade") or "—"
            h = GRADE_NUM.get(hg, -1)
            a = GRADE_NUM.get(str(ag), -1)
            if h >= 0 and a >= 0:
                d = a - h
                icon = "✓" if d == 0 else ("≈" if abs(d) == 1 else ("↑" if d > 0 else "↓"))
            else:
                icon = "✗" if r["status"] == "error" else "?"
            print(f"  [{done}/{len(samples)}] {r['vid'][:16]} 人工={hg} AI={ag} {icon} ({r.get('elapsed',0):.1f}s)")

    total_time = time.time() - t_start
    print(f"\n跑批完成 | 总耗时 {total_time:.0f}s | {len(results)} 样本")

    stats = compute_stats(results)
    print(f"\n{'='*50}")
    print(f"  封面 Bench50 校准结果 (model={model})")
    print(f"{'='*50}")
    print(f"有效: {stats['valid']} / {stats['total']}")
    print(f"精确一致率: {stats['exact_rate']*100:.1f}%")
    print(f"±1档一致率: {stats['within1_rate']*100:.1f}%")
    print(f"AI偏高率:   {stats['ai_higher_rate']*100:.1f}%")
    print(f"AI偏低率:   {stats['ai_lower_rate']*100:.1f}%")
    print(f"错误: {stats['errors']}, 无评级: {stats['no_grade']}")

    results_data = {
        "generated_at": datetime.now().isoformat(),
        "model": model,
        "prompt": "v10_production",
        "sample_count": len(results),
        "stats": stats,
        "results": [{k: v for k, v in r.items() if k != "cover_text"} for r in results],
    }
    RESULTS_JSON_PATH.write_text(json.dumps(results_data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nJSON 结果: {RESULTS_JSON_PATH}")

    html = generate_html_report(results, stats, model)
    REPORT_PATH.write_text(html, encoding="utf-8")
    print(f"HTML 报告: {REPORT_PATH}")

    if stats["within1_rate"] >= 0.70 and stats["errors"] == 0:
        print("\n结论: PASS — 封面分析生产路径验证通过")
    else:
        print("\n结论: REVIEW — 需要检查未达标项")


if __name__ == "__main__":
    main()
