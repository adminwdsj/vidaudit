#!/usr/bin/env python3
"""
封面评分多模型横向对比测试服务器。
同一封面 + v9 prompt → 同时用多个模型并行评分 → 对比结果。

用法：
  python3 scripts/cover_ab_test.py
  # 然后打开 http://localhost:8765
"""
from __future__ import annotations

import base64
import json
import io
import re
import ssl
import sys
import urllib.request
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from lib.llm_client import (
    llm_chat_vision,
    get_llm_base_url,
    get_llm_api_key,
)

PORT = 8765
HTML_PATH = BASE_DIR / "cover_ab_test.html"
PROMPT_V6_PATH = BASE_DIR / "prompts" / "cover" / "analyst_generic.md"
PROMPT_V9_PATH = BASE_DIR / "prompts" / "cover" / "analyst_generic_v9.md"

V9_MODELS = [
    {"id": "gemini-3-free", "label": "v9 · Gemini 3 Free"},
    {"id": "Gemini-3-Flash", "label": "v9 · Gemini 3 Flash（封面评分首选）"},
    {"id": "Claude-S-46", "label": "v9 · Claude-S-46"},
]

DEFAULT_MAX_TOKENS = 8000
DEFAULT_TIMEOUT = 300
DEFAULT_TEMPERATURE = 0.3
MAX_WORKERS = 4

sys.stdout.reconfigure(line_buffering=True)

try:
    _ssl_ctx = ssl._create_unverified_context()
except Exception:
    _ssl_ctx = None


def _load_prompt(path: Path) -> str:
    text = path.read_text("utf-8")
    m = re.match(r"^```\w*\n([\s\S]*?)\n```$", text.strip())
    if m:
        return m.group(1)
    return text


def _fetch_thumbnail_b64(vid: str) -> str | None:
    urls = [
        f"https://i.ytimg.com/vi/{vid}/maxresdefault.jpg",
        f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
    ]
    ctx = _ssl_ctx or ssl.create_default_context()
    for url in urls:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=15, context=ctx) as resp:
                data = resp.read()
            if len(data) > 1000:
                return base64.b64encode(data).decode("ascii")
        except Exception:
            continue
    return None


def _fetch_video_info(vid: str) -> dict:
    """用 YouTube Data API 获取视频信息（标题、频道、播放量、发布时间等）。"""
    info: dict = {"title": "", "channel": "", "view_count": 0, "published": ""}
    try:
        env_path = BASE_DIR / ".env"
        api_key = ""
        if env_path.exists():
            for line in env_path.read_text("utf-8").splitlines():
                if line.strip().startswith("YOUTUBE_API_KEY="):
                    api_key = line.split("=", 1)[1].strip().strip('"').strip("'")
        if not api_key:
            return info
        url = (
            f"https://www.googleapis.com/youtube/v3/videos"
            f"?part=snippet,statistics&id={vid}&key={api_key}"
        )
        ctx = _ssl_ctx or ssl.create_default_context()
        req = urllib.request.Request(url, headers={"User-Agent": "CoverABTest/1.0"})
        with urllib.request.urlopen(req, timeout=10, context=ctx) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        items = data.get("items", [])
        if items:
            snippet = items[0].get("snippet", {})
            stats = items[0].get("statistics", {})
            info["title"] = snippet.get("title", "")
            info["channel"] = snippet.get("channelTitle", "")
            info["published"] = snippet.get("publishedAt", "")[:10]
            info["view_count"] = int(stats.get("viewCount", 0))
    except Exception:
        pass
    return info


def _thumb_metrics(vid: str) -> dict | None:
    try:
        from PIL import Image
        ctx = _ssl_ctx or ssl.create_default_context()
        url = f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
        data = urllib.request.urlopen(url, timeout=15, context=ctx).read()
        image = Image.open(io.BytesIO(data)).convert("RGB").resize((168, 94))
        gray = list(image.convert("L").getdata())
        avg_b = sum(gray) / len(gray) if gray else 128
        contrast = (max(gray) - min(gray)) if gray else 0
        return {"avg_brightness": round(avg_b, 1), "contrast": contrast}
    except Exception:
        return None


