from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent
DEPLOY_SCRIPT = BASE_DIR / "deploy" / "deploy.sh"
FIXTURE_VID = "-7AhPzV6yi8"


def _write_exec(path: Path, contents: str) -> None:
    path.write_text(contents, encoding="utf-8")
    path.chmod(0o755)


def _prepare_deploy_home(tmp_path: Path) -> Path:
    home_dir = tmp_path / "home"
    repo_dir = home_dir / "srv" / "vidaudit" / "code" / "VidAudit"
    cache_dir = repo_dir / "docs" / ".sub_cache"
    fixture_dir = repo_dir / "audit-web-astro" / "public" / "reports"

    (home_dir / "srv" / "vidaudit" / "etc").mkdir(parents=True)
    (home_dir / "srv" / "vidaudit" / "data" / "logs").mkdir(parents=True)
    (repo_dir / ".venv" / "bin").mkdir(parents=True)
    (repo_dir / "scripts").mkdir(parents=True)
    (repo_dir / "audit-web-astro").mkdir(parents=True)
    cache_dir.mkdir(parents=True)
    fixture_dir.mkdir(parents=True)

    (repo_dir / "requirements.txt").write_text("pytest\n", encoding="utf-8")
    (repo_dir / ".venv" / "bin" / "activate").write_text(":\n", encoding="utf-8")
    (repo_dir / "scripts" / "build_frontend_assets.py").write_text("print('build ok')\n", encoding="utf-8")
    (repo_dir / "scripts" / "regression_check.py").write_text(
        "from __future__ import annotations\n"
        "import json\n"
        "import os\n"
        "from pathlib import Path\n\n"
        "BASE = Path(__file__).resolve().parent.parent\n"
        "cache_dir = Path(os.environ.get('VIDAUDIT_CACHE_DIR') or (BASE / 'docs' / '.sub_cache'))\n"
        "mode = os.environ.get('TEST_REGRESSION_MODE', 'noop')\n"
        "if mode == 'require_l1':\n"
        f"    data = json.loads((cache_dir / '{FIXTURE_VID}.report_summary.json').read_text(encoding='utf-8'))\n"
        "    score = (data.get('scores') or {}).get('L1')\n"
        "    if score in (None, ''):\n"
        "        print('missing L1')\n"
        "        raise SystemExit(1)\n"
        "print('regression ok')\n",
        encoding="utf-8",
    )

    stale_summary = {
        "vid": FIXTURE_VID,
        "generated_at": "2026-03-28T00:00:00",
        "scores": {"G1": 5.5},
    }
    fresh_summary = {
        "vid": FIXTURE_VID,
        "generated_at": "2026-03-31T16:01:18.720462",
        "scores": {"G1": 5.5, "L1": 6.5},
    }
    (cache_dir / f"{FIXTURE_VID}.report_summary.json").write_text(
        json.dumps(stale_summary, ensure_ascii=False),
        encoding="utf-8",
    )
    (fixture_dir / f"{FIXTURE_VID}.report_summary.json").write_text(
        json.dumps(fresh_summary, ensure_ascii=False),
        encoding="utf-8",
    )
    (fixture_dir / f"{FIXTURE_VID}.report.md").write_text("fixture report\n", encoding="utf-8")

    return home_dir


def _install_stub_commands(
    tmp_path: Path,
    *,
    with_uv: bool,
    npm_mode: str,
) -> tuple[Path, Path | None]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    extra_bin_dir: Path | None = None

    def add_stub(dir_path: Path, name: str, body: str) -> None:
        _write_exec(dir_path / name, f"#!/bin/sh\nset -eu\n{body}\n")

    add_stub(bin_dir, "git", 'printf "git %s\\n" "$*" >> "$COMMAND_LOG"')
    add_stub(
        bin_dir,
        "python3",
        'printf "python3 %s\\n" "$*" >> "$COMMAND_LOG"\n'
        'if [ "$1" = "-m" ] && [ "$2" = "ensurepip" ]; then\n'
        '  : > "$PIP_READY_FILE"\n'
        '  exit 0\n'
        'fi\n'
        'if [ "$1" = "-m" ] && [ "$2" = "pip" ]; then\n'
        '  if [ ! -f "$PIP_READY_FILE" ]; then\n'
        '    echo "No module named pip" >&2\n'
        '    exit 1\n'
        '  fi\n'
        '  exit 0\n'
        'fi',
    )
    add_stub(bin_dir, "launchctl", 'printf "launchctl %s\\n" "$*" >> "$COMMAND_LOG"')
    add_stub(bin_dir, "sleep", 'printf "sleep %s\\n" "$*" >> "$COMMAND_LOG"')
    add_stub(bin_dir, "tail", 'printf "tail %s\\n" "$*" >> "$COMMAND_LOG"')
    add_stub(bin_dir, "curl", 'printf "curl %s\\n" "$*" >> "$COMMAND_LOG"\nprintf "200"')

    npm_body_ok = 'printf "npm %s\\n" "$*" >> "$COMMAND_LOG"'
    npm_body_fail = 'printf "npm %s\\n" "$*" >> "$COMMAND_LOG"\nexit 2'
    if npm_mode == "available":
        add_stub(bin_dir, "npm", npm_body_ok)
    elif npm_mode == "extra_path":
        extra_bin_dir = tmp_path / "extra-bin"
        extra_bin_dir.mkdir()
        add_stub(extra_bin_dir, "npm", npm_body_ok)
    elif npm_mode == "failing":
        add_stub(bin_dir, "npm", npm_body_fail)
    elif npm_mode != "missing":
        raise ValueError(f"Unsupported npm_mode: {npm_mode}")

    if with_uv:
        add_stub(bin_dir, "uv", 'printf "uv %s\\n" "$*" >> "$COMMAND_LOG"')

    return bin_dir, extra_bin_dir


