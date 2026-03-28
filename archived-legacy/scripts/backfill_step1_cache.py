#!/usr/bin/env python3
"""把 Step1 训练产物回填到 docs/.sub_cache，供 Step 1C / 端到端评估直接复用。"""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

BASE_DIR = Path(__file__).resolve().parent.parent
TRAINING_DIR = BASE_DIR / "docs" / ".replay_training"
CACHE_DIR = BASE_DIR / "docs" / ".sub_cache"
READY_PATH = TRAINING_DIR / "training_ready.json"
STORY_DIR = TRAINING_DIR / "analysis_story"
DATA_DIR = TRAINING_DIR / "analysis_data"
OUT_DIR = TRAINING_DIR / "analysis_ops"
SETTINGS_PATH = BASE_DIR / "audit-web" / "model-settings.json"


def _load_stage_priority(stage_key: str, defaults: list[str]) -> dict[str, int]:
    ordered: list[str] = []
    if SETTINGS_PATH.exists():
        try:
            settings = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
            stage_cfg = ((settings.get("current") or {}).get(stage_key) or {}) if isinstance(settings, dict) else {}
            primary = str(stage_cfg.get("model") or "").strip()
            if primary:
                ordered.append(primary)
            for fb in stage_cfg.get("fallbacks", []) or []:
                model = str((fb or {}).get("model") or "").strip()
                if model:
                    ordered.append(model)
        except Exception:
            pass
    ordered.extend(defaults)
    deduped: list[str] = []
    seen: set[str] = set()
    for model in ordered:
        if model and model not in seen:
            seen.add(model)
            deduped.append(model)
    total = len(deduped)
    return {model: (total - idx) * 100 for idx, model in enumerate(deduped)}


STORY_MODEL_PRIORITY = _load_stage_priority(
    "step1_a",
    ["nv-qwen-122b", "nv-qwen-397b", "nv-kimi-k2-instruct", "Claude-S-46"],
)
DATA_MODEL_PRIORITY = _load_stage_priority(
    "step1_b",
    ["gpt-5.4", "nv-gpt-oss-120b", "gpt-5.1-codex-mini", "qwen-3.5-plus", "nv-qwen-3.5", "nv-kimi-k2-instruct"],
)


def _atomic_write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = NamedTemporaryFile(mode="w", suffix=".json", dir=path.parent, delete=False, encoding="utf-8")
    try:
        json.dump(data, tmp, ensure_ascii=False, indent=2)
        tmp.close()
        Path(tmp.name).replace(path)
    except Exception:
        Path(tmp.name).unlink(missing_ok=True)
        raise


def _safe_float(value, default: float = 0.0) -> float:
    try:
        return float(value)
    except Exception:
        return default


def load_targets() -> list[dict]:
    ready = json.loads(READY_PATH.read_text(encoding="utf-8"))
    videos = [
        v for v in ready.get("videos", [])
        if v.get("training_ready") and v.get("has_heatmap") and v.get("has_subs")
    ]
    return videos


def story_rank(detail: dict, path: Path) -> tuple:
    model = str(detail.get("model") or "")
    cache_scope = str(detail.get("cache_scope") or "")
    pipeline_mode = str(detail.get("pipeline_mode") or "")
    peak_f1 = _safe_float(detail.get("peak_f1"), -1.0)
    scope_lower = cache_scope.lower()

    score = STORY_MODEL_PRIORITY.get(model, 0)
    if pipeline_mode == "single":
        score += 400

    if "common_v2_2_enhanced" in scope_lower:
        score -= 220
    elif "common_v2_2_plus" in scope_lower:
        score -= 160
    elif "common_v2_2" in scope_lower:
        score += 340
    elif "common_v2_4" in scope_lower:
        score += 220
    elif "common_v2_3" in scope_lower:
        score += 180
    elif "common_v2_1" in scope_lower:
        score += 160
    elif "common_v2" in scope_lower:
        score += 140
    elif "common" in scope_lower:
        score += 80
    elif not cache_scope:
        score += 100

    if "split" in pipeline_mode:
        score -= 120
    score += int(max(peak_f1, 0) * 100)

    return (score, peak_f1, path.stat().st_mtime)


def data_rank(detail: dict, path: Path) -> tuple:
    model = str(detail.get("model") or "")
    curve_match = _safe_float(detail.get("curve_match"), 0.0)
    cold_match = _safe_float(detail.get("cold_match"), 0.0)
    avg_score_diff = _safe_float(detail.get("avg_score_diff"), 99.0)

    model_priority = DATA_MODEL_PRIORITY.get(model, 0)

    score = model_priority + int(curve_match * 100) + int(cold_match * 100) - int(avg_score_diff * 10)
    return (score, curve_match + cold_match, -avg_score_diff, path.stat().st_mtime)


def discover_best_story(target_vids: set[str]) -> tuple[dict[str, dict], list[str]]:
    best: dict[str, dict] = {}
    skipped: list[str] = []
    for path in STORY_DIR.glob("**/*.story_analysis.json"):
        vid = path.name.replace(".story_analysis.json", "")
        if vid not in target_vids:
            continue
        try:
            detail = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            skipped.append(str(path))
            continue
        llm_output = str(detail.get("llm_output") or "").strip()
        if not llm_output:
            continue
        rank = story_rank(detail, path)
        prev = best.get(vid)
        if prev is None or rank > prev["rank"]:
            best[vid] = {
                "path": str(path),
                "rank": rank,
                "model": str(detail.get("model") or ""),
                "cache_scope": str(detail.get("cache_scope") or ""),
                "pipeline_mode": str(detail.get("pipeline_mode") or ""),
                "peak_f1": _safe_float(detail.get("peak_f1"), -1.0),
                "llm_output": llm_output,
            }
    return best, skipped


