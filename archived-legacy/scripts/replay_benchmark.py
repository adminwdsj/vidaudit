#!/usr/bin/env python3
"""
replay_benchmark.py — 小样本并发压测
从 manifest 分层抽样，测试不同线程数的成功率和耗时，输出 benchmark.json

用法：
  python3 scripts/replay_benchmark.py                     # 默认抽12个，测2/4/8线程
  python3 scripts/replay_benchmark.py --sample-per-group 3 # 每组抽3个
  python3 scripts/replay_benchmark.py --threads 2 4 6 8    # 自定义线程列表
"""
from __future__ import annotations

import argparse
import json
import random
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
TRAINING_DIR = BASE_DIR / "docs" / ".replay_training"
MANIFEST_PATH = TRAINING_DIR / "manifest.all.json"
STATUS_DIR = TRAINING_DIR / "status"

sys.path.insert(0, str(BASE_DIR / "scripts"))
from replay_fetch import fetch_one, build_summary, print_summary, _atomic_write_json


def stratified_sample(videos: list[dict], per_group: int = 2) -> list[dict]:
    """按 round × rank_group 分层抽样。"""
    groups: dict[str, list[dict]] = {}
    for v in videos:
        key = f"{v['round']}_{v.get('rank_group', 'unknown')}"
        groups.setdefault(key, []).append(v)

    sample = []
    for key, items in sorted(groups.items()):
        n = min(per_group, len(items))
        sample.extend(random.sample(items, n))

    return sample


def clean_round_dirs(vids: list[str]):
    """清理指定 vid 的缓存文件，确保压测不命中缓存。"""
    for rnd in ("round1", "round2", "round3"):
        d = TRAINING_DIR / rnd
        if not d.exists():
            continue
        for vid in vids:
            for suffix in (".meta.json", ".heatmap.json", ".subs.txt", ".sub-raw*"):
                if "*" in suffix:
                    import glob
                    for f in glob.glob(str(d / f"{vid}{suffix}")):
                        Path(f).unlink(missing_ok=True)
                else:
                    (d / f"{vid}{suffix}").unlink(missing_ok=True)


def run_benchmark(
    sample: list[dict],
    thread_options: list[int],
    meta_timeout: int = 90,
    sub_timeout: int = 120,
) -> dict:
    """对同一批样本，用不同线程数分别跑一遍，汇总对比。"""
    results = {}
    vid_list = [v["vid"] for v in sample]

    for workers in thread_options:
        print(f"\n{'█' * 60}")
        print(f"  压测: {workers} 线程, {len(sample)} 个视频")
        print(f"{'█' * 60}")

        # 清理缓存，保证每轮从零开始
        clean_round_dirs(vid_list)
        time.sleep(1)

        t0 = time.time()
        batch_results = []
        from concurrent.futures import ThreadPoolExecutor, as_completed

        done_count = 0
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {
                pool.submit(fetch_one, v["vid"], v["round"], meta_timeout, sub_timeout): v
                for v in sample
            }
            for future in as_completed(futures):
                v = futures[future]
                done_count += 1
                try:
                    st = future.result()
                except Exception as e:
                    st = {
                        "vid": v["vid"], "round": v["round"],
                        "result": "exception", "error": str(e)[:200],
                        "ts": datetime.now().isoformat(),
                    }
                batch_results.append(st)

                tag = st.get("result", "?")
                elapsed = st.get("elapsed", 0)
                print(
                    f"  [{done_count}/{len(sample)}] {v['vid']}  "
                    f"result={tag}  {elapsed}s",
                    flush=True,
                )

        wall = round(time.time() - t0, 1)
        summary = build_summary(batch_results, label=f"benchmark_{workers}t")
        summary["workers"] = workers
        summary["wall_seconds"] = wall
        print_summary(summary)

        results[str(workers)] = summary

    return results


def pick_best(results: dict) -> dict:
    """根据综合得分选出最优并发数。"""
    best_key = None
    best_score = -1

    for key, s in results.items():
        total = s["total"]
        if total == 0:
            continue
        success_rate = (s["ok"] + s["cached"]) / total
        fail_penalty = (s["meta_fail"] + s["exception"]) / total
        speed = total / max(s["wall_seconds"], 1)
        score = success_rate * 100 - fail_penalty * 50 + speed * 2
        s["_score"] = round(score, 2)
        if score > best_score:
            best_score = score
            best_key = key

    return {
        "recommended_workers": int(best_key) if best_key else 4,
        "scores": {k: v.get("_score", 0) for k, v in results.items()},
    }


def main():
    parser = argparse.ArgumentParser(description="Replay Training 并发压测")
    parser.add_argument("--sample-per-group", type=int, default=2, help="每个 round×rank 组抽几个 (默认2)")
    parser.add_argument("--threads", type=int, nargs="+", default=[2, 4, 8], help="测试的线程数列表")
    parser.add_argument("--meta-timeout", type=int, default=90)
    parser.add_argument("--sub-timeout", type=int, default=120)
    args = parser.parse_args()

    manifest = json.loads(MANIFEST_PATH.read_text("utf-8"))
    sample = stratified_sample(manifest["videos"], per_group=args.sample_per_group)
    print(f"  分层抽样: {len(sample)} 个视频")
    for v in sample:
        print(f"    {v['vid']}  round={v['round']}  rank={v.get('rank_group', '?')}")

    results = run_benchmark(sample, args.threads, args.meta_timeout, args.sub_timeout)
    recommendation = pick_best(results)

    benchmark_out = {
        "sample_size": len(sample),
        "thread_options": args.threads,
        "results": results,
        "recommendation": recommendation,
        "ts": datetime.now().isoformat(),
    }

    STATUS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = STATUS_DIR / "benchmark.json"
    _atomic_write_json(out_path, benchmark_out)

    print(f"\n{'═' * 60}")
    print(f"  压测完成")
    print(f"  推荐线程数: {recommendation['recommended_workers']}")
    print(f"  评分: {recommendation['scores']}")
    print(f"  结果: {out_path}")
    print(f"{'═' * 60}\n")


if __name__ == "__main__":
    main()
