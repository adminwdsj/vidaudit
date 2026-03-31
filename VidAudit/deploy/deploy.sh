#!/bin/bash
# VidAudit 一键更新脚本 — macminim4 生产环境
# 位置：~/srv/vidaudit/bin/deploy.sh
set -euo pipefail

SRV="$HOME/srv/vidaudit"
CODE="$SRV/code"
VENV="$CODE/VidAudit/.venv"
ENV_FILE="$SRV/etc/.env"

ts() { date +"%H:%M:%S"; }

REGRESSION_FIXTURE_VIDS=(
    "-7AhPzV6yi8"
    "Dh5VQs0G37o"
    "as_aJ40JyWQ"
    "txt_790cb1269b38_194422"
)

sync_regression_fixtures() {
    local fixture_src="$CODE/VidAudit/audit-web-astro/public/reports"
    local fixture_dst="${VIDAUDIT_CACHE_DIR:-$CODE/VidAudit/docs/.sub_cache}"
    mkdir -p "$fixture_dst"

    local copied=0
    for vid in "${REGRESSION_FIXTURE_VIDS[@]}"; do
        for src in "$fixture_src/$vid".*; do
            [ -e "$src" ] || continue
            cp "$src" "$fixture_dst/"
            copied=$((copied + 1))
        done
    done
    echo "--- [$(ts)] 固定回归样本同步：$copied 个文件 ---"
}

echo "=== [$(ts)] VidAudit 更新开始 ==="

# 1. 加载环境变量
if [ -f "$ENV_FILE" ]; then
    set -a; source "$ENV_FILE"; set +a
else
    echo "WARN: $ENV_FILE 不存在，使用系统环境变量"
fi

# 2. 拉取最新代码
echo "--- [$(ts)] git pull ---"
cd "$CODE"
git pull github main --ff-only

# 3. 更新 Python 依赖
echo "--- [$(ts)] Python 依赖 ---"
cd "$CODE/VidAudit"
source "$VENV/bin/activate"
if command -v uv >/dev/null 2>&1; then
    uv pip install -r requirements.txt --quiet
else
    echo "WARN: uv 未安装，回退到 python3 -m pip"
    if ! python3 -m pip install -r requirements.txt --quiet; then
        echo "WARN: 当前虚拟环境缺少 pip，先执行 ensurepip"
        python3 -m ensurepip --upgrade
        python3 -m pip install -r requirements.txt --quiet
    fi
fi

# 4. 同步固定回归样本、前端资源并构建
echo "--- [$(ts)] 前端构建 ---"
sync_regression_fixtures
python3 scripts/build_frontend_assets.py
FRONTEND_PATH_SUFFIX="/opt/homebrew/bin:/usr/local/bin"
FRONTEND_PATH="$PATH:$FRONTEND_PATH_SUFFIX"
if [ -n "${VIDAUDIT_EXTRA_PATHS:-}" ]; then
    FRONTEND_PATH="${VIDAUDIT_EXTRA_PATHS}:$FRONTEND_PATH"
fi
(
    export PATH="$FRONTEND_PATH"
    cd audit-web-astro
    npm install --silent
    npm run build
)
cd "$CODE/VidAudit"

# 5. 回归检查
echo "--- [$(ts)] 回归检查 ---"
python3 scripts/regression_check.py
REGRESS_EXIT=$?
if [ $REGRESS_EXIT -ne 0 ]; then
    echo "FAIL: 回归检查未通过 (exit=$REGRESS_EXIT)，服务不重启"
    exit 1
fi

# 6. 重启服务
echo "--- [$(ts)] 重启服务 ---"
launchctl kickstart -k "gui/$(id -u)/com.vidaudit.server" 2>/dev/null || true
sleep 3

# 7. 验证
echo "--- [$(ts)] 验证 ---"
PORT="${PORT:-25400}"
HTTP_CODE=$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "http://localhost:$PORT/" || echo "000")
if [ "$HTTP_CODE" = "200" ]; then
    echo "OK: 服务正常 (HTTP $HTTP_CODE)"
else
    echo "WARN: 服务返回 HTTP $HTTP_CODE，检查日志："
    tail -20 "$SRV/data/logs/server.err.log" 2>/dev/null || true
fi

echo "=== [$(ts)] VidAudit 更新完成 ==="
