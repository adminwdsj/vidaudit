#!/usr/bin/env python3
"""Build audit-web/report-manifest.json from local report files."""
from __future__ import annotations

import json
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
SRC = BASE / "audit-web-astro" / "public" / "reports"
OUT = SRC / "report-manifest.json"

PREFIX = "prompt-test-"

ORDER = [
    "prompt-test-step3-v2.md",
    "prompt-test-step2-v4.md",
    "prompt-test-step1-v10.md",
    "prompt-test-step1-v9.md",
    "prompt-test-step1-v8.md",
    "prompt-test-step1-v7.md",
    "prompt-test-step1-v6.md",
    "prompt-test-step1-v5.md",
    "prompt-test-step1-v4.md",
    "prompt-test-step1-v3b.md",
    "prompt-test-step1-v3.md",
    "prompt-test-step1-v2.md",
    "prompt-test-step2-v3.md",
    "prompt-test-step2-v2.md",
    "prompt-test-step2-v1.md",
    "prompt-test-step3-v1.md",
    "prompt-test-serial-v1.md",
    "prompt-test-focused-v1.md",
    "prompt-test-ab-compare.md",
    "prompt-test-result.md",
]


def label_for(name: str) -> str:
    stem = name.replace(".md", "")
    stem = stem.replace(PREFIX, "")
    return stem.replace("-", " ").title()


def main() -> None:
    files = [p.name for p in SRC.glob("*.md") if p.name.startswith(PREFIX)]
    files_set = set(files)

    ordered = [f for f in ORDER if f in files_set]
    rest = sorted([f for f in files if f not in ordered])
    final = ordered + rest

    manifest = {"reports": [{"label": label_for(f), "file": f} for f in final]}
    OUT.write_text(json.dumps(manifest, ensure_ascii=True, indent=2), encoding="utf-8")
    print(f"✅ reports: {len(final)}")


if __name__ == "__main__":
    main()
