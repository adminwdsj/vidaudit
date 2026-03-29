#!/usr/bin/env python3
"""Generate prompt model manifest for frontend usage."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
PROMPTS = BASE / "prompts"
OUT = BASE / "audit-web-astro" / "public" / "model-manifest.json"


def list_translate_models() -> set[str]:
    root = PROMPTS / "_archived_v1_prompts" / "translate"
    if not root.exists():
        return set()
    return {p.name for p in root.iterdir() if p.is_dir()}


def list_step_models(step: str) -> set[str]:
    root = PROMPTS / step
    if not root.exists():
        return set()
    models: set[str] = set()
    for f in root.glob("*.md"):
        if not f.is_file():
            continue
        if f.name in {"common.md", "distiller.md"}:
            continue
        models.add(f.stem)
    return models


def main() -> None:
    translate = list_translate_models()
    step1 = list_step_models("step1")
    step2 = list_step_models("step2")

    alias = {
        "gemini-3-pro-high": "gemini-3-pro",
        "Gemini-CS-4-5": "kimi-thinking",
        "gemini-cs-4-5": "kimi-thinking",
    }

    # Only expose models with full prompt coverage
    models_raw = sorted(translate & step1 & step2)
    models = []
    seen = set()
    for m in models_raw:
        canon = alias.get(m, m)
        if canon in seen:
            continue
        seen.add(canon)
        models.append(canon)

    manifest = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "models": models,
        "sources": {
            "translate": sorted(translate),
            "step1": sorted(step1),
            "step2": sorted(step2),
        },
        "aliases": alias,
    }

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"✅ model manifest: {OUT}")


if __name__ == "__main__":
    main()
