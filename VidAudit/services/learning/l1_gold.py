from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from lib.common_utils import BASE_DIR, load_env_value
from lib.db import list_learning_samples, upsert_learning_sample


def _samples_path() -> Path:
    override = os.environ.get("L1_GOLD_SAMPLES_FILE", "").strip() or load_env_value("L1_GOLD_SAMPLES_FILE", default="")
    return Path(override) if override else (BASE_DIR / "config" / "l1_gold_samples.json")


def load_l1_gold_samples() -> list[dict]:
    path = _samples_path()
    if not path.exists():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    rows = payload.get("samples") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return []
    normalized = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        sample_id = str(row.get("id") or "").strip() or hashlib.sha256(json.dumps(row, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]
        normalized.append(
            {
                "id": sample_id,
                "band": str(row.get("band") or "mid").strip() or "mid",
                "mode": str(row.get("mode") or "video").strip() or "video",
                "title": str(row.get("title") or sample_id).strip(),
                "excerpt": str(row.get("excerpt") or "").strip(),
                "rationale": str(row.get("rationale") or "").strip(),
            }
        )
    return normalized


def sync_l1_gold_samples() -> dict:
    samples = load_l1_gold_samples()
    inserted = 0
    for sample in samples:
        upsert_learning_sample(
            sample_id=f"l1_gold::{sample['id']}",
            attempt_id="",
            task_id="",
            vid=f"l1_gold::{sample['id']}",
            sample_class="l1_gold",
            source_label="l1_gold_config",
            payload=sample,
        )
        inserted += 1
    return {"count": inserted, "samples": samples}


def list_l1_gold_samples(limit: int = 50) -> list[dict]:
    rows = list_learning_samples(sample_class="l1_gold", source_label="l1_gold_config", limit=limit)
    items: list[dict] = []
    for row in rows:
        try:
            payload = json.loads(str(row.get("payload_json") or "{}"))
        except Exception:
            payload = {}
        if isinstance(payload, dict):
            items.append(payload)
    return items