def _run_deploy_script(
    tmp_path: Path,
    *,
    with_uv: bool,
    pip_ready: bool,
    npm_mode: str,
    regression_mode: str = "noop",
) -> tuple[subprocess.CompletedProcess[str], str]:
    home_dir = _prepare_deploy_home(tmp_path)
    command_log = tmp_path / "command.log"
    pip_ready_file = tmp_path / "pip-ready"
    if pip_ready:
        pip_ready_file.write_text("ready\n", encoding="utf-8")
    bin_dir, extra_bin_dir = _install_stub_commands(tmp_path, with_uv=with_uv, npm_mode=npm_mode)

    env = os.environ.copy()
    env["HOME"] = str(home_dir)
    env["PATH"] = f"{bin_dir}:/usr/bin:/bin"
    env["COMMAND_LOG"] = str(command_log)
    env["PIP_READY_FILE"] = str(pip_ready_file)
    env["TEST_REGRESSION_MODE"] = regression_mode
    if extra_bin_dir is not None:
        env["VIDAUDIT_EXTRA_PATHS"] = str(extra_bin_dir)

    result = subprocess.run(
        ["bash", str(DEPLOY_SCRIPT)],
        cwd=BASE_DIR,
        env=env,
        capture_output=True,
        text=True,
    )
    log_text = command_log.read_text(encoding="utf-8") if command_log.exists() else ""
    return result, log_text


def test_deploy_script_falls_back_to_python_pip_when_uv_missing(tmp_path):
    result, log_text = _run_deploy_script(
        tmp_path,
        with_uv=False,
        pip_ready=True,
        npm_mode="available",
    )

    assert result.returncode == 0, result.stderr or result.stdout
    assert "python3 -m pip install -r requirements.txt --quiet" in log_text
    assert "python3 -m ensurepip --upgrade" not in log_text
    assert "uv pip install -r requirements.txt --quiet" not in log_text


def test_deploy_script_bootstraps_pip_when_uv_and_pip_missing(tmp_path):
    result, log_text = _run_deploy_script(
        tmp_path,
        with_uv=False,
        pip_ready=False,
        npm_mode="available",
    )

    assert result.returncode == 0, result.stderr or result.stdout
    assert "python3 -m ensurepip --upgrade" in log_text
    assert "python3 -m pip install -r requirements.txt --quiet" in log_text


def test_deploy_script_refreshes_tracked_regression_fixtures_into_cache(tmp_path):
    result, _ = _run_deploy_script(
        tmp_path,
        with_uv=False,
        pip_ready=True,
        npm_mode="available",
        regression_mode="require_l1",
    )

    assert result.returncode == 0, result.stderr or result.stdout
    cache_summary_path = (
        tmp_path
        / "home"
        / "srv"
        / "vidaudit"
        / "code"
        / "VidAudit"
        / "docs"
        / ".sub_cache"
        / f"{FIXTURE_VID}.report_summary.json"
    )
    cache_summary = json.loads(cache_summary_path.read_text(encoding="utf-8"))
    assert cache_summary["scores"]["L1"] == 6.5


def test_deploy_script_uses_extra_paths_for_npm_lookup(tmp_path):
    result, log_text = _run_deploy_script(
        tmp_path,
        with_uv=False,
        pip_ready=True,
        npm_mode="extra_path",
    )

    assert result.returncode == 0, result.stderr or result.stdout
    assert "npm install --silent" in log_text
    assert "npm run build" in log_text


def test_deploy_script_stops_before_regression_when_frontend_build_fails(tmp_path):
    result, log_text = _run_deploy_script(
        tmp_path,
        with_uv=False,
        pip_ready=True,
        npm_mode="failing",
    )

    assert result.returncode != 0
    assert "npm install --silent" in log_text
    assert "python3 scripts/regression_check.py" not in log_text


def test_deploy_script_prefers_uv_when_available(tmp_path):
    result, log_text = _run_deploy_script(
        tmp_path,
        with_uv=True,
        pip_ready=False,
        npm_mode="available",
    )

    assert result.returncode == 0, result.stderr or result.stdout
    assert "uv pip install -r requirements.txt --quiet" in log_text
    assert "python3 -m ensurepip --upgrade" not in log_text
    assert "python3 -m pip install -r requirements.txt --quiet" not in log_text
