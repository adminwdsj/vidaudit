#!/usr/bin/env python3
"""SkillForge Web 服务器。

主界面是聊天对话，报告是独立页面。
启动: python3 server.py
访问: http://localhost:5000
"""
from __future__ import annotations

import json
import os
import queue
import sys
import threading
import time
import uuid
from datetime import datetime
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))

from engine.analyzer import analyze, REPORTS_DIR
from engine.skill_loader import list_skills

PORT = int(os.environ.get("FORGE_PORT", 5050))
WEB_DIR = Path(__file__).resolve().parent / "web"

# 任务队列
_jobs: dict[str, dict] = {}
_job_events: dict[str, list] = {}
_job_lock = threading.Lock()


class ForgeHandler(SimpleHTTPRequestHandler):
    """处理所有 HTTP 请求。"""

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path

        # 首页
        if path == "/" or path == "/index.html":
            self._serve_file(WEB_DIR / "index.html", "text/html")
            return

        # 报告列表页
        if path == "/reports" or path == "/reports.html":
            self._serve_file(WEB_DIR / "reports.html", "text/html")
            return

        # 报告页
        if path.startswith("/report/"):
            self._serve_file(WEB_DIR / "report.html", "text/html")
            return

        # API: 获取报告数据
        if path.startswith("/api/report/"):
            report_id = path.split("/api/report/")[-1]
            self._serve_report_json(report_id)
            return

        # API: 获取所有报告列表
        if path == "/api/reports":
            self._serve_reports_list()
            return

        # API: 知识包列表
        if path == "/api/skills":
            self._json_response(list_skills())
            return

        # API: 任务状态
        if path.startswith("/api/job/"):
            job_id = path.split("/api/job/")[-1]
            if "/events" in job_id:
                job_id = job_id.replace("/events", "")
                self._serve_sse(job_id)
            else:
                self._serve_job_status(job_id)
            return

        # 静态文件
        file_path = WEB_DIR / path.lstrip("/")
        if file_path.exists() and file_path.is_file():
            content_type = self._guess_type(file_path)
            self._serve_file(file_path, content_type)
            return

        self.send_error(404)

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/analyze":
            self._handle_analyze()
            return

        if path == "/api/upload":
            self._handle_upload()
            return

        self.send_error(404)

    def _handle_analyze(self):
        """接受分析请求，异步执行。"""
        body = self._read_body()
        try:
            data = json.loads(body)
        except json.JSONDecodeError:
            self._json_response({"error": "无效的 JSON"}, status=400)
            return

        user_input = data.get("input", "").strip()
        force_skill = data.get("skill", "")

        if not user_input:
            self._json_response({"error": "请输入内容"}, status=400)
            return

        job_id = str(uuid.uuid4())[:8]
        with _job_lock:
            _jobs[job_id] = {
                "id": job_id,
                "status": "running",
                "input": user_input,
                "created_at": datetime.now().isoformat(),
                "result": None,
            }
            _job_events[job_id] = []

        def run_job():
            def on_progress(step, msg):
                with _job_lock:
                    _job_events.setdefault(job_id, []).append({
                        "step": step, "message": msg,
                        "time": datetime.now().isoformat(),
                    })

            result = analyze(user_input, force_skill=force_skill, callback=on_progress)

            with _job_lock:
                _jobs[job_id]["status"] = "failed" if result.get("error") else "completed"
                _jobs[job_id]["result"] = result
                _job_events.setdefault(job_id, []).append({
                    "step": "done", "message": "完成",
                    "time": datetime.now().isoformat(),
                })

        threading.Thread(target=run_job, daemon=True).start()
        self._json_response({"job_id": job_id, "status": "running"})

    def _handle_upload(self):
        """处理文件上传。"""
        content_type = self.headers.get("Content-Type", "")
        content_length = int(self.headers.get("Content-Length", 0))

        if "multipart/form-data" not in content_type:
            self._json_response({"error": "需要 multipart/form-data"}, status=400)
            return

        # 简化版文件上传处理
        boundary = content_type.split("boundary=")[-1].strip()
        body = self.rfile.read(content_length)

        # 找到文件内容
        parts = body.split(f"--{boundary}".encode())
        for part in parts:
            if b"filename=" in part:
                # 提取文件名
                header_end = part.find(b"\r\n\r\n")
                if header_end < 0:
                    continue
                header = part[:header_end].decode("utf-8", errors="replace")
                file_data = part[header_end + 4:]
                if file_data.endswith(b"\r\n"):
                    file_data = file_data[:-2]

                import re
                fn_match = re.search(r'filename="([^"]+)"', header)
                filename = fn_match.group(1) if fn_match else "upload.txt"

                upload_dir = Path(__file__).resolve().parent / "cache" / "uploads"
                upload_dir.mkdir(parents=True, exist_ok=True)
                save_path = upload_dir / filename
                save_path.write_bytes(file_data)

                self._json_response({"path": str(save_path), "filename": filename})
                return

        self._json_response({"error": "未找到文件"}, status=400)

    def _serve_job_status(self, job_id: str):
        with _job_lock:
            job = _jobs.get(job_id)
        if not job:
            self._json_response({"error": "任务不存在"}, status=404)
            return
        self._json_response(job)

    def _serve_sse(self, job_id: str):
        """SSE 实时进度推送。"""
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()

        sent = 0
        timeout = 120
        start = time.time()

        while time.time() - start < timeout:
            with _job_lock:
                events = _job_events.get(job_id, [])
                new_events = events[sent:]
                job = _jobs.get(job_id)

            for evt in new_events:
                data = json.dumps(evt, ensure_ascii=False)
                try:
                    self.wfile.write(f"data: {data}\n\n".encode())
                    self.wfile.flush()
                except BrokenPipeError:
                    return
                sent += 1

            if job and job.get("status") in ("completed", "failed"):
                # 发送最终结果
                final = json.dumps({"step": "result", "data": job.get("result")}, ensure_ascii=False)
                try:
                    self.wfile.write(f"data: {final}\n\n".encode())
                    self.wfile.flush()
                except BrokenPipeError:
                    pass
                return

            time.sleep(0.5)

    def _serve_report_json(self, report_id: str):
        report_path = REPORTS_DIR / f"{report_id}.report.json"
        if not report_path.exists():
            self._json_response({"error": "报告不存在"}, status=404)
            return
        data = json.loads(report_path.read_text("utf-8"))
        self._json_response(data)

    def _serve_reports_list(self):
        reports = []
        for f in sorted(REPORTS_DIR.glob("*.report.json"), reverse=True):
            try:
                data = json.loads(f.read_text("utf-8"))
                reports.append({
                    "vid": data.get("vid", f.stem),
                    "title": data.get("title", ""),
                    "channel": data.get("channel", ""),
                    "created_at": data.get("created_at", ""),
                    "grade": (data.get("scores") or {}).get("grade", ""),
                    "total_score": (data.get("scores") or {}).get("total_score", ""),
                    "input_type": data.get("input_type", ""),
                    "skill_id": (data.get("skill_used") or {}).get("skill_id", ""),
                    "one_liner": (data.get("summary") or {}).get("one_liner", ""),
                })
            except (json.JSONDecodeError, OSError):
                continue
        self._json_response(reports)

    def _json_response(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _serve_file(self, path: Path, content_type: str):
        if not path.exists():
            self.send_error(404)
            return
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _read_body(self) -> bytes:
        length = int(self.headers.get("Content-Length", 0))
        return self.rfile.read(length)

    def _guess_type(self, path: Path) -> str:
        ext = path.suffix.lower()
        return {
            ".html": "text/html",
            ".css": "text/css",
            ".js": "application/javascript",
            ".json": "application/json",
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".svg": "image/svg+xml",
        }.get(ext, "application/octet-stream")

    def log_message(self, format, *args):
        # 简化日志
        pass


def main():
    print(f"\n{'='*50}")
    print(f"  SkillForge 服务已启动")
    print(f"  访问: http://localhost:{PORT}")
    print(f"{'='*50}\n")

    server = ThreadingHTTPServer(("", PORT), ForgeHandler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n服务已停止")
        server.server_close()


if __name__ == "__main__":
    main()
