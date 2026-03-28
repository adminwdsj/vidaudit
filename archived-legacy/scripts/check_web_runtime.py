#!/usr/bin/env python3
import json
import sys
import urllib.error
import urllib.request

BASE_URL = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:4100"
BASE_URL = BASE_URL.rstrip("/")

CHECKS = [
    ("首页", f"{BASE_URL}/", "text"),
    ("报告详情页", f"{BASE_URL}/r/7ahP8Mt8sFA", "text"),
    ("对比页", f"{BASE_URL}/compare?vids=7ahP8Mt8sFA,2C6omXxIcyE", "text"),
    ("设置页", f"{BASE_URL}/settings", "text"),
    ("报告清单", f"{BASE_URL}/reports/manifest.json", "json"),
    ("模型设置", f"{BASE_URL}/model-settings.json", "json"),
    ("任务列表接口", f"{BASE_URL}/api/tasks?limit=2", "json"),
    ("对比接口", f"{BASE_URL}/api/compare?vids=7ahP8Mt8sFA,2C6omXxIcyE", "json"),
]


def fetch(url: str):
    with urllib.request.urlopen(url, timeout=10) as response:
        return response.status, response.read().decode("utf-8", "ignore")


def main():
    ok = True
    print(f"健康检查目标: {BASE_URL}")
    print()

    for label, url, mode in CHECKS:
        try:
            status, body = fetch(url)
            summary = body[:160].replace("\n", " ")
            if mode == "json":
                json.loads(body)
            print(f"[PASS] {label}: {status} {url}")
            print(f"       {summary}")
        except urllib.error.HTTPError as exc:
            ok = False
            body = exc.read().decode("utf-8", "ignore")[:160].replace("\n", " ")
            print(f"[FAIL] {label}: HTTP {exc.code} {url}")
            print(f"       {body}")
        except Exception as exc:
            ok = False
            print(f"[FAIL] {label}: {url}")
            print(f"       {exc}")
        print()

    sse_req = urllib.request.Request(
        f"{BASE_URL}/api/tasks/events",
        headers={"Accept": "text/event-stream"},
    )
    try:
        with urllib.request.urlopen(sse_req, timeout=10) as response:
            if response.status != 200:
                raise RuntimeError(f"SSE 状态异常: {response.status}")
            chunk = response.readline().decode("utf-8", "ignore")
            if not chunk or ("data:" not in chunk and ": ping" not in chunk):
                raise RuntimeError(f"SSE 首行异常: {chunk!r}")
            print(f"[PASS] 任务 SSE: 200 {BASE_URL}/api/tasks/events")
            print(f"       {chunk[:160].replace(chr(10), ' ')}")
    except Exception as exc:
        ok = False
        print(f"[FAIL] 任务 SSE: {BASE_URL}/api/tasks/events")
        print(f"       {exc}")

    print()
    if ok:
        print("结论：关键页面、静态资源、设置文件、接口与 SSE 均正常。")
        return 0

    print("结论：存在失败项，请先修复再切换。")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
