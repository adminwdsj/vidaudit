from __future__ import annotations

import os
import subprocess
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent
DEPLOY_SCRIPT = BASE_DIR / "deploy" / "deploy.sh"


def _write_exec(path: Path, contents: str) -> None:
    path.write_text(contents, encoding="utf-8")
    path.chmod(0o755)


def _prepare_deploy_home(tmp_path: Path) -> Path:
    home_dir = tmp_path / "home"
    repo_dir = home_dir / "srv" / "vidaudit" / "code" / "VidAudit"

    (home_dir / "srv" / "vidaudit" / "etc").mkdir(parents=True)
    (home_dir / "srv" / "vidaudit" / "data" / "logs").mkdir(parents=True)
    (repo_dir / ".venv" / "bin").mkdir(parents=True)
    (repo_dir / "scripts").mkdir(parents=True)
    (repo_dir / "audit-web-astro").mkdir(parents=True)

    (repo_dir / "requirements.txt").write_text("pytest\n", encoding="utf-8")
    (repo_dir / ".venv" / "bin" / "activate").write_text(":\n", encoding="utf-8")
    (repo_dir / "scripts" / "build_frontend_assets.py").write_text("print('build ok')\n", encoding="utf-8")
    (repo_dir / "scripts" / "regression_check.py").write_text("print('regression ok')\n", encoding="utf-8")

    return home_dir


def _install_stub_commands(tmp_path: Path, *, with_uv: bool) -> Path:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()

    def add_stub(name: str, body: str) -> None:
        _write_exec(bin_dir / name, f"#!/bin/sh\nset -eu\n{body}\n")

    add_stub("git", 'printf "git %s\\n" "$*" >> "$COMMAND_LOG"')
    add_stub(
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
    add_stub("npm", 'printf "npm %s\\n" "$*" >> "$COMMAND_LOG"')
    add_stub("launchctl", 'printf "launchctl %s\\n" "$*" >> "$COMMAND_LOG"')
    add_stub("sleep", 'printf "sleep %s\\n" "$*" >> "$COMMAND_LOG"')
    add_stub("tail", 'printf "tail %s\\n" "$*" >> "$COMMAND_LOG"')
    add_stub("curl", 'printf "curl %s\\n" "$*" >> "$COMMAND_LOG"\nprintf "200"')

    if with_uv:
        add_stub("uv", 'printf "uv %s\\n" "$*" >> "$COMMAND_LOG"')

    return bin_dir


def _run_deploy_script(
    tmp_path: Path,
    *,
    with_uv: bool,
    pip_ready: bool,
) -> tuple[subprocess.CompletedProcess[str], str]:
    home_dir = _prepare_deploy_home(tmp_path)
    command_log = tmp_path / "command.log"
    pip_ready_file = tmp_path / "pip-ready"
    if pip_ready:
        pip_ready_file.write_text("ready\n", encoding="utf-8")
    bin_dir = _install_stub_commands(tmp_path, with_uv=with_uv)

    env = os.environ.copy()
    env["HOME"] = str(home_dir)
    env["PATH"] = f"{bin_dir}:/usr/bin:/bin"
    env["COMMAND_LOG"] = str(command_log)
    env["PIP_READY_FILE"] = str(pip_ready_file)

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
    result, log_text = _run_deploy_script(tmp_path, with_uv=False, pip_ready=True)

    assert result.returncode == 0, result.stderr or result.stdout
    assert "python3 -m pip install -r requirements.txt --quiet" in log_text
    assert "python3 -m ensurepip --upgrade" not in log_text
    assert "uv pip install -r requirements.txt --quiet" not in log_text


def test_deploy_script_bootstraps_pip_when_uv_and_pip_missing(tmp_path):
    result, log_text = _run_deploy_script(tmp_path, with_uv=False, pip_ready=False)

    assert result.returncode == 0, result.stderr or result.stdout
    assert "python3 -m ensurepip --upgrade" in log_text
    assert "python3 -m pip install -r requirements.txt --quiet" in log_text


def test_deploy_script_prefers_uv_when_available(tmp_path):
    result, log_text = _run_deploy_script(tmp_path, with_uv=True, pip_ready=False)

    assert result.returncode == 0, result.stderr or result.stdout
    assert "uv pip install -r requirements.txt --quiet" in log_text
    assert "python3 -m ensurepip --upgrade" not in log_text
    assert "python3 -m pip install -r requirements.txt --quiet" not in log_text
