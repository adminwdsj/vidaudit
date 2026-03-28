#!/usr/bin/env python3
"""
replay_fetch.py — 独立 replay-training 抓取脚本
从 manifest.all.json 读取视频清单，用 yt-dlp 批量获取：
  - 元数据 (.meta.json)
  - 热力图 (.heatmap.json)
  - 字幕   (.subs.txt)

输出到 docs/.replay_training/{round}/ ，与审计系统完全隔离。

用法：
  python3 scripts/replay_fetch.py                          # 全量，默认4线程
  python3 scripts/replay_fetch.py --round round1           # 只跑 round1
  python3 scripts/replay_fetch.py --workers 2              # 指定并发数
  python3 scripts/replay_fetch.py --retry-failed           # 只重跑上次失败的
  python3 scripts/replay_fetch.py --vids v1 v2 v3          # 只跑指定视频
  python3 scripts/replay_fetch.py --sample 10              # 随机抽样（压测用）
"""
from __future__ import annotations

import argparse
import glob as _glob
import json
import os
import random
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

BASE_DIR = Path(__file__).resolve().parent.parent
TRAINING_DIR = BASE_DIR / "docs" / ".replay_training"
MANIFEST_PATH = TRAINING_DIR / "manifest.all.json"
STATUS_DIR = TRAINING_DIR / "status"

sys.stdout.reconfigure(line_buffering=True)

# ── 工具 ──────────────────────────────────────────


def _atomic_write_json(path: Path, data) -> None:
    tmp = NamedTemporaryFile(
        mode="w", suffix=".tmp", dir=path.parent,
        delete=False, encoding="utf-8",
    )
    try:
        json.dump(data, tmp, ensure_ascii=False, indent=2)
        tmp.close()
        Path(tmp.name).replace(path)
    except BaseException:
        tmp.close()
        Path(tmp.name).unlink(missing_ok=True)
        raise


# ── yt-dlp 元数据 ────────────────────────────────


def fetch_meta(vid: str, timeout: int = 90) -> dict:
    url = f"https://www.youtube.com/watch?v={vid}"
    try:
        result = subprocess.run(
            [
                "yt-dlp", "--dump-json", "--no-download",
                "--remote-components", "ejs:github",
                url,
            ],
            capture_output=True, text=True, timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"yt-dlp 超时 ({timeout}s)")
    except FileNotFoundError:
        raise RuntimeError("yt-dlp 未安装")
    if result.returncode != 0:
        raise RuntimeError(f"yt-dlp 失败: {result.stderr[:300]}")
    return json.loads(result.stdout)


# ── 字幕 ────────────────────────────────────────


def download_subtitles(vid: str, yt_data: dict, out_dir: Path, timeout: int = 120) -> Path | None:
    url = f"https://www.youtube.com/watch?v={vid}"
    out_base = out_dir / f"{vid}.sub-raw"

    subs = yt_data.get("subtitles") or {}
    auto_caps = yt_data.get("automatic_captions") or {}

    if "en" in subs:
        lang_val, src = "en", "--write-subs"
    elif "en" in auto_caps:
        lang_val, src = "en", "--write-auto-subs"
    elif subs:
        lang_val, src = next(iter(subs)), "--write-subs"
    elif auto_caps:
        lang_val, src = next(iter(auto_caps)), "--write-auto-subs"
    else:
        return None

    cmd = [
        "yt-dlp", "--skip-download",
        "--remote-components", "ejs:github",
        src, "--sub-langs", lang_val,
        "--sub-format", "vtt", "--convert-subs", "vtt",
        "-o", str(out_base), url,
    ]
    try:
        subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None
    except FileNotFoundError:
        return None

    pattern = str(out_base) + ".*.vtt"
    candidates = sorted(_glob.glob(pattern), key=os.path.getmtime, reverse=True)
    if candidates:
        return Path(candidates[0])

    plain_vtt = Path(str(out_base) + ".vtt")
    if plain_vtt.exists():
        return plain_vtt
    return None


def vtt_to_timestamped_text(vtt_path: Path) -> str:
    lines = vtt_path.read_text(encoding="utf-8", errors="replace").split("\n")
    result = []
    current_time = None
    seen = set()
    for line in lines:
        line = line.strip()
        m = re.match(r'(\d{2}):(\d{2}):(\d{2})\.\d+\s*-->', line)
        if m:
            h, mi, s = int(m.group(1)), int(m.group(2)), int(m.group(3))
            total_min = h * 60 + mi
            current_time = f"[{total_min:02d}:{s:02d}]"
            continue
        if not line or line.startswith(("WEBVTT", "Kind:", "Language:", "NOTE")):
            continue
        if re.match(r'^\d+$', line):
            continue
        clean = re.sub(r'<[^>]+>', '', line)
        clean = re.sub(r'\{[^}]+\}', '', clean).strip()
        if clean and clean not in seen:
            seen.add(clean)
            result.append(f"{current_time or '[00:00]'} {clean}")
    return "\n".join(result)


# ── 热力图 ────────────────────────────────────────


