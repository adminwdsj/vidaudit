#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from ingest import CACHE_DIR, extract_vid, fetch_meta, fetch_heatmap, write_heatmap


def _iter_missing_heatmap_vids() -> list[str]:
    vids: list[str] = []
    for meta_path in sorted(CACHE_DIR.glob('*.meta.json')):
        vid = meta_path.stem.replace('.meta', '')
        if vid.startswith('txt_'):
            continue
        try:
            meta = json.loads(meta_path.read_text(encoding='utf-8'))
        except (json.JSONDecodeError, OSError):
            continue
        heatmap = meta.get('heatmap')
        if isinstance(heatmap, list) and heatmap:
            continue
        vids.append(vid)
    return vids


def refetch_one(vid: str) -> tuple[str, str, int]:
    yt_data = fetch_meta(vid)
    heatmap = fetch_heatmap(vid, yt_data)
    if not heatmap:
        return vid, 'no_heatmap', 0
    write_heatmap(vid, heatmap)
    return vid, 'ok', len(heatmap)


def main() -> None:
    parser = argparse.ArgumentParser(description='补抓 YouTube heatmap 并回写到 .sub_cache/meta.json')
    parser.add_argument('inputs', nargs='*', help='视频 ID 或 URL；为空则自动扫描无 heatmap 的视频')
    args = parser.parse_args()

    raw_inputs = [str(x).strip() for x in args.inputs if str(x).strip()]
    vids = []
    if raw_inputs:
        for item in raw_inputs:
            if item.startswith('txt_'):
                print(f'⏭️ 跳过文本任务：{item}')
                continue
            vids.append(extract_vid(item))
    else:
        vids = _iter_missing_heatmap_vids()

    if not vids:
        print('✅ 没有需要补抓 heatmap 的视频')
        return

    print(f'🔁 准备补抓 heatmap：{len(vids)} 个视频')
    ok = 0
    no_heatmap = 0
    failed = 0
    for vid in vids:
        print(f'\n📺 {vid}')
        try:
            vid, status, points = refetch_one(vid)
            if status == 'ok':
                ok += 1
                print(f'  ✅ 补抓成功：{points} 点')
            else:
                no_heatmap += 1
                print('  ⚠ yt-dlp 返回元数据中仍无 heatmap')
        except Exception as e:
            failed += 1
            print(f'  ❌ 补抓失败：{e}')

    print('\n' + '═' * 50)
    print(f'补抓完成：成功 {ok} / 无 heatmap {no_heatmap} / 失败 {failed} / 总计 {len(vids)}')


if __name__ == '__main__':
    main()
