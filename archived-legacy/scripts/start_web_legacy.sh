#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

PORT="${PORT:-4100}"
REPORTS_DIR="${REPORTS_DIR:-$PWD/audit-web/reports}"
MODEL_SETTINGS_FILE="${MODEL_SETTINGS_FILE:-$PWD/audit-web/model-settings.json}"

export PORT
export REPORTS_DIR
export MODEL_SETTINGS_FILE
export AUDIT_BEARER_TOKEN="${AUDIT_BEARER_TOKEN:-}"
export FRONTEND_TARGET="legacy"

python3 serve_settings.py
