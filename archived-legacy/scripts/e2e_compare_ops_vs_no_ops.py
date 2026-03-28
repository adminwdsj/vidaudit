#!/usr/bin/env python3
"""
Step 3 有 ops / 无 ops 端到端烟雾脚本。

目标：
1. 只复用已经固定的 story / data / cover / meta / heatmap / ops 材料
2. 仅重跑 Step 3 蒸馏本体，不重跑上游 Step 1A / 1B / Cover / 1C
3. 为同一视频产出两版 Step 3：with_ops / no_ops
4. 输出一份可复盘的 smoke summary.json

用法示例：
  python3 scripts/e2e_compare_ops_vs_no_ops.py
  python3 scripts/e2e_compare_ops_vs_no_ops.py --sample 10 --workers 2
  python3 scripts/e2e_compare_ops_vs_no_ops.py --dry-run
  python3 scripts/e2e_compare_ops_vs_no_ops.py eMekNbFFTdI 7ahP8Mt8sFA
  python3 scripts/e2e_compare_ops_vs_no_ops.py --allow-missing-cover --sample 20
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from lib.anchor_scores import compute_anchor_scores
from lib.common_utils import atomic_write_json
from lib.pipeline_guard import CACHE_DIR
from pipeline import _primary_candidate, _write_step3_compare_output, step3_distill

TRAINING_DIR = BASE_DIR / "docs" / ".replay_training"
READY_PATH = TRAINING_DIR / "training_ready.json"
OPS_RESULTS_DIR = TRAINING_DIR / "analysis_ops"
OUT_DIR = TRAINING_DIR / "analysis_step3"
DEFAULT_WORKERS = 2
MAX_WORKERS = 4


def normalize_workers(value: int) -> int:
    return max(1, min(value, MAX_WORKERS))


def model_tag(model: str) -> str:
    return str(model or "").replace("/", "-").replace(" ", "_")


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8").strip()


def load_training_ready() -> list[dict]:
    payload = read_json(READY_PATH)
    return list(payload.get("videos") or [])


def build_ops_sources(ops_model: str) -> dict[str, Path]:
    tagged_dir = OPS_RESULTS_DIR / model_tag(ops_model)
    mapping: dict[str, Path] = {}
    if not tagged_dir.exists():
        return mapping
    for path in tagged_dir.glob("*.ops_analysis.json"):
        vid = path.name.replace(".ops_analysis.json", "")
        mapping[vid] = path
    return mapping


def discover_candidates(ops_model: str, require_cover: bool) -> list[dict]:
    ready_videos = load_training_ready()
    ops_sources = build_ops_sources(ops_model)
    files = set(p.name for p in CACHE_DIR.iterdir())

    candidates: list[dict] = []
    for item in ready_videos:
        vid = str(item.get("vid") or "").strip()
        if not vid:
            continue
        if not item.get("has_heatmap"):
            continue

        has_story = f"{vid}.step1_story.md" in files
        has_data = f"{vid}.step1_data.md" in files
        has_meta = f"{vid}.meta.json" in files
        has_heatmap = f"{vid}.heatmap.json" in files
        has_cover = f"{vid}.step1_cover.md" in files
        has_ops_cache = f"{vid}.step1_ops.md" in files
        has_ops_analysis = vid in ops_sources

        if not (has_story and has_data and has_meta and has_heatmap):
            continue
        if require_cover and not has_cover:
            continue
        if not (has_ops_cache or has_ops_analysis):
            continue

        candidates.append(
            {
                "vid": vid,
                "title": item.get("title", vid),
                "round": item.get("round", ""),
                "rank_group": item.get("rank_group", "unknown"),
                "has_cover": has_cover,
                "ops_source": "cache" if has_ops_cache else "analysis_ops",
                "daily_views": item.get("daily_views"),
                "duration": item.get("duration"),
            }
        )
    return candidates


def stratified_sample(candidates: list[dict], sample_size: int, seed: int) -> list[dict]:
    if sample_size <= 0 or sample_size >= len(candidates):
        return list(candidates)

    rng = random.Random(seed)
    groups: dict[str, list[dict]] = {}
    for item in candidates:
        key = str(item.get("rank_group") or "unknown")
        groups.setdefault(key, []).append(item)

    for items in groups.values():
        rng.shuffle(items)

    selected: list[dict] = []
    leftovers: list[dict] = []
    group_keys = sorted(groups)
    per_group = max(1, sample_size // max(len(group_keys), 1))

    for key in group_keys:
        items = groups[key]
        take = min(per_group, len(items))
        selected.extend(items[:take])
        leftovers.extend(items[take:])

    if len(selected) < sample_size:
        rng.shuffle(leftovers)
        selected.extend(leftovers[: sample_size - len(selected)])

    return selected[:sample_size]


def pick_explicit_videos(requested_vids: list[str], candidates: list[dict]) -> tuple[list[dict], list[str]]:
    candidate_map = {item["vid"]: item for item in candidates}
    selected: list[dict] = []
    missing: list[str] = []
    for vid in requested_vids:
        if vid in candidate_map:
            selected.append(candidate_map[vid])
        else:
            missing.append(vid)
    return selected, missing


def resolve_ops_text(vid: str, ops_model: str, materialize_cache: bool = True) -> tuple[str, str]:
    cache_path = CACHE_DIR / f"{vid}.step1_ops.md"
    if cache_path.exists():
        text = read_text(cache_path)
        if text:
            return text, "cache"

    analysis_path = OPS_RESULTS_DIR / model_tag(ops_model) / f"{vid}.ops_analysis.json"
    if analysis_path.exists():
        detail = read_json(analysis_path)
        text = str(detail.get("llm_output") or "").strip()
        if text:
            if materialize_cache:
                cache_path.write_text(text + "\n", encoding="utf-8")
            return text, "analysis_ops"

    raise FileNotFoundError(f"缺少 step1_ops 输入: {vid}")


def run_compare_for_video(vid: str, ops_model: str, dry_run: bool = False) -> dict:
    meta_path = CACHE_DIR / f"{vid}.meta.json"
    story_path = CACHE_DIR / f"{vid}.step1_story.md"
    data_path = CACHE_DIR / f"{vid}.step1_data.md"
    cover_path = CACHE_DIR / f"{vid}.step1_cover.md"

    meta = read_json(meta_path)
    story_out = read_text(story_path)
    data_out = read_text(data_path)
    cover_out = read_text(cover_path) if cover_path.exists() else ""
    ops_out, ops_source = resolve_ops_text(vid, ops_model, materialize_cache=not dry_run)

    result = {
        "vid": vid,
        "title": meta.get("title", vid),
        "has_cover": bool(cover_out),
        "ops_source": ops_source,
        "status": "ready" if dry_run else "ok",
        "with_ops_path": str(CACHE_DIR / f"{vid}.step3.with_ops.md"),
        "no_ops_path": str(CACHE_DIR / f"{vid}.step3.no_ops.md"),
        "elapsed_sec": 0.0,
    }
    if dry_run:
        return result

    triangle_outputs = {
        "story": story_out,
        "data": data_out,
        "cover": cover_out,
        "ops": ops_out,
    }
    anchors = compute_anchor_scores(vid, meta)

    t0 = time.time()
    with_ops = step3_distill(
        vid,
        triangle_outputs,
        anchors,
        meta,
        metrics_stage_name="step3_smoke_with_ops",
        include_ops=True,
    )
    no_ops = step3_distill(
        vid,
        triangle_outputs,
        anchors,
        meta,
        metrics_stage_name="step3_smoke_no_ops",
        include_ops=False,
    )
    _write_step3_compare_output(vid, "with_ops", with_ops, include_ops=True)
    _write_step3_compare_output(vid, "no_ops", no_ops, include_ops=False)
    result["elapsed_sec"] = round(time.time() - t0, 3)
    return result


def build_summary(results: list[dict], *, dry_run: bool, ops_model: str, sample: list[dict], seed: int, workers: int, require_cover: bool) -> dict:
    ok = [r for r in results if r.get("status") in {"ok", "ready"}]
    failed = [r for r in results if r.get("status") not in {"ok", "ready"}]
    return {
        "ts": datetime.now().isoformat(),
        "kind": "step3_ops_vs_no_ops_smoke",
        "dry_run": dry_run,
        "ops_model": ops_model,
        "step3_model": str(_primary_candidate("step3").get("model") or ""),
        "sample_size": len(sample),
        "workers": workers,
        "seed": seed,
        "require_cover": require_cover,
        "ok": len(ok),
        "failed": len(failed),
        "selected_videos": sample,
        "results": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Step 3 有 ops / 无 ops 烟雾测试")
    parser.add_argument("vids", nargs="*", help="显式指定要跑的 vid；指定后不再自动抽样")
    parser.add_argument("--sample", type=int, default=10, help="自动抽样数量，默认 10")
    parser.add_argument("--workers", type=int, default=DEFAULT_WORKERS, help="并发数（默认2，建议 1-2，最大 4）")
    parser.add_argument("--seed", type=int, default=20260318, help="抽样随机种子，默认 20260318")
    parser.add_argument("--ops-model", type=str, default="gpt-5.1-codex", help="Step 1C 当前口径模型")
    parser.add_argument("--allow-missing-cover", action="store_true", help="允许抽到没有 step1_cover 缓存的视频")
    parser.add_argument("--dry-run", action="store_true", help="只检查样本与缓存，不调 Step 3")
    args = parser.parse_args()

    args.workers = normalize_workers(args.workers)
    require_cover = not args.allow_missing_cover
    candidates = discover_candidates(args.ops_model, require_cover=require_cover)
    if not candidates:
        print("❌ 没有找到符合条件的候选样本")
        sys.exit(1)

    if args.vids:
        sample, missing = pick_explicit_videos(args.vids, candidates)
        if missing:
            print("⚠ 以下 vid 不满足当前烟雾测试条件，已跳过：")
            for vid in missing:
                print(f"  - {vid}")
    else:
        sample = stratified_sample(candidates, args.sample, args.seed)

    if not sample:
        print("❌ 没有可执行的样本")
        sys.exit(1)

    print(f"\n{'═' * 64}")
    print("Step 3 有 ops / 无 ops 烟雾测试")
    print(f"{'═' * 64}")
    print(f"样本数: {len(sample)} | workers: {args.workers} | dry_run: {args.dry_run}")
    print(f"ops 模型: {args.ops_model} | step3 模型: {_primary_candidate('step3').get('model', '?')}")
    print(f"要求 cover: {require_cover}")
    print("样本列表:")
    for item in sample:
        print(
            f"  - {item['vid']} | {item.get('rank_group', '?')} | "
            f"cover={'Y' if item.get('has_cover') else 'N'} | ops={item.get('ops_source')} | {item.get('title', '')[:60]}"
        )

    results: list[dict] = []
    with ThreadPoolExecutor(max_workers=max(args.workers, 1)) as pool:
        future_map = {
            pool.submit(run_compare_for_video, item["vid"], args.ops_model, args.dry_run): item
            for item in sample
        }
        done = 0
        for future in as_completed(future_map):
            item = future_map[future]
            done += 1
            try:
                result = future.result()
            except Exception as e:
                result = {
                    "vid": item["vid"],
                    "title": item.get("title", item["vid"]),
                    "status": "error",
                    "error": str(e),
                    "elapsed_sec": 0.0,
                }
            results.append(result)
            status = result.get("status", "?")
            elapsed = result.get("elapsed_sec", 0.0)
            print(f"[{done}/{len(sample)}] {item['vid']} -> {status} | {elapsed}s", flush=True)

    results.sort(key=lambda x: x.get("vid", ""))
    summary = build_summary(
        results,
        dry_run=args.dry_run,
        ops_model=args.ops_model,
        sample=sample,
        seed=args.seed,
        workers=args.workers,
        require_cover=require_cover,
    )

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    ts_tag = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = OUT_DIR / f"step3_ops_vs_no_ops_smoke_{ts_tag}.json"
    atomic_write_json(out_path, summary)

    ok = summary["ok"]
    failed = summary["failed"]
    print(f"\n{'═' * 64}")
    print("烟雾测试完成")
    print(f"成功: {ok} | 失败: {failed} | 结果: {out_path}")
    if not args.dry_run:
        print("输出文件:")
        print("  - docs/.sub_cache/<vid>.step3.with_ops.md")
        print("  - docs/.sub_cache/<vid>.step3.no_ops.md")
    print(f"{'═' * 64}\n")


if __name__ == "__main__":
    main()
