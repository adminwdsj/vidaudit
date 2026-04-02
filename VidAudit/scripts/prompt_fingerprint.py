#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
PROMPTS_DIR = BASE / "prompts"


def _git_common_dir() -> Path | None:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--git-common-dir"],
            cwd=BASE,
            capture_output=True,
            text=True,
            check=True,
        )
        common_dir = Path(proc.stdout.strip()).resolve()
        return common_dir
    except Exception:
        return None


def _resolve_fingerprints_path() -> Path:
    override = os.environ.get("VIDAUDIT_DATA_DIR", "").strip()
    candidates: list[Path] = []
    if override:
        candidates.append(Path(override) / "prompt_fingerprints.json")
    candidates.append(BASE / "data" / "prompt_fingerprints.json")

    common_dir = _git_common_dir()
    if common_dir is not None:
        repo_root = common_dir.parent
        candidates.append(repo_root / "VidAudit" / "data" / "prompt_fingerprints.json")

    for ancestor in BASE.parents:
        candidates.append(ancestor / "VidAudit" / "data" / "prompt_fingerprints.json")
    return next((path for path in candidates if path.exists()), candidates[0])


FINGERPRINTS_PATH = _resolve_fingerprints_path()


def _is_public_active_prompt(path: Path) -> bool:
    rel = path.relative_to(PROMPTS_DIR).as_posix()
    if rel == "README.md":
        return False
    if "/_archive/" in rel or "/_archived/" in rel or rel.startswith("_archive/") or rel.startswith("_archived/"):
        return False
    if rel == "step-01-03-cover/common.md":
        return False
    if rel == "cover/analyst_generic_v9.md":
        return False
    if rel == "cover/training_analysis.md":
        return False
    return path.suffix == ".md"


def _iter_prompt_files() -> list[Path]:
    files = [path for path in PROMPTS_DIR.rglob("*.md") if _is_public_active_prompt(path)]
    deduped = sorted({path.resolve(): path for path in files}.values(), key=lambda p: str(p.relative_to(BASE)))
    return deduped



def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()



def collect_fingerprints() -> dict[str, str]:
    result: dict[str, str] = {}
    for path in _iter_prompt_files():
        rel = path.relative_to(BASE).as_posix()
        result[rel] = _sha256(path)
    return result



def load_saved_fingerprints() -> dict[str, str]:
    if not FINGERPRINTS_PATH.exists():
        return {}
    try:
        payload = json.loads(FINGERPRINTS_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}
    files = payload.get("files", {}) if isinstance(payload, dict) else {}
    return files if isinstance(files, dict) else {}



def compare_fingerprints(current: dict[str, str], saved: dict[str, str]) -> list[str]:
    changed: list[str] = []
    keys = sorted(set(current) | set(saved))
    for key in keys:
        if current.get(key) != saved.get(key):
            changed.append(key)
    return changed



def update_fingerprints() -> int:
    files = collect_fingerprints()
    FINGERPRINTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "generated_at": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(),
        "base": BASE.as_posix(),
        "files": files,
    }
    FINGERPRINTS_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"UPDATED {FINGERPRINTS_PATH.relative_to(BASE).as_posix()} ({len(files)} files)")
    return 0



def check_prompt_fingerprints(*, quiet: bool = False) -> tuple[bool, list[str]]:
    current = collect_fingerprints()
    saved = load_saved_fingerprints()
    if not saved:
        if not quiet:
            print("WARNING 未找到 prompt_fingerprints.json，请先运行 --update 建立基线")
        return False, sorted(current.keys())

    changed = compare_fingerprints(current, saved)
    if changed:
        if not quiet:
            print("WARNING 检测到 prompt 指纹变化，请跑一次完整回归：")
            for item in changed:
                print(f"- {item}")
        return False, changed

    if not quiet:
        print(f"OK prompt 指纹未变化（{len(current)} files）")
    return True, []



def main() -> int:
    parser = argparse.ArgumentParser(description="Prompt 指纹检查")
    parser.add_argument("--update", action="store_true", help="刷新 prompt 指纹基线")
    args = parser.parse_args()

    if args.update:
        return update_fingerprints()

    ok, _ = check_prompt_fingerprints()
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
