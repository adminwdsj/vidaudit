#!/usr/bin/env python3
"""批量重跑所有有效任务的 pipeline，排除测试/回收站任务。"""
import subprocess, sys, time, json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 排除的测试/回收站 VID
EXCLUDED = {
    "txt_3ae4ab654051_181459",  # 阶段映射复核（技术测试）
    "txt_8302920d282c_172709",  # 接口可用性验证（技术测试）
    "txt_86d6098d629c_180826",  # 任务面板联调样例（技术测试）
    "txt_e9c1071ea243_121443",  # 曼陀罗旧版重复
}

manifest_path = ROOT / "audit-web" / "reports" / "manifest.json"
manifest = json.loads(manifest_path.read_text("utf-8"))
all_vids = [v["vid"] for v in manifest.get("videos", []) if v["vid"] not in EXCLUDED]

print(f"共 {len(all_vids)} 个任务待重跑：")
for i, vid in enumerate(all_vids, 1):
    print(f"  {i:2d}. {vid}")
print()

results = []
for i, vid in enumerate(all_vids, 1):
    print(f"\n{'='*60}")
    print(f"[{i}/{len(all_vids)}] 重跑: {vid}")
    print(f"{'='*60}")
    t0 = time.time()
    try:
        proc = subprocess.run(
            [sys.executable, "pipeline.py", vid],
            cwd=str(ROOT),
            timeout=600,
        )
        elapsed = time.time() - t0
        status = "OK" if proc.returncode == 0 else f"FAIL(rc={proc.returncode})"
    except subprocess.TimeoutExpired:
        elapsed = time.time() - t0
        status = "TIMEOUT"
    except Exception as e:
        elapsed = time.time() - t0
        status = f"ERROR({e})"
    results.append((vid, status, elapsed))
    print(f"  → {status} | {elapsed:.0f}s")

print(f"\n\n{'='*60}")
print("汇总结果")
print(f"{'='*60}")
for vid, status, elapsed in results:
    print(f"  {vid:40s} {status:12s} {elapsed:6.0f}s")

# 跑完后自动同步前端资源
print(f"\n同步前端资源...")
subprocess.run([sys.executable, "scripts/build_frontend_assets.py"], cwd=str(ROOT))
print("全部完成！")