def extract_heatmap(yt_data: dict) -> list | None:
    heatmap = yt_data.get("heatmap")
    if heatmap and isinstance(heatmap, list) and len(heatmap) > 0:
        return heatmap
    return None


# ── 单视频处理 ──────────────────────────────────


def fetch_one(vid: str, round_name: str, meta_timeout: int = 90, sub_timeout: int = 120) -> dict:
    """抓取单个视频的 meta / heatmap / subs，写入对应 round 目录。"""
    out_dir = TRAINING_DIR / round_name
    out_dir.mkdir(parents=True, exist_ok=True)

    meta_path = out_dir / f"{vid}.meta.json"
    heatmap_path = out_dir / f"{vid}.heatmap.json"
    subs_path = out_dir / f"{vid}.subs.txt"

    status: dict = {"vid": vid, "round": round_name, "ts": datetime.now().isoformat()}

    # 断点续跑：三个文件都存在就跳过
    if meta_path.exists() and (heatmap_path.exists() or True) and subs_path.exists():
        status["result"] = "cached"
        return status

    start = time.time()

    # 1. 元数据
    try:
        yt_data = fetch_meta(vid, timeout=meta_timeout)
        meta = {
            "vid": vid,
            "title": yt_data.get("title", ""),
            "channel": yt_data.get("channel") or yt_data.get("uploader", ""),
            "duration": yt_data.get("duration", 0),
            "view_count": yt_data.get("view_count", 0),
            "like_count": yt_data.get("like_count", 0),
            "upload_date": yt_data.get("upload_date", ""),
        }
        _atomic_write_json(meta_path, meta)
        status["meta"] = "ok"
    except Exception as e:
        status["meta"] = "fail"
        status["meta_error"] = str(e)[:200]
        status["result"] = "meta_fail"
        status["elapsed"] = round(time.time() - start, 1)
        return status

    # 2. 热力图
    heatmap = extract_heatmap(yt_data)
    if heatmap:
        _atomic_write_json(heatmap_path, {"vid": vid, "points": heatmap})
        status["heatmap"] = "ok"
        status["heatmap_points"] = len(heatmap)
    else:
        status["heatmap"] = "no_heatmap"

    # 3. 字幕
    try:
        vtt_path = download_subtitles(vid, yt_data, out_dir, timeout=sub_timeout)
        if vtt_path and vtt_path.suffix == ".vtt":
            text = vtt_to_timestamped_text(vtt_path)
            subs_path.write_text(text, encoding="utf-8")
            status["subs"] = "ok"
            status["subs_len"] = len(text)
            vtt_path.unlink(missing_ok=True)
        elif vtt_path and vtt_path.exists():
            text = vtt_path.read_text(encoding="utf-8", errors="replace")
            subs_path.write_text(text, encoding="utf-8")
            status["subs"] = "ok"
            status["subs_len"] = len(text)
        else:
            status["subs"] = "no_subs"
    except Exception as e:
        status["subs"] = "fail"
        status["subs_error"] = str(e)[:200]

    # 汇总
    if status.get("meta") == "ok":
        status["result"] = "ok"
    else:
        status["result"] = "partial"
    status["elapsed"] = round(time.time() - start, 1)
    return status


# ── 批量执行 ──────────────────────────────────


def run_batch(
    videos: list[dict],
    workers: int = 4,
    meta_timeout: int = 90,
    sub_timeout: int = 120,
    log_path: Path | None = None,
) -> list[dict]:
    """批量抓取，返回所有 status。"""
    total = len(videos)
    results: list[dict] = []
    done_count = 0
    t0 = time.time()

    print(f"\n{'═' * 60}")
    print(f"  开始抓取: {total} 个视频, {workers} 线程")
    print(f"{'═' * 60}\n")

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(fetch_one, v["vid"], v["round"], meta_timeout, sub_timeout): v
            for v in videos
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
            results.append(st)

            tag = st.get("result", "?")
            elapsed = st.get("elapsed", 0)
            hm = st.get("heatmap", "-")
            sb = st.get("subs", "-")
            print(
                f"  [{done_count}/{total}] {v['vid']}  "
                f"result={tag}  heatmap={hm}  subs={sb}  {elapsed}s",
                flush=True,
            )

            if log_path:
                with open(log_path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(st, ensure_ascii=False) + "\n")

    wall = round(time.time() - t0, 1)
    print(f"\n{'═' * 60}")
    print(f"  完成: {total} 个视频, 耗时 {wall}s")
    print(f"{'═' * 60}\n")
    return results


# ── 统计与 summary ─────────────────────────────


