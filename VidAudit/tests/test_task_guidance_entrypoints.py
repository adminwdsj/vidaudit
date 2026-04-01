from __future__ import annotations

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT / "audit-web-astro"


def _run_node(script: str) -> str:
    result = subprocess.run(
        ["node", "--experimental-strip-types", "--input-type=module", "-e", script],
        cwd=FRONTEND_DIR,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


def test_task_guidance_treats_completed_but_retryable_sync_as_warning():
    script = """
import { getSubmitGuidanceTitle, getSubmitGuidanceTone, shouldTreatTaskAsWarning } from './src/lib/task-guidance.ts';
const task = {
  status: 'completed',
  can_retry_sync: true,
  artifact_summary: { report_ready: true, summary_ready: false, meta_ready: true, artifact_incomplete: true }
};
console.log(JSON.stringify({
  warning: shouldTreatTaskAsWarning(task),
  title: getSubmitGuidanceTitle(task),
  tone: getSubmitGuidanceTone(task)
}));
"""
    output = _run_node(script)
    payload = json.loads(output)
    assert payload["warning"] is True
    assert payload["tone"] == "danger"
    assert "还没收干净" in payload["title"]
