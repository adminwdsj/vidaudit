#!/usr/bin/env python3
"""视觉探活脚本：快速确认模型今天能不能真看图。"""
from __future__ import annotations

import argparse
import base64
import json
import mimetypes
import sys
from pathlib import Path
from urllib.parse import urlparse

BASE = Path(__file__).resolve().parent.parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

from lib.llm_client import llm_chat_vision, resolve_endpoint

DEFAULT_SYSTEM = "你是视觉探活分析器。只能根据图像回答；看不清就明确说不确定。输出纯文本，不要 markdown。"
DEFAULT_USER = (
    "请严格按下面 5 行回答：\n"
    "[1] 这张图的整体类型\n"
    "[2] 主要主体或人物是什么\n"
    "[3] 画面布局最显眼的结构是什么\n"
    "[4] 图里最明显的文字或符号是什么；没有就写无\n"
    "[5] 这张图想传达的情绪或钩子是什么\n"
)


def _guess_mime(path: Path) -> str:
    guessed, _ = mimetypes.guess_type(path.name)
    if guessed:
        return guessed
    suffix = path.suffix.lower()
    if suffix == ".png":
        return "image/png"
    if suffix == ".webp":
        return "image/webp"
    if suffix == ".gif":
        return "image/gif"
    return "image/jpeg"


def _is_remote_image(source: str) -> bool:
    parsed = urlparse(source)
    return parsed.scheme in {"http", "https"}


def _prepare_image_source(source: str) -> tuple[str, dict]:
    if source.startswith("data:"):
        return source, {
            "source": source[:48] + ("..." if len(source) > 48 else ""),
            "kind": "data_url",
        }
    if _is_remote_image(source):
        return source, {
            "source": source,
            "kind": "remote_url",
        }

    path = Path(source).expanduser()
    if not path.is_absolute():
        path = (Path.cwd() / path).resolve()
    if not path.exists():
        raise FileNotFoundError(f"图片不存在: {path}")
    mime = _guess_mime(path)
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    data_url = f"data:{mime};base64,{encoded}"
    return data_url, {
        "source": str(path),
        "kind": "data_url",
        "mime": mime,
        "bytes": path.stat().st_size,
    }


def _build_probe_request(model: str, endpoint: str, image_kind: str, min_result_len: int) -> dict:
    return {
        "model": model,
        "endpoint": endpoint,
        "image_kind": image_kind,
        "min_result_len": min_result_len,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="探测视觉模型是否能稳定看图")
    parser.add_argument("--image", required=True, help="本地图片路径、远程图片 URL，或 data URL")
    parser.add_argument("--model", action="append", required=True, help="要测试的模型名，可重复传多次")
    parser.add_argument("--endpoint", default="mcfan", help="model-settings.json 里的 endpoint 名，默认 mcfan")
    parser.add_argument("--system", default=DEFAULT_SYSTEM, help="system prompt")
    parser.add_argument("--prompt", default=DEFAULT_USER, help="user prompt")
    parser.add_argument("--max-tokens", type=int, default=1200, help="最大输出 token")
    parser.add_argument("--temperature", type=float, default=0.2, help="温度")
    parser.add_argument("--retries", type=int, default=1, help="每个模型最多重试次数")
    parser.add_argument("--timeout", type=int, default=180, help="单模型 timeout 秒数")
    parser.add_argument("--min-result-len", type=int, default=0, help="视觉输出最短长度门槛；探活默认关闭")
    parser.add_argument("--dry-run", action="store_true", help="只打印将要发送的请求，不实际调用")
    args = parser.parse_args()

    prepared_image, image_info = _prepare_image_source(args.image)
    base_url, api_key = resolve_endpoint(args.endpoint)
    requests = [
        _build_probe_request(model, args.endpoint, image_info["kind"], args.min_result_len)
        for model in args.model
    ]

    if args.dry_run:
        print(json.dumps({
            "dry_run": True,
            "endpoint": {"name": args.endpoint, "base_url": base_url},
            "image": image_info,
            "requests": requests,
        }, ensure_ascii=False, indent=2))
        return

    results: list[dict] = []
    for model in args.model:
        candidate = {
            "model": model,
            "endpoint": args.endpoint,
            "base_url": base_url,
            "api_key": api_key,
            "candidate_index": 0,
        }
        try:
            content, elapsed, usage = llm_chat_vision(
                model,
                args.system,
                args.prompt,
                prepared_image,
                max_tokens=args.max_tokens,
                temperature=args.temperature,
                retries=args.retries,
                timeout=args.timeout,
                base_url=base_url,
                api_key=api_key,
                candidates=[candidate],
                min_result_len=args.min_result_len,
                request_meta={"stage": "vision_probe", "probe": "vision_probe.py"},
            )
            results.append({
                "model": model,
                "ok": True,
                "elapsed_sec": round(float(elapsed), 3),
                "used_model": usage.get("_used_model") or model,
                "used_endpoint": usage.get("_used_endpoint") or args.endpoint,
                "response_len": len(content),
                "content": content,
            })
        except Exception as exc:
            results.append({
                "model": model,
                "ok": False,
                "error": str(exc),
            })

    print(json.dumps({
        "dry_run": False,
        "endpoint": {"name": args.endpoint, "base_url": base_url},
        "image": image_info,
        "requests": requests,
        "results": results,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
