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



def test_ops_monitor_smoke(preview_server):
    base_url = preview_server
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.add_init_script(
            """
            (() => {
              const taskList = [
                {
                  task_id: 'task-ops-1',
                  vid: 'demo_vid',
                  type: 'video',
                  title: '演示任务',
                  status: 'running',
                  progress: 66,
                  stage: 'step-01-06-scoring',
                  error: '',
                  line: '正在评分阶段补齐输出',
                  last_line: '正在评分阶段补齐输出',
                  can_retry_pipeline: true,
                  can_retry_sync: false,
                  source_type: 'youtube',
                  created_at: '2026-04-05T10:00:00Z',
                  updated_at: '2026-04-05T10:00:05Z',
                  request_summary: { total: 2, running: 1, completed: 1, failed: 0 },
                  last_request_at: '2026-04-05T10:00:05Z',
                  has_request_details: true,
                },
              ];
              const requestPayload = {
                task_id: 'task-ops-1',
                vid: 'demo_vid',
                title: '演示任务',
                type: 'video',
                updated_at: '2026-04-05T10:00:05Z',
                summary: { total: 2, running: 1, completed: 1, failed: 0 },
                requests: [
                  {
                    request_id: 'req-2',
                    task_id: 'task-ops-1',
                    vid: 'demo_vid',
                    stage: 'step-01-06-scoring',
                    kind: 'chat',
                    status: 'running',
                    started_at: '2026-04-05T10:00:04Z',
                    updated_at: '2026-04-05T10:00:05Z',
                    elapsed_sec: 1.2,
                    attempt: 2,
                    model: 'Claude-S-46',
                    endpoint: 'scoring',
                    system_prompt: 'System prompt body',
                    user_prompt: 'User prompt body',
                    response_text: 'Running response body',
                    usage: { prompt_tokens: 123, completion_tokens: 45 },
                    source_type: 'youtube',
                  },
                  {
                    request_id: 'req-1',
                    task_id: 'task-ops-1',
                    vid: 'demo_vid',
                    stage: 'step-01-05-diagnosis',
                    kind: 'chat',
                    status: 'completed',
                    started_at: '2026-04-05T10:00:00Z',
                    updated_at: '2026-04-05T10:00:03Z',
                    finished_at: '2026-04-05T10:00:03Z',
                    elapsed_sec: 3.0,
                    attempt: 1,
                    model: 'Claude-S-46',
                    endpoint: 'diagnosis',
                    system_prompt: 'Earlier system prompt',
                    user_prompt: 'Earlier user prompt',
                    response_text: 'Earlier response body',
                    source_type: 'youtube',
                  },
                ],
              };
              const logsPayload = {
                task_id: 'task-ops-1',
                logs: ['[10:00:04] scoring started', '[10:00:05] scoring still running'],
                truncated: false,
              };
              const bulkPayload = {
                ok: true,
                created: 1,
                skipped: 0,
                total: 1,
                tasks: [
                  ...taskList,
                  {
                    task_id: 'task-ops-2',
                    vid: 'txt_case_1',
                    type: 'text',
                    title: '新增文本任务',
                    status: 'queued',
                    progress: 0,
                    stage: 'queued',
                    error: '',
                    line: '由 /ops 批量重跑创建，等待进入队列',
                    last_line: '由 /ops 批量重跑创建，等待进入队列',
                    can_retry_pipeline: false,
                    can_retry_sync: false,
                    source_type: 'paste',
                    created_at: '2026-04-05T10:01:00Z',
                    updated_at: '2026-04-05T10:01:00Z',
                    request_summary: { total: 0, running: 0, completed: 0, failed: 0 },
                    last_request_at: '',
                    has_request_details: false,
                  },
                ],
              };
              const retryPayload = {
                ok: true,
                task: {
                  ...taskList[0],
                  status: 'queued',
                  progress: 0,
                  stage: 'queued',
                  line: '已重新排队',
                  last_line: '已重新排队',
                  updated_at: '2026-04-05T10:00:10Z',
                },
              };

              localStorage.setItem('audit_api_token_v1', 'demo-token');
              const originalFetch = window.fetch.bind(window);
              window.fetch = async (input, init = {}) => {
                const url = typeof input === 'string' ? input : input.url;
                if (url.includes('/api/tasks?')) {
                  return new Response(JSON.stringify({ tasks: taskList }), {
                    status: 200,
                    headers: { 'Content-Type': 'application/json' },
                  });
                }
                if (url.includes('/api/tasks/task-ops-1/requests')) {
                  return new Response(JSON.stringify(requestPayload), {
                    status: 200,
                    headers: { 'Content-Type': 'application/json' },
                  });
                }
                if (url.includes('/api/tasks/task-ops-1/logs')) {
                  return new Response(JSON.stringify(logsPayload), {
                    status: 200,
                    headers: { 'Content-Type': 'application/json' },
                  });
                }
                if (url.includes('/api/tasks/bulk-rerun-current-list')) {
                  return new Response(JSON.stringify(bulkPayload), {
                    status: 200,
                    headers: { 'Content-Type': 'application/json' },
                  });
                }
                if (url.includes('/api/tasks/task-ops-1/retry-pipeline')) {
                  return new Response(JSON.stringify(retryPayload), {
                    status: 200,
                    headers: { 'Content-Type': 'application/json' },
                  });
                }
                return originalFetch(input, init);
              };

              class FakeEventSource {
                static CONNECTING = 0;
                static OPEN = 1;
                static CLOSED = 2;
                constructor(url) {
                  this.url = url;
                  this.readyState = FakeEventSource.CONNECTING;
                  this.onopen = null;
                  this.onmessage = null;
                  this.onerror = null;
                  setTimeout(() => {
                    this.readyState = FakeEventSource.OPEN;
                    if (this.onopen) this.onopen(new Event('open'));
                    if (this.onmessage) {
                      this.onmessage(new MessageEvent('message', {
                        data: JSON.stringify({ type: 'snapshot', tasks: taskList, ts: Date.now() }),
                      }));
                    }
                  }, 30);
                }
                close() {
                  this.readyState = FakeEventSource.CLOSED;
                }
                addEventListener() {}
                removeEventListener() {}
              }
              window.EventSource = FakeEventSource;
            })();
            """
        )

        page.goto(f"{base_url}/ops")
        page.wait_for_load_state("domcontentloaded")

        expect(page.get_by_text("后台任务运行监控")).to_be_visible(timeout=10000)
        expect(page.get_by_role("heading", name="演示任务")).to_be_visible(timeout=10000)
        expect(page.locator("body")).to_contain_text("System prompt body")
        expect(page.locator("body")).to_contain_text("User prompt body")
        expect(page.locator("body")).to_contain_text("Running response body")
        expect(page.locator("body")).to_contain_text("scoring started")

        page.get_by_role("button", name="批量重跑当前列表").click()
        expect(page.locator("body")).to_contain_text("批量重跑已经提交：新建 1 个，跳过 0 个，总计 1 个。")
        expect(page.get_by_text("新增文本任务")).to_be_visible(timeout=10000)

        page.get_by_role("button", name="重跑完整管线").click()
        expect(page.locator("body")).to_contain_text("已触发完整管线重跑，左侧状态会跟着刷新。")

        browser.close()


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__]))
