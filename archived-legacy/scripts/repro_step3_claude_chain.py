#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from lib.anchor_scores import compute_anchor_scores  # noqa: E402
from lib.common_utils import CACHE_DIR  # noqa: E402
from lib.llm_client import load_metadata  # noqa: E402
from pipeline import _resolve_models, step3_distill  # noqa: E402

REQUIRED_STAGE_FILES = [
    'step1_story',
    'step1_data',
    'step1_ops',
    'step1_ops_pre',
    'step1_cover',
]


def read_stage_output(vid: str, stage_key: str) -> str:
    path = CACHE_DIR / f'{vid}.{stage_key}.md'
    if not path.exists():
        raise FileNotFoundError(f'缺少阶段缓存文件: {path}')
    return path.read_text(encoding='utf-8')


def collect_triangle_outputs(vid: str) -> dict[str, str]:
    return {
        'story': read_stage_output(vid, 'step1_story'),
        'data': read_stage_output(vid, 'step1_data'),
        'ops': read_stage_output(vid, 'step1_ops'),
        'ops_pre': read_stage_output(vid, 'step1_ops_pre'),
        'cover': read_stage_output(vid, 'step1_cover'),
    }


def collect_inputs_manifest(vid: str) -> dict:
    files = {
        'meta': str(CACHE_DIR / f'{vid}.meta.json'),
        'title': str(CACHE_DIR / f'{vid}.title'),
        'subs_zh': str(CACHE_DIR / f'{vid}.zh.txt'),
        'story': str(CACHE_DIR / f'{vid}.step1_story.md'),
        'data': str(CACHE_DIR / f'{vid}.step1_data.md'),
        'ops': str(CACHE_DIR / f'{vid}.step1_ops.md'),
        'ops_pre': str(CACHE_DIR / f'{vid}.step1_ops_pre.md'),
        'cover': str(CACHE_DIR / f'{vid}.step1_cover.md'),
    }
    return files


def main() -> None:
    parser = argparse.ArgumentParser(description='复现 Step3 的 Claude-S46-F / Claude-S45-F 候选链问题')
    parser.add_argument('--vid', default='-7AhPzV6yi8', help='要复现的视频 vid，默认 -7AhPzV6yi8')
    parser.add_argument('--print-inputs', action='store_true', help='仅打印复现依赖文件，不实际调用模型')
    parser.add_argument('--dump-output', default='', help='把 Step3 输出写入指定文件')
    args = parser.parse_args()

    vid = str(args.vid).strip()
    if not vid:
        raise SystemExit('vid 不能为空')

    input_files = collect_inputs_manifest(vid)
    missing = [p for p in input_files.values() if not Path(p).exists()]
    if missing:
        print('缺少以下复现输入文件：', file=sys.stderr)
        for item in missing:
            print(f'  - {item}', file=sys.stderr)
        raise SystemExit(1)

    stages = _resolve_models()
    step3_candidates = stages.get('step3') or []
    meta = load_metadata(vid)
    if not meta:
        raise SystemExit(f'无法读取 meta: {CACHE_DIR / f"{vid}.meta.json"}')

    triangle_outputs = collect_triangle_outputs(vid)
    anchors = compute_anchor_scores(vid, meta)

    print('=== Step3 Claude 候选链复现 ===')
    print(f'vid: {vid}')
    print('step3 candidates:')
    for idx, cand in enumerate(step3_candidates):
        print(f'  [{idx}] model={cand.get("model")} endpoint={cand.get("endpoint")} base_url={cand.get("base_url")}')
    print('复现输入文件:')
    print(json.dumps(input_files, ensure_ascii=False, indent=2))
    print('anchors:')
    print(json.dumps(anchors, ensure_ascii=False, indent=2))

    if args.print_inputs:
        return

    started = time.time()
    try:
        report = step3_distill(
            vid=vid,
            triangle_outputs=triangle_outputs,
            anchors=anchors,
            meta=meta,
            include_ops=True,
        )
        elapsed = time.time() - started
        print(f'\n=== Step3 调用成功 | {elapsed:.1f}s | 输出 {len(report)} 字 ===')
        preview = report[:2000]
        print(preview)
        if len(report) > len(preview):
            print('\n...[截断，完整输出可用 --dump-output 保存]')
        if args.dump_output:
            out_path = Path(args.dump_output)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(report, encoding='utf-8')
            print(f'\n完整输出已写入: {out_path}')
    except Exception as exc:
        elapsed = time.time() - started
        print(f'\n=== Step3 调用失败 | {elapsed:.1f}s ===', file=sys.stderr)
        print(repr(exc), file=sys.stderr)
        raise


if __name__ == '__main__':
    main()
