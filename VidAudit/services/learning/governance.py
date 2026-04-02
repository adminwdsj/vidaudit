from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path

from lib.db import insert_evaluation_run

BASE_DIR = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = BASE_DIR / "scripts"


def _run_python(script_name: str) -> tuple[str, int, str]:
    script = SCRIPTS_DIR / script_name
    proc = subprocess.run(
        [sys.executable, str(script)],
        cwd=BASE_DIR,
        capture_output=True,
        text=True,
    )
    return script_name, proc.returncode, (proc.stdout or proc.stderr or "").strip()


def run_learning_governance_suite(*, include_cover_benchmark: bool = False, include_heatmap: bool = False, proposal_id: str = "") -> dict:
    checks = [
        _run_python("prompt_fingerprint.py"),
        _run_python("regression_check.py"),
    ]
    if include_cover_benchmark:
        checks.append(_run_python("cover_ab_backtest.py"))
    if include_heatmap:
        checks.append(_run_python("heatmap_calibrate.py"))

    failed = [name for name, code, _ in checks if code != 0]
    result = {
        "checks": [
            {
                "name": name,
                "exit_code": code,
                "output": output,
            }
            for name, code, output in checks
        ],
        "passed": not failed,
        "failed_checks": failed,
    }
    evaluation_id = hashlib.sha256(f"governance:{proposal_id}:{include_cover_benchmark}:{include_heatmap}:{len(checks)}".encode("utf-8")).hexdigest()[:24]
    insert_evaluation_run(
        evaluation_id=evaluation_id,
        proposal_id=proposal_id,
        runner_name="learning_governance_suite",
        baseline_label="current_mainline",
        candidate_label=proposal_id or "shadow_cycle",
        dataset_name="regression+optional_benchmarks",
        status="passed" if result["passed"] else "failed",
        result_summary=result,
    )
    result["evaluation_id"] = evaluation_id
    return result
