#!/usr/bin/env python3
from __future__ import annotations

import json
from pathlib import Path

from lib.llm_client import llm_chat

ROOT = Path(__file__).resolve().parent.parent
PROMPT_PATH = ROOT / "prompts" / "step3" / "distiller.md"
TEXT_PATH = ROOT / "docs" / ".sub_cache" / "txt_c0de8a1efc0b_173130.zh.txt"
REPORT_PATH = ROOT / "docs" / ".sub_cache" / "txt_c0de8a1efc0b_173130.report.md"

MODELS = [
    "Gemini-CS-46",
    "Gemini-3-Flash",
]

DEFAULT_MAX_TOKENS = 8000
DEFAULT_TIMEOUT = 300
DEFAULT_TEMPERATURE = 0.2
MIN_RESULT_LEN = 200


def build_user_prompt(text: str, existing_report: str) -> str:
    excerpt = text[:5000]
    return (
        "## 测试目的\n"
        "验证模型在富提示词 + 真实长文本输入下是否会被拒绝、超时或返回空内容。\n\n"
        "## 文本材料\n"
        f"{excerpt}\n\n"
        "## 参考报告片段\n"
        f"{existing_report[:4000]}\n"
    )


def main() -> None:
    system_prompt = PROMPT_PATH.read_text(encoding="utf-8")
    text = TEXT_PATH.read_text(encoding="utf-8")
    report = REPORT_PATH.read_text(encoding="utf-8")
    user_prompt = build_user_prompt(text, report)

    results = []
    for model in MODELS:
        print(f"\n=== TEST {model} ===", flush=True)
        try:
            content, elapsed, usage = llm_chat(
                model,
                system_prompt,
                user_prompt,
                max_tokens=DEFAULT_MAX_TOKENS,
                temperature=DEFAULT_TEMPERATURE,
                timeout=DEFAULT_TIMEOUT,
                candidates=[
                    {
                        "model": model,
                        "endpoint": "mcfan",
                        "base_url": "https://api.mcfan.tv/v1",
                        "api_key": "sk-cursor",
                        "candidate_index": 0,
                    }
                ],
                min_result_len=MIN_RESULT_LEN,
            )
            result = {
                "model": model,
                "ok": True,
                "elapsed": round(elapsed, 2),
                "used_model": usage.get("_used_model") or model,
                "used_endpoint": usage.get("_used_endpoint") or "mcfan",
                "content_preview": content[:500],
            }
            print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)
            results.append(result)
        except Exception as e:
            result = {
                "model": model,
                "ok": False,
                "error": repr(e),
            }
            print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)
            results.append(result)

    out = ROOT / "docs" / "model_test_results.json"
    out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nSaved to {out}", flush=True)


if __name__ == "__main__":
    main()
