from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

try:
    from lib.common_utils import BASE_DIR
except ModuleNotFoundError:
    from common_utils import BASE_DIR

TRAINING_DIR = BASE_DIR / "docs" / ".replay_training"
RESULTS_DIR = TRAINING_DIR / "analysis_story"
MANIFEST_PATH = RESULTS_DIR / "manifest.json"
SCHEMA_VERSION = "story_compare_manifest_v1"


def _safe_load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _suffix_from_name(name: str, prefix: str) -> str:
    if not name.startswith(prefix) or not name.endswith(".json"):
        return ""
    return name[len(prefix) : -5]


def _parse_ts(value: str) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if re.fullmatch(r"\d{8}_\d{6}", text):
        return datetime.strptime(text, "%Y%m%d_%H%M%S").isoformat()
    return text


def _sample_hash(items: list[dict]) -> str:
    keys = sorted({f"{str(item.get('round') or '')}:{str(item.get('vid') or '')}" for item in items if item.get('vid')})
    raw = "\n".join(keys).encode("utf-8")
    return hashlib.sha1(raw).hexdigest()[:10]


def _status_distribution(items: list[dict]) -> dict[str, int]:
    dist: dict[str, int] = {}
    for item in items:
        status = str(item.get("status") or "unknown")
        dist[status] = dist.get(status, 0) + 1
    return dist


def _sum_numeric(items: list[dict], key: str) -> float:
    total = 0.0
    for item in items:
        value = item.get(key)
        if isinstance(value, (int, float)):
            total += float(value)
    return round(total, 3)


def build_story_compare_manifest(results_dir: Path = RESULTS_DIR) -> dict:
    results_dir = Path(results_dir)
    runs: list[dict] = []
    warnings: list[str] = []
    sample_groups: dict[str, dict] = {}

    summary_files = sorted(results_dir.glob("story_summary_*.json"))
    for summary_path in summary_files:
        suffix = _suffix_from_name(summary_path.name, "story_summary_")
        if not suffix:
            continue
        detail_path = results_dir / f"story_detail_{suffix}.json"
        if not detail_path.exists():
            warnings.append(f"missing detail for {summary_path.name}")
            continue

        summary = _safe_load_json(summary_path)
        details = _safe_load_json(detail_path)
        if not isinstance(summary, dict):
            warnings.append(f"invalid summary json: {summary_path.name}")
            continue
        if not isinstance(details, list):
            warnings.append(f"invalid detail json: {detail_path.name}")
            continue

        items = [item for item in details if isinstance(item, dict)]
        status_distribution = _status_distribution(items)
        sample_items: list[dict] = []
        seen_samples: set[str] = set()
        rounds: set[str] = set()
        used_models: dict[str, int] = {}
        failures: list[dict] = []
        fallback_count = 0

        for item in items:
            vid = str(item.get("vid") or "").strip()
            round_name = str(item.get("round") or "").strip()
            if vid:
                sample_key = f"{round_name}:{vid}"
                if sample_key not in seen_samples:
                    seen_samples.add(sample_key)
                    sample_items.append({"vid": vid, "round": round_name})
            if round_name:
                rounds.add(round_name)

            used_model = str(item.get("used_model") or item.get("model") or summary.get("model") or "").strip()
            if used_model:
                used_models[used_model] = used_models.get(used_model, 0) + 1

            if item.get("fallback_used"):
                fallback_count += 1

            status = str(item.get("status") or "unknown")
            if status not in {"ok", "cached", "format_weak"}:
                failures.append(
                    {
                        "vid": vid,
                        "round": round_name,
                        "status": status,
                        "error": str(item.get("error") or "")[:200],
                    }
                )

        total = int(summary.get("total") or len(items))
        analyzed = int(summary.get("analyzed") or 0)
        sample_hash = _sample_hash(sample_items)
        timestamp = str(summary.get("ts") or _parse_ts(suffix.rsplit("_", 2)[-2] + "_" + suffix.rsplit("_", 2)[-1]))
        complete = analyzed >= total and total > 0
        anomaly_tags: list[str] = []
        model_lower = str(summary.get("model") or "").strip().lower()
        if len(failures) > 0:
            anomaly_tags.append("failed")
        if not complete:
            anomaly_tags.append("partial")
        if fallback_count > 0:
            anomaly_tags.append("fallback")
        if model_lower == "groq-gpt-oss-12b":
            anomaly_tags.append("payload_risk")
        if status_distribution.get("format_weak", 0) > 0:
            anomaly_tags.append("format_weak")
        run = {
            "id": suffix,
            "model": str(summary.get("model") or "").strip(),
            "prompt_version": str(summary.get("prompt_version") or "").strip(),
            "pipeline_mode": str(summary.get("pipeline_mode") or "single").strip(),
            "timestamp": timestamp,
            "summary_path": f"analysis_story/{summary_path.name}",
            "detail_path": f"analysis_story/{detail_path.name}",
            "total": total,
            "analyzed": analyzed,
            "complete": complete,
            "status_distribution": status_distribution,
            "failure_count": len(failures),
            "avg_peak_f1": summary.get("avg_peak_f1"),
            "avg_cold_f1": summary.get("avg_cold_f1"),
            "avg_rhythm_deviation": summary.get("avg_rhythm_deviation"),
            "avg_density_ratio": summary.get("avg_density_ratio"),
            "avg_stage_count": summary.get("avg_stage_count"),
            "total_stage_tokens": summary.get("total_stage_tokens", _sum_numeric(items, "total_stage_tokens")),
            "merge_modes": summary.get("merge_modes", []),
            "sample_hash": sample_hash,
            "sample_size": len(sample_items),
            "sample_items": sample_items,
            "rounds": sorted(rounds),
            "used_models": used_models,
            "fallback_count": fallback_count,
            "anomaly_tags": anomaly_tags,
            "total_tokens": _sum_numeric(items, "llm_tokens"),
            "total_elapsed": _sum_numeric(items, "elapsed"),
            "stage_count": _sum_numeric(items, "stage_count"),
            "failures": failures[:20],
        }
        runs.append(run)

        group = sample_groups.setdefault(
            sample_hash,
            {
                "sample_hash": sample_hash,
                "sample_size": len(sample_items),
                "sample_items": sample_items,
                "rounds": sorted(rounds),
                "run_ids": [],
            },
        )
        group["run_ids"].append(suffix)

    runs.sort(key=lambda item: str(item.get("timestamp") or ""), reverse=True)
    group_list = sorted(sample_groups.values(), key=lambda item: (-int(item.get("sample_size") or 0), item.get("sample_hash") or ""))

    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.now().isoformat(),
        "results_dir": str(results_dir),
        "run_count": len(runs),
        "models": sorted({str(run.get("model") or "") for run in runs if run.get("model")}),
        "prompt_versions": sorted({str(run.get("prompt_version") or "") for run in runs if run.get("prompt_version")}),
        "pipeline_modes": sorted({str(run.get("pipeline_mode") or "") for run in runs if run.get("pipeline_mode")}),
        "sample_groups": group_list,
        "runs": runs,
        "warnings": warnings,
    }


def write_story_compare_manifest(results_dir: Path = RESULTS_DIR, manifest_path: Path = MANIFEST_PATH) -> tuple[Path, dict]:
    manifest = build_story_compare_manifest(results_dir)
    manifest_path = Path(manifest_path)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest_path, manifest
