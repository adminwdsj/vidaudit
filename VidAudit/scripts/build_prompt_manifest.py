#!/usr/bin/env python3
"""Generate prompt model manifest for frontend usage."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
PROMPTS = BASE / "prompts"
OUT = BASE / "audit-web-astro" / "public" / "model-manifest.json"


def list_translate_models() -> list[str]:
    root = PROMPTS / "translate"
    if not root.exists():
        return []
    return sorted(p.name for p in root.iterdir() if p.is_dir())


def main() -> None:
    translate = list_translate_models()

    manifest = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "models": translate,
        "sources": {
            "translate": translate,
        },
    }

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"✅ model manifest: {OUT}")


if __name__ == "__main__":
    main()
