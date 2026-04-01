from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lib.task_logging import install_print_router, task_print_context, submit_with_print_context


install_print_router()


def test_submit_with_print_context_propagates_sink_to_worker_thread():
    lines: list[str] = []

    def worker() -> None:
        print("worker-line", flush=True)

    with task_print_context(lines.append):
        with ThreadPoolExecutor(max_workers=1) as pool:
            submit_with_print_context(pool, worker).result()

    assert lines == ["worker-line"]
