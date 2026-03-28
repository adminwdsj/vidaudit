#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path
import sys

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from lib.story_compare_manifest import write_story_compare_manifest


def main() -> None:
    manifest_path, manifest = write_story_compare_manifest()
    print(f"manifest: {manifest_path}")
    print(f"runs: {manifest.get('run_count', 0)}")
    print(f"models: {', '.join(manifest.get('models', []))}")


if __name__ == "__main__":
    main()