def discover_best_data(target_vids: set[str]) -> tuple[dict[str, dict], list[str]]:
    best: dict[str, dict] = {}
    skipped: list[str] = []
    for path in DATA_DIR.glob("**/*.data_analysis.json"):
        vid = path.name.replace(".data_analysis.json", "")
        if vid not in target_vids:
            continue
        try:
            detail = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            skipped.append(str(path))
            continue
        llm_output = str(detail.get("llm_output") or "").strip()
        if not llm_output:
            continue
        rank = data_rank(detail, path)
        prev = best.get(vid)
        if prev is None or rank > prev["rank"]:
            best[vid] = {
                "path": str(path),
                "rank": rank,
                "model": str(detail.get("model") or ""),
                "curve_match": _safe_float(detail.get("curve_match"), 0.0),
                "cold_match": _safe_float(detail.get("cold_match"), 0.0),
                "avg_score_diff": _safe_float(detail.get("avg_score_diff"), 99.0),
                "llm_output": llm_output,
            }
    return best, skipped


def write_text(path: Path, content: str, force: bool) -> bool:
    if path.exists() and not force:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content.rstrip() + "\n", encoding="utf-8")
    return True


def copy_file(src: Path, dst: Path, force: bool) -> bool:
    if not src.exists():
        return False
    if dst.exists() and not force:
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(src.read_bytes())
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="把训练产物回填到 .sub_cache")
    parser.add_argument("--force", action="store_true", help="覆盖已存在缓存")
    parser.add_argument("--limit", type=int, default=0, help="只处理前 N 个视频")
    parser.add_argument("--with-subs", action="store_true", help="同步 round/*.subs.txt 到 .sub_cache/*.default-only.txt")
    args = parser.parse_args()

    targets = load_targets()
    if args.limit and args.limit > 0:
        targets = targets[: args.limit]
    target_vids = {v["vid"] for v in targets}

    story_map, story_skipped = discover_best_story(target_vids)
    data_map, data_skipped = discover_best_data(target_vids)

    summary = {
        "ts": datetime.now().isoformat(),
        "total_targets": len(targets),
        "story_candidates": len(story_map),
        "data_candidates": len(data_map),
        "meta_written": 0,
        "heatmap_written": 0,
        "subs_written": 0,
        "story_written": 0,
        "data_written": 0,
        "missing_story": [],
        "missing_data": [],
        "selected_sources": {},
        "story_skipped_bad_json": len(story_skipped),
        "data_skipped_bad_json": len(data_skipped),
    }

    for item in targets:
        vid = item["vid"]
        round_name = item["round"]
        round_dir = TRAINING_DIR / round_name

        if copy_file(round_dir / f"{vid}.meta.json", CACHE_DIR / f"{vid}.meta.json", args.force):
            summary["meta_written"] += 1
        if copy_file(round_dir / f"{vid}.heatmap.json", CACHE_DIR / f"{vid}.heatmap.json", args.force):
            summary["heatmap_written"] += 1
        if args.with_subs and copy_file(round_dir / f"{vid}.subs.txt", CACHE_DIR / f"{vid}.default-only.txt", args.force):
            summary["subs_written"] += 1

        story = story_map.get(vid)
        data = data_map.get(vid)
        selected = {}

        if story:
            if write_text(CACHE_DIR / f"{vid}.step1_story.md", story["llm_output"], args.force):
                summary["story_written"] += 1
            selected["story"] = {
                "path": story["path"],
                "model": story["model"],
                "cache_scope": story["cache_scope"],
                "pipeline_mode": story["pipeline_mode"],
                "peak_f1": story["peak_f1"],
            }
        else:
            summary["missing_story"].append({"vid": vid, "round": round_name, "title": item.get("title", "")})

        if data:
            if write_text(CACHE_DIR / f"{vid}.step1_data.md", data["llm_output"], args.force):
                summary["data_written"] += 1
            selected["data"] = {
                "path": data["path"],
                "model": data["model"],
                "curve_match": data["curve_match"],
                "cold_match": data["cold_match"],
                "avg_score_diff": data["avg_score_diff"],
            }
        else:
            summary["missing_data"].append({"vid": vid, "round": round_name, "title": item.get("title", "")})

        if selected:
            summary["selected_sources"][vid] = selected

    summary["story_ready_after"] = sum((CACHE_DIR / f"{v['vid']}.step1_story.md").exists() for v in targets)
    summary["data_ready_after"] = sum((CACHE_DIR / f"{v['vid']}.step1_data.md").exists() for v in targets)
    summary["meta_ready_after"] = sum((CACHE_DIR / f"{v['vid']}.meta.json").exists() for v in targets)
    summary["heatmap_ready_after"] = sum((CACHE_DIR / f"{v['vid']}.heatmap.json").exists() for v in targets)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    ts_tag = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = OUT_DIR / f"step1_cache_backfill_summary_{ts_tag}.json"
    _atomic_write_json(out_path, summary)

    print(f"目标视频: {summary['total_targets']}")
    print(f"story 候选: {summary['story_candidates']} | data 候选: {summary['data_candidates']}")
    print(f"写入 meta: {summary['meta_written']} | heatmap: {summary['heatmap_written']} | subs: {summary['subs_written']}")
    print(f"写入 story: {summary['story_written']} | data: {summary['data_written']}")
    print(f"完成后缓存覆盖: story={summary['story_ready_after']}/{summary['total_targets']} | data={summary['data_ready_after']}/{summary['total_targets']}")
    print(f"缺 story: {len(summary['missing_story'])} | 缺 data: {len(summary['missing_data'])}")
    print(f"汇总: {out_path}")


if __name__ == "__main__":
    main()