def analyze_one(vid: str, video_info: dict, image_b64: str, prompt_text: str,
                model_id: str, model_label: str) -> dict:
    """用指定模型对封面做 v9 评分。"""
    image_url = f"data:image/jpeg;base64,{image_b64}"
    metrics = _thumb_metrics(vid)
    metrics_str = ""
    if metrics:
        metrics_str = f"\n- 平均亮度: {metrics['avg_brightness']}\n- 对比度: {metrics['contrast']}\n"

    title = video_info.get("title", "")
    channel = video_info.get("channel", "")
    view_count = video_info.get("view_count", 0)

    user_msg = (
        f"## 视频信息\n"
        f"- 标题: {title}\n"
        f"- 频道: {channel}\n"
        f"- 播放量: {view_count:,}\n"
        f"{metrics_str}\n"
        f"请分析这张封面。"
    )

    base_url = get_llm_base_url()
    api_key = get_llm_api_key()
    candidates = [{"model": model_id, "base_url": base_url, "api_key": api_key}]

    try:
        out, elapsed, usage = llm_chat_vision(
            model_id, prompt_text, user_msg, image_url,
            max_tokens=DEFAULT_MAX_TOKENS,
            temperature=DEFAULT_TEMPERATURE,
            timeout=DEFAULT_TIMEOUT,
            base_url=base_url, api_key=api_key,
            candidates=candidates,
        )
        used_model = str(usage.get("_used_model") or model_id)
        return {
            "label": model_label,
            "model_id": model_id,
            "status": "ok",
            "content": out,
            "model": used_model,
            "elapsed": round(elapsed, 1),
            "tokens": usage.get("total_tokens", 0),
        }
    except Exception as e:
        return {
            "label": model_label,
            "model_id": model_id,
            "status": "error",
            "content": str(e)[:500],
            "model": model_id,
            "elapsed": 0,
            "tokens": 0,
        }


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/" or self.path == "/index.html":
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(HTML_PATH.read_bytes())
        else:
            self.send_response(404)
            self.end_headers()

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "POST, GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_POST(self):
        if self.path == "/api/analyze":
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            vid = body.get("vid", "").strip()
            selected_models = body.get("models", [m["id"] for m in V9_MODELS])

            m = re.search(r"(?:v=|youtu\.be/|shorts/)([\w-]{11})", vid)
            if m:
                vid = m.group(1)

            if not vid or len(vid) != 11:
                self._json_resp(400, {"error": "请输入有效的 YouTube 视频 ID 或 URL"})
                return

            print(f"\n🔍 分析视频: {vid}", flush=True)

            video_info = _fetch_video_info(vid)
            print(f"   标题: {video_info['title'] or '(未获取)'}", flush=True)
            print(f"   频道: {video_info['channel']}", flush=True)
            print(f"   播放: {video_info['view_count']:,}", flush=True)

            thumb_b64 = _fetch_thumbnail_b64(vid)
            if not thumb_b64:
                self._json_resp(400, {"error": "无法获取视频封面"})
                return

            prompt_v6 = _load_prompt(PROMPT_V6_PATH)
            prompt_v9 = _load_prompt(PROMPT_V9_PATH)

            v6_model = selected_models[0] if selected_models else V9_MODELS[0]["id"]

            run_v9 = [m for m in V9_MODELS if m["id"] in selected_models]
            if not run_v9:
                run_v9 = V9_MODELS

            total_tasks = 1 + len(run_v9)
            print(f"   并行调用 {total_tasks} 个任务（v6×1 + v9×{len(run_v9)}）...", flush=True)

            workers = min(total_tasks, MAX_WORKERS)
            with ThreadPoolExecutor(max_workers=workers) as pool:
                f_v6 = pool.submit(
                    analyze_one, vid, video_info, thumb_b64,
                    prompt_v6, v6_model, f"v6 · {v6_model}"
                )
                v9_futures = [
                    pool.submit(
                        analyze_one, vid, video_info, thumb_b64,
                        prompt_v9, mdl["id"], mdl["label"]
                    )
                    for mdl in run_v9
                ]

                r_v6 = f_v6.result()
                print(f"   {r_v6['label']}: {r_v6['status']} | {r_v6['elapsed']}s", flush=True)

                results = [r_v6]
                for f in v9_futures:
                    r = f.result()
                    results.append(r)
                    print(f"   {r['label']}: {r['status']} | {r['elapsed']}s", flush=True)

            self._json_resp(200, {
                "vid": vid,
                "title": video_info["title"],
                "channel": video_info["channel"],
                "view_count": video_info["view_count"],
                "thumbnail": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                "prompt_version": "v9",
                "results": results,
            })

        elif self.path == "/api/models":
            self._json_resp(200, {"models": V9_MODELS})
        else:
            self.send_response(404)
            self.end_headers()

    def _json_resp(self, code, data):
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(json.dumps(data, ensure_ascii=False).encode("utf-8"))

    def log_message(self, format, *args):
        pass


def main():
    print(f"🚀 封面评分多模型对比测试服务器", flush=True)
    print(f"   v6 prompt: {PROMPT_V6_PATH.name}", flush=True)
    print(f"   v9 prompt: {PROMPT_V9_PATH.name}", flush=True)
    print(f"   v9 模型: {[m['id'] for m in V9_MODELS]}", flush=True)
    print(f"   打开浏览器: http://localhost:{PORT}", flush=True)
    print(flush=True)

    server = HTTPServer(("0.0.0.0", PORT), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n⏹ 已停止")
        server.server_close()


if __name__ == "__main__":
    main()
