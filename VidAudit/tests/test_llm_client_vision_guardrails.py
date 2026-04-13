from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _load_module(path: Path, module_name: str):
    sys.path.insert(0, str(ROOT))
    try:
        spec = importlib.util.spec_from_file_location(module_name, path)
        if spec is None or spec.loader is None:
            raise RuntimeError(f"无法加载模块: {path}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)
        return module
    finally:
        try:
            sys.path.remove(str(ROOT))
        except ValueError:
            pass


def test_llm_chat_vision_allows_disabling_min_result_len(monkeypatch: pytest.MonkeyPatch):
    module = _load_module(ROOT / "lib" / "llm_client.py", "llm_client_vision_guardrails_test")

    def fake_retry_loop_candidates(**kwargs):
        should_retry = kwargs["should_retry_content_fn"]
        payload = {
            "short_retries": should_retry("太短了")[0],
            "long_retries": should_retry("x" * 240)[0],
        }
        return json.dumps(payload, ensure_ascii=False), 0.01, {"_used_model": "MiMo-V2-Omni"}

    monkeypatch.setattr(module, "_retry_loop_candidates", fake_retry_loop_candidates)

    content, elapsed, usage = module.llm_chat_vision(
        "MiMo-V2-Omni",
        "system",
        "user",
        "data:image/png;base64,Zm9v",
        candidates=[{"model": "MiMo-V2-Omni", "endpoint": "mcfan", "base_url": "https://api.mcfan.tv/v1", "api_key": "demo-key", "candidate_index": 0}],
        min_result_len=0,
    )

    payload = json.loads(content)
    assert elapsed == 0.01
    assert usage["_used_model"] == "MiMo-V2-Omni"
    assert payload["short_retries"] is False
    assert payload["long_retries"] is False


def test_extract_content_prefers_actual_content_over_reasoning_trace():
    module = _load_module(ROOT / "lib" / "llm_client.py", "llm_client_reasoning_extract_test")

    payload = {
        "choices": [{
            "message": {
                "content": "收到",
                "reasoning_content": "Here's a thinking process:\n1. analyze\n2. answer 收到",
            }
        }]
    }

    assert module._extract_content(payload) == "收到"



def test_extract_content_falls_back_to_reasoning_only_when_content_empty():
    module = _load_module(ROOT / "lib" / "llm_client.py", "llm_client_reasoning_fallback_test")

    payload = {
        "choices": [{
            "message": {
                "content": "   ",
                "reasoning_content": "<think>internal</think>最终答案",
            }
        }]
    }

    assert module._extract_content(payload) == "最终答案"