def build_summary(results: list[dict], label: str = "") -> dict:
    total = len(results)
    cached = sum(1 for r in results if r.get("result") == "cached")
    ok = sum(1 for r in results if r.get("result") == "ok")
    meta_fail = sum(1 for r in results if r.get("result") == "meta_fail")
    exceptions = sum(1 for r in results if r.get("result") == "exception")

    hm_ok = sum(1 for r in results if r.get("heatmap") == "ok")
    hm_miss = sum(1 for r in results if r.get("heatmap") == "no_heatmap")

    sub_ok = sum(1 for r in results if r.get("subs") == "ok")
    sub_miss = sum(1 for r in results if r.get("subs") == "no_subs")
    sub_fail = sum(1 for r in results if r.get("subs") == "fail")

    elapsed_vals = [r.get("elapsed", 0) for r in results if r.get("elapsed")]
    avg_elapsed = round(sum(elapsed_vals) / len(elapsed_vals), 1) if elapsed_vals else 0

    errors: dict[str, int] = {}
    for r in results:
        for key in ("meta_error", "subs_error", "error"):
            if key in r:
                msg = r[key][:80]
                errors[msg] = errors.get(msg, 0) + 1

    summary = {
        "label": label,
        "total": total,
        "ok": ok,
        "cached": cached,
        "meta_fail": meta_fail,
        "exception": exceptions,
        "heatmap_ok": hm_ok,
        "heatmap_missing": hm_miss,
        "subs_ok": sub_ok,
        "subs_missing": sub_miss,
        "subs_fail": sub_fail,
        "avg_elapsed_s": avg_elapsed,
        "error_distribution": errors,
        "ts": datetime.now().isoformat(),
    }
    return summary


def print_summary(s: dict):
    print(f"\n{'─' * 50}")
    print(f"  {s.get('label', '汇总')}")
    print(f"{'─' * 50}")
    print(f"  总数:     {s['total']}")
    print(f"  成功:     {s['ok']}   缓存跳过: {s['cached']}")
    print(f"  元数据失败: {s['meta_fail']}   异常: {s['exception']}")
    print(f"  热力图:   有={s['heatmap_ok']}  无={s['heatmap_missing']}")
    print(f"  字幕:     有={s['subs_ok']}  无={s['subs_missing']}  失败={s['subs_fail']}")
    print(f"  平均耗时: {s['avg_elapsed_s']}s")
    if s.get("error_distribution"):
        print(f"  错误分布:")
        for msg, cnt in sorted(s["error_distribution"].items(), key=lambda x: -x[1]):
            print(f"    [{cnt}x] {msg}")
    print(f"{'─' * 50}\n")


# ── CLI ───────────────────────────────────────────


def main():
    parser = argparse.ArgumentParser(description="Replay Training 独立抓取脚本")
    parser.add_argument("--round", type=str, help="只跑指定 round (round1/round2/round3)")
    parser.add_argument("--workers", type=int, default=4, help="并发线程数 (默认4)")
    parser.add_argument("--meta-timeout", type=int, default=90, help="yt-dlp 元数据超时秒数")
    parser.add_argument("--sub-timeout", type=int, default=120, help="字幕下载超时秒数")
    parser.add_argument("--retry-failed", action="store_true", help="只重跑上次失败的视频")
    parser.add_argument("--vids", nargs="+", help="只抓取指定的视频 ID")
    parser.add_argument("--sample", type=int, help="随机抽样 N 个（压测用）")
    parser.add_argument("--manifest", type=str, default=str(MANIFEST_PATH), help="manifest 路径")
    args = parser.parse_args()

    manifest = json.loads(Path(args.manifest).read_text("utf-8"))
    videos = manifest["videos"]

    # 过滤 round
    if args.round:
        videos = [v for v in videos if v["round"] == args.round]
        print(f"  过滤 round={args.round}: {len(videos)} 个视频")

    # 过滤指定 vid
    if args.vids:
        vid_set = set(args.vids)
        videos = [v for v in videos if v["vid"] in vid_set]
        print(f"  过滤指定 vid: {len(videos)} 个视频")

    # 只跑上次失败的
    if args.retry_failed:
        failed_vids = set()
        log_pattern = str(STATUS_DIR / "fetch_*.jsonl")
        for logf in sorted(_glob.glob(log_pattern)):
            for line in open(logf, "r", encoding="utf-8"):
                try:
                    rec = json.loads(line)
                    if rec.get("result") not in ("ok", "cached"):
                        failed_vids.add(rec["vid"])
                    else:
                        failed_vids.discard(rec["vid"])
                except (json.JSONDecodeError, KeyError):
                    pass
        videos = [v for v in videos if v["vid"] in failed_vids]
        print(f"  重试失败子集: {len(videos)} 个视频")

    # 随机抽样
    if args.sample and args.sample < len(videos):
        videos = random.sample(videos, args.sample)
        print(f"  随机抽样: {args.sample} 个视频")

    if not videos:
        print("  没有需要抓取的视频。")
        return

    STATUS_DIR.mkdir(parents=True, exist_ok=True)
    ts_tag = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = STATUS_DIR / f"fetch_{ts_tag}.jsonl"

    results = run_batch(
        videos,
        workers=args.workers,
        meta_timeout=args.meta_timeout,
        sub_timeout=args.sub_timeout,
        log_path=log_path,
    )

    summary = build_summary(results, label=f"fetch_{ts_tag}")
    print_summary(summary)

    summary_path = STATUS_DIR / f"summary_{ts_tag}.json"
    _atomic_write_json(summary_path, summary)
    print(f"  日志: {log_path}")
    print(f"  汇总: {summary_path}")


if __name__ == "__main__":
    main()
