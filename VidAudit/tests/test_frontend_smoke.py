"""前端构建产物冒烟测试。"""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT / "audit-web-astro"

pytestmark = pytest.mark.smoke



def _resolve_fallback_node_modules_dir() -> Path | None:
    local_node_modules = FRONTEND_DIR / "node_modules"
    candidates = [local_node_modules]
    for ancestor in ROOT.parents:
        candidates.append(ancestor / "VidAudit" / "audit-web-astro" / "node_modules")
    for candidate in candidates:
        astro_package = candidate / "astro"
        if astro_package.exists():
            return candidate
    return None



def _prepare_frontend_node_modules() -> Path | None:
    local_node_modules = FRONTEND_DIR / "node_modules"
    if local_node_modules.exists():
        return None
    fallback_node_modules = _resolve_fallback_node_modules_dir()
    if fallback_node_modules is None or fallback_node_modules == local_node_modules:
        return None
    local_node_modules.symlink_to(fallback_node_modules, target_is_directory=True)
    return local_node_modules



def _is_port_open(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=1):
            return True
    except OSError:
        return False



def _wait_for_port(host: str, port: int, timeout: float = 30.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection((host, port), timeout=1):
                return
        except OSError:
            time.sleep(0.5)
    raise TimeoutError(f"预览服务未在 {timeout:.0f}s 内启动: {host}:{port}")



def _pick_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])



@pytest.fixture(scope="module")
def preview_server():
    port = _pick_free_port()
    env = os.environ.copy()
    prepared_node_modules = _prepare_frontend_node_modules()
    process = None
    try:
        subprocess.run(["npm", "run", "build"], cwd=FRONTEND_DIR, check=True, env=env)
        process = subprocess.Popen(
            ["npm", "run", "preview", "--", "--host", "127.0.0.1", "--port", str(port)],
            cwd=FRONTEND_DIR,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            env=env,
        )
        _wait_for_port("127.0.0.1", port, timeout=30)
        yield f"http://127.0.0.1:{port}"
    finally:
        if process is not None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        if prepared_node_modules is not None and prepared_node_modules.is_symlink():
            prepared_node_modules.unlink()



def test_frontend_smoke(preview_server):
    base_url = preview_server
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()

        page.goto(base_url)
        page.wait_for_load_state("domcontentloaded")

        report_links = page.locator('a[href^="/r/"]')
        expect(report_links.first).to_be_visible(timeout=10000)
        assert report_links.count() >= 1, "首页没有报告列表项"

        first_href = report_links.first.get_attribute("href")
        assert first_href, "首页第一条报告缺少链接"

        page.goto(f"{base_url}{first_href}")
        page.wait_for_load_state("domcontentloaded")

        expect(page.get_by_text("评分与预测").first).to_be_visible(timeout=10000)
        detail_text = page.locator("body")
        expect(detail_text).to_contain_text("综合评级")
        expect(detail_text).to_contain_text("台词引导力")

        score_breakdown_cards = page.locator(".detail-score-breakdown__card")
        assert score_breakdown_cards.count() >= 1, "顶部七维拆解没有渲染出来"
        assert page.locator(".ov-dims-wrap").count() == 0, "正文不应再重复渲染旧版总评维度条"

        stage_area = page.locator(".detail-stage-results")
        expect(stage_area).to_be_visible(timeout=10000)
        expect(stage_area).to_contain_text("前提解剖")
        expect(stage_area).to_contain_text("诊断阶段")
        expect(stage_area).to_contain_text("评分阶段")

        stage_buttons = stage_area.locator("button")
        assert stage_buttons.count() >= 5, f"StageResults 阶段标签不足 5 个，实际 {stage_buttons.count()} 个"

        browser.close()


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__]))
