#!/usr/bin/env bash
# 批量多模型对比：只跑编剧分析（Step 1A）
# 所有模型跑同一个标准测试包，模型间并行
# 用法：bash scripts/batch_model_compare.sh

set -euo pipefail
cd "$(dirname "$0")/.."

BENCH_FILE="docs/.replay_training/bench50_model_compare.json"
WORKERS=6
TIMEOUT=300
MAX_LLM=30

MODELS=(
  "nv-kimi-k2-instruct"
  "gpt-5.1-codex"
  "Claude-H-45"
  "cb-qwen-3"
  "gpt-oss-120b-F"
  "Qwen3-VL-30B"
  "nemotron-3-super"
  "step-3.5-flash"
  "Claude-S-46-F"
  "gemini-3-free"
  "claude-s46-free"
  "nv-qwen-397b"
  "nv-qwen-122b"
  "nv-qwen-32b"
)

echo ""
echo "════════════════════════════════════════════════════════════"
echo "  多模型批量对比（标准测试包）"
echo "  模型数: ${#MODELS[@]}"
echo "  测试包: $BENCH_FILE"
echo "  并发: $WORKERS workers, LLM并发: $MAX_LLM"
echo "  环节: 仅编剧分析"
echo "════════════════════════════════════════════════════════════"
echo ""

# ── 函数：跑一个模型的编剧分析 ──
run_story() {
  local model="$1"
  echo "[Story] 开始: $model"
  python3 scripts/story_train_analyze.py \
    --model "$model" \
    --common-file "common_v2_2.md" \
    --pipeline-mode "single" \
    --prompt-version "v2-peak" \
    --benchmark-file "$BENCH_FILE" \
    --workers "$WORKERS" \
    --timeout "$TIMEOUT" \
    --max-inflight-llm "$MAX_LLM" \
    2>&1 | tail -20
  echo "[Story] 完成: $model"
}

# ── 分批：只跑编剧分析，每批 5 个模型并行 ──
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "  编剧分析（Step 1A）— 5 路并行分批执行"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

batch_size=5
total=${#MODELS[@]}
start=0
batch_no=1

while [ "$start" -lt "$total" ]; do
  echo ""
  echo "  ▶ 第 ${batch_no} 批"
  for model in "${MODELS[@]:start:batch_size}"; do
    run_story "$model" &
  done
  wait
  start=$((start + batch_size))
  batch_no=$((batch_no + 1))
done

echo ""
echo "════════════════════════════════════════════════════════════"
echo "  全部完成"
echo "  编剧结果: docs/.replay_training/analysis_story/"
echo "════════════════════════════════════════════════════════════"
