#!/usr/bin/env python3
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
CALIBRATION_PATH = BASE_DIR / 'audit-web' / 'reports' / 'heatmap-calibration.json'

SUGGESTIONS = {
    'none': '这类视频当前命中已经稳定，可优先当正例样本继续扩充 few-shot。',
    'no_predictions': '先检查报告是否真的写出了重播热点；若没有，优先修报告完整性或 prompt 输出约束。',
    'late_segment_bias': '提示词里要更明确强调“后段结局/兑现/终局反转”也是高概率重播区，不要只盯前半段。',
    'narrative_vs_replay': '继续强化“故事重要 ≠ 观众回看”，降低对铺垫型、结构型节点的亮点判断权重。',
    'ending_miss': '在 prompt 中强化“结尾答案揭晓/最终翻盘/最后一击”优先级，避免漏掉终局高峰。',
    'mixed': '说明失败原因混合，建议结合具体 miss 片段逐条回看，再决定是否补充新 few-shot。',
}


def load_data() -> list[dict]:
    if not CALIBRATION_PATH.exists():
        return []
    try:
        data = json.loads(CALIBRATION_PATH.read_text(encoding='utf-8'))
    except (json.JSONDecodeError, OSError):
        return []
    return data if isinstance(data, list) else []


def main() -> None:
    rows = load_data()
    if not rows:
        print('❌ 未找到可分析的校准数据')
        return

    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        if not isinstance(row, dict):
            continue
        mode = str(row.get('failure_mode') or 'unknown')
        grouped[mode].append(row)

    total = sum(len(items) for items in grouped.values())
    print(f'📊 校准失败模式分析：{total} 个视频\n')

    for mode, items in sorted(grouped.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        ratio = len(items) / total if total else 0
        print(f'## {mode}')
        print(f'- 数量: {len(items)}')
        print(f'- 占比: {ratio:.0%}')
        print(f'- 建议: {SUGGESTIONS.get(mode, "暂无建议")}')
        top_examples = sorted(items, key=lambda x: float(x.get('f1') or 0))[:3]
        if top_examples:
            print('- 示例视频:')
            for item in top_examples:
                print(
                    f"  - {item.get('vid', '')} | F1={float(item.get('f1') or 0):.3f} | {str(item.get('title') or '')[:60]}"
                )
        print()


if __name__ == '__main__':
    main()
