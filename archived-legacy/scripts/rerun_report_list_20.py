#!/usr/bin/env python3
"""按 report-list 同源 manifest 选取"文本优先"20个并执行批跑。

选择规则：
1. 先纳入所有 txt_ 前缀的文本任务
2. 再按 manifest 原始顺序补足到 20 个
3. 每个任务失败后自动重试（含退避），直到完成或触达上限
4. 最终输出成功/失败清单
"""
import subprocess, sys, time, json, random
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST_PATH = ROOT / "audit-web" / "reports" / "manifest.json"

MAX_TOTAL = 30
MAX_RETRIES_PER_VID = 3
TIMEOUT_PER_VID = 900  # 15分钟
PARALLEL = 2

# 额外追加的 YouTube 视频（不在 manifest 中）
EXTRA_VIDS = [
    "RhDAngcFjbw",
    "FLnjbzr-QZI",
    "Rd4ZF6YT_yE",
]

# 本轮全部重跑，不跳过任何任务
ALREADY_DONE: set[str] = set()


def load_target_vids() -> list[str]:
    """从 manifest.json 加载全部 VID + 额外追加的 VID，跳过 ALREADY_DONE。"""
    data = json.loads(MANIFEST_PATH.read_text("utf-8"))
    all_vids = [v["vid"] for v in data.get("videos", [])]

    text_vids = [v for v in all_vids if v.startswith("txt_")]
    video_vids = [v for v in all_vids if not v.startswith("txt_")]

    # 文本优先，然后视频
    selected = list(text_vids) + list(video_vids)

    # 追加额外 VID（去重）
    existing = set(selected)
    for vid in EXTRA_VIDS:
        if vid not in existing:
            selected.append(vid)

    # 跳过已完成的
    selected = [v for v in selected if v not in ALREADY_DONE]

    return selected[:MAX_TOTAL]


def run_vid(vid: str, attempt: int, total_idx: int, total: int) -> tuple[str, str, float]:
    """运行单个 VID，返回 (vid, status, elapsed)。"""
    print(f"\n{'='*60}")
    print(f"[{total_idx}/{total}] 重跑: {vid} (attempt {attempt}/{MAX_RETRIES_PER_VID})")
    print(f"{'='*60}")

    t0 = time.time()
    try:
        proc = subprocess.run(
            [sys.executable, "pipeline.py", vid, "--parallel", str(PARALLEL)],
            cwd=str(ROOT),
            timeout=TIMEOUT_PER_VID,
        )
        elapsed = time.time() - t0
        if proc.returncode == 0:
            return vid, "OK", elapsed
        return vid, f"FAIL(rc={proc.returncode})", elapsed
    except subprocess.TimeoutExpired:
        return vid, "TIMEOUT", time.time() - t0
    except Exception as e:
        return vid, f"ERROR({e})", time.time() - t0


def main():
    vids = load_target_vids()
    print(f"共 {len(vids)} 个任务待重跑（文本优先策略）：")
    for i, vid in enumerate(vids, 1):
        kind = "📝文本" if vid.startswith("txt_") else "🎬视频"
        print(f"  {i:2d}. [{kind}] {vid}")
    print()

    final_results: dict[str, tuple[str, float]] = {}

    for i, vid in enumerate(vids, 1):
        for attempt in range(1, MAX_RETRIES_PER_VID + 1):
            _, status, elapsed = run_vid(vid, attempt, i, len(vids))
            print(f"  → {status} | {elapsed:.0f}s")

            if status == "OK":
                final_results[vid] = (status, elapsed)
                break

            if attempt < MAX_RETRIES_PER_VID:
                wait = min(30 * (2 ** (attempt - 1)) + random.uniform(0, 10), 180)
                print(f"  ⚠ 退避 {wait:.0f}s 后重试...")
                time.sleep(wait)
            else:
                final_results[vid] = (status, elapsed)
                print(f"  ❌ {vid} 达到最大重试次数，放弃")

    # 汇总
    print(f"\n\n{'='*60}")
    print("最终结果汇总")
    print(f"{'='*60}")

    succeeded = []
    failed_list = []
    for vid in vids:
        status, elapsed = final_results.get(vid, ("UNKNOWN", 0))
        marker = "✅" if status == "OK" else "❌"
        print(f"  {marker} {vid:45s} {status:15s} {elapsed:6.0f}s")
        if status == "OK":
            succeeded.append(vid)
        else:
            failed_list.append(vid)

    print(f"\n成功: {len(succeeded)}/{len(vids)} | 失败: {len(failed_list)}/{len(vids)}")

    if failed_list:
        print(f"\n失败清单（可手动重跑）：")
        for v in failed_list:
            print(f"  python pipeline.py {v}")

    # 同步前端资源
    print(f"\n同步前端资源...")
    subprocess.run([sys.executable, "scripts/build_frontend_assets.py"], cwd=str(ROOT))
    print("全部完成！")


if __name__ == "__main__":
    main()
