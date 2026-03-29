"""前端构建产物冒烟测试。"""
from __future__ import annotations

import socket
import subprocess
import sys
import time
import urllib.request
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT / "audit-web-astro"
DIST_DIR = FRONTEND_DIR / "dist"

KNOWN_VIDEO_REPORT = "/r/-7AhPzV6yi8/index.html"
KNOWN_TEXT_REPORT = "/r/txt_790cb1269b38_194422/index.html"


class DistRequestHandler(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, format: str, *args):
        return



def _pick_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


pytestmark = pytest.mark.smoke



def _wait_for_port(host: str, port: int, timeout: float = 30.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection((host, port), timeout=1):
                return
        except OSError:
            time.sleep(0.2)
    raise TimeoutError(f"预览服务未在 {timeout:.0f}s 内启动: {host}:{port}")



def _fetch_text(url: str) -> str:
    return urllib.request.urlopen(url, timeout=5).read().decode("utf-8", errors="ignore")



def _wait_for_page_ready(base_url: str, expected_text: str, timeout: float = 30.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            html = _fetch_text(base_url)
            if expected_text in html:
                return
        except Exception:
            pass
        time.sleep(0.2)
    raise TimeoutError(f"页面在 {timeout:.0f}s 内未出现预期文本: {expected_text}")



@pytest.fixture(scope="module")
def preview_server():
    if not DIST_DIR.exists():
        subprocess.run(["npm", "run", "build"], cwd=FRONTEND_DIR, check=True)

    port = _pick_free_port()
    handler = partial(DistRequestHandler, directory=str(DIST_DIR))
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        _wait_for_port("127.0.0.1", port, timeout=30)
        base_url = f"http://127.0.0.1:{port}"
        _wait_for_page_ready(base_url, "任务与报告共用一个主列表", timeout=30)
        yield base_url
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)



def test_frontend_smoke(preview_server):
    base_url = preview_server
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()

        page.goto(base_url)
        page.wait_for_load_state("domcontentloaded")
        body = page.locator("body")
        expect(body).to_contain_text("任务与报告共用一个主列表")

        video_detail_html = _fetch_text(f"{base_url}{KNOWN_VIDEO_REPORT}")
        assert "V7 参考评级" in video_detail_html
        assert "综合评分" in video_detail_html
        assert "前提解剖" in video_detail_html
        assert "诊断阶段" in video_detail_html
        assert "评分阶段" in video_detail_html

        text_detail_html = _fetch_text(f"{base_url}{KNOWN_TEXT_REPORT}")
        assert "V7 参考评级" in text_detail_html
        assert "评分与预测" in text_detail_html

        browser.close()


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__]))
