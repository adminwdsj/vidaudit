from __future__ import annotations

import http.cookiejar
import importlib.util
import json
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path


def _load_module(path: Path, module_name: str):
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载模块: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_serve_settings_reads_reports_dir_from_env_file(monkeypatch, tmp_path):
    base_dir = Path(__file__).resolve().parent.parent
    reports_dir = tmp_path / "reports"
    env_file = tmp_path / ".env"
    reports_dir.mkdir(parents=True)
    env_file.write_text(f"REPORTS_DIR={reports_dir}\n", encoding="utf-8")

    monkeypatch.delenv("REPORTS_DIR", raising=False)
    monkeypatch.setenv("VIDAUDIT_ENV_FILE", str(env_file))

    module = _load_module(base_dir / "serve_settings.py", "serve_settings_test")
    resolved = module._resolve_path_env("REPORTS_DIR", Path("/tmp/default-reports"))

    assert resolved == reports_dir


def test_serve_settings_forces_utf8_charset_for_report_text_assets():
    base_dir = Path(__file__).resolve().parent.parent
    module = _load_module(base_dir / "serve_settings.py", "serve_settings_charset_test")
    handler = module.Handler.__new__(module.Handler)

    assert module.Handler.guess_type(handler, "/tmp/demo.report.md") == "text/markdown; charset=utf-8"
    assert module.Handler.guess_type(handler, "/tmp/demo.zh.txt") == "text/plain; charset=utf-8"
    assert module.Handler.guess_type(handler, "/tmp/demo.report_summary.json") == "application/json; charset=utf-8"



def test_astro_preview_forces_utf8_charset_for_report_text_assets():
    base_dir = Path(__file__).resolve().parent.parent
    package_json = (base_dir / "audit-web-astro" / "package.json").read_text(encoding="utf-8")

    assert '"preview": "PORT=4321 STATIC_WEB_DIR=audit-web-astro/dist python3 ../serve_settings.py"' in package_json


def test_session_helpers_sign_and_expire(monkeypatch):
    base_dir = Path(__file__).resolve().parent.parent
    monkeypatch.setenv("AUDIT_ADMIN_PASSWORD", "demo-pass")
    monkeypatch.setenv("AUDIT_SESSION_SECRET", "demo-secret")
    module = _load_module(base_dir / "serve_settings.py", "serve_settings_session_helper_test")

    now_ts = int(time.time())
    token = module._make_session_token(now_ts=now_ts)
    parsed = module._parse_session_token(token)

    assert parsed is not None
    assert parsed["exp"] == now_ts + module.SESSION_MAX_AGE
    assert module._parse_session_token(f"{token}broken") is None


def test_session_login_and_cookie_auth_flow(monkeypatch):
    base_dir = Path(__file__).resolve().parent.parent
    monkeypatch.setenv("AUDIT_ADMIN_PASSWORD", "demo-pass")
    monkeypatch.setenv("AUDIT_SESSION_SECRET", "demo-secret")
    monkeypatch.setenv("AUDIT_BEARER_TOKEN", "legacy-token")
    monkeypatch.setenv("PORT", "0")
    module = _load_module(base_dir / "serve_settings.py", "serve_settings_session_http_test")

    server = module.ThreadingHTTPServer(("127.0.0.1", 0), module.Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{server.server_address[1]}"

    cookie_jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookie_jar))

    try:
        request = urllib.request.Request(f"{base_url}/api/session/me")
        with opener.open(request, timeout=5) as response:
            payload = json.loads(response.read().decode("utf-8"))
        assert payload["authenticated"] is False
        assert payload["session_enabled"] is True
        assert payload["token_enabled"] is True

        login_request = urllib.request.Request(
            f"{base_url}/api/session/login",
            data=json.dumps({"password": "demo-pass"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with opener.open(login_request, timeout=5) as response:
            payload = json.loads(response.read().decode("utf-8"))
        assert payload["authenticated"] is True
        assert any(cookie.name == module.SESSION_COOKIE_NAME for cookie in cookie_jar)

        protected_request = urllib.request.Request(f"{base_url}/api/tasks?limit=1")
        with opener.open(protected_request, timeout=5) as response:
            payload = json.loads(response.read().decode("utf-8"))
        assert "tasks" in payload

        logout_request = urllib.request.Request(f"{base_url}/api/session/logout", data=b"{}", method="POST")
        with opener.open(logout_request, timeout=5) as response:
            payload = json.loads(response.read().decode("utf-8"))
        assert payload["authenticated"] is False

        try:
            opener.open(urllib.request.Request(f"{base_url}/api/tasks?limit=1"), timeout=5)
        except urllib.error.HTTPError as exc:
            assert exc.code == 401
            error_payload = json.loads(exc.read().decode("utf-8"))
            assert error_payload["login_required"] is True
        else:
            raise AssertionError("登出后访问受保护接口应返回 401")

        token_request = urllib.request.Request(
            f"{base_url}/api/tasks?limit=1",
            headers={"Authorization": "Bearer legacy-token"},
        )
        with urllib.request.urlopen(token_request, timeout=5) as response:
            payload = json.loads(response.read().decode("utf-8"))
        assert "tasks" in payload
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
