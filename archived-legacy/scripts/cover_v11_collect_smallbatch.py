#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import random
import re
import time
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from lib.cover_analysis import _format_structural_metrics_for_cover
from lib.llm_client import (
    get_stage_candidates,
    llm_chat_vision,
    load_title,
    resolve_cover_prompt_for_video,
)

CALIB = ROOT / 'docs' / '.cover_training' / 'calibration'
OUT_DIR = CALIB / 'v11_collect'
OUT_DIR.mkdir(parents=True, exist_ok=True)

SYSTEM_V11 = '''你是少儿视频封面评审专家。目标受众6-12岁。
请基于封面图+标题+（如有）开头字幕，按“6维评分”输出。

必须输出以下两段：

1) 一个JSON块（必须可被json.loads解析）
用下面结构，字段名必须一致：
{
  "scores": {
    "visual_hook": 0-2,
    "curiosity": 0-2,
    "emotion": 0-2,
    "conflict": 0-2,
    "mobile_clarity": 0-1,
    "click_contract": 0-1
  },
  "notes": {
    "visual_hook": "一句话",
    "curiosity": "一句话",
    "emotion": "一句话",
    "conflict": "一句话",
    "mobile_clarity": "一句话",
    "click_contract": "一句话"
  }
}

2) 一个markdown评分表（方便人工读）

规则：
- 分数只能用 0,0.5,1,1.5,2（2分维）和 0,0.5,1（1分维）
- 不要输出与任务无关内容
- 不要输出emoji
'''

JSON_BLOCK_RE = re.compile(r'\{\s*"scores"\s*:\s*\{.*?\}\s*,\s*"notes"\s*:\s*\{.*?\}\s*\}', re.S)


def _load_samples() -> list[dict]:
    data = json.loads((CALIB / 'annotation_samples.json').read_text('utf-8'))
    valid = [d for d in data if d.get('vid') and d.get('_truth_group') in {'top', 'bottom'}]
    return valid


def _sample_balanced(samples: list[dict], n: int, seed: int) -> list[dict]:
    rng = random.Random(seed)
    top = [s for s in samples if s.get('_truth_group') == 'top']
    bottom = [s for s in samples if s.get('_truth_group') == 'bottom']
    half = n // 2
    out = []
    out.extend(rng.sample(top, min(half, len(top))))
    out.extend(rng.sample(bottom, min(n - len(out), len(bottom))))
    rng.shuffle(out)
    return out


def _extract_json(text: str) -> dict | None:
    if not text:
        return None
    m = JSON_BLOCK_RE.search(text)
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
    except Exception:
        return None
    s = obj.get('scores', {})
    needed = ['visual_hook', 'curiosity', 'emotion', 'conflict', 'mobile_clarity', 'click_contract']
    if not all(k in s for k in needed):
        return None
    return obj


def run_one(sample: dict, cover_candidates: list[dict]) -> dict:
    vid = sample['vid']
    title = load_title(vid) or sample.get('title', '')
    meta = {
        'title': title,
        'channel': sample.get('channel', ''),
        'view_count': sample.get('_daily_views', 0),
        'duration': 0,
    }
    prompt_text, profile, prompt_name = resolve_cover_prompt_for_video(title, meta)
    _ = prompt_text
    struct_info = _format_structural_metrics_for_cover(vid, profile)

    user_msg = (
        f"## 视频信息\n"
        f"- 标题: {title}\n"
        f"- 频道: {meta.get('channel','')}\n"
        f"- 封面路由: {profile}\n"
        f"- 参考提示词: {prompt_name}\n\n"
    )
    if struct_info:
        user_msg += struct_info + "\n\n"
    user_msg += "请按6维评分输出JSON+表格。"

    thumb_url = f"https://i.ytimg.com/vi/{vid}/sddefault.jpg"
    primary = cover_candidates[0]
    out, elapsed, usage = llm_chat_vision(
        str(primary.get('model') or ''),
        SYSTEM_V11,
        user_msg,
        thumb_url,
        max_tokens=8000,
        temperature=0.2,
        timeout=300,
        base_url=primary.get('base_url'),
        api_key=primary.get('api_key'),
        candidates=cover_candidates,
    )
    parsed = _extract_json(out)
    return {
        'vid': vid,
        'title': title,
        'truth_group': sample.get('_truth_group'),
        'daily_views': sample.get('_daily_views'),
        'elapsed_sec': round(elapsed, 1),
        'tokens': usage.get('total_tokens', 0),
        'used_model': usage.get('_used_model') or primary.get('model'),
        'raw_text': out,
        'parsed': parsed,
        'ok': parsed is not None,
        'collected_at': time.strftime('%Y-%m-%d %H:%M:%S'),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--n', type=int, default=20)
    ap.add_argument('--seed', type=int, default=42)
    ap.add_argument('--sleep', type=float, default=1.0)
    args = ap.parse_args()

    samples = _load_samples()
    picked = _sample_balanced(samples, args.n, args.seed)
    cover_candidates = get_stage_candidates('cover')

    ts = time.strftime('%Y%m%d_%H%M%S')
    out_json = OUT_DIR / f'collect_{ts}.json'

    rows = []
    for i, s in enumerate(picked, 1):
        print(f"[{i}/{len(picked)}] {s['vid']} ({s.get('_truth_group')})")
        try:
            row = run_one(s, cover_candidates)
            rows.append(row)
            print(f"  -> ok={row['ok']} model={row['used_model']} elapsed={row['elapsed_sec']}s")
        except Exception as e:
            rows.append({
                'vid': s.get('vid'),
                'truth_group': s.get('_truth_group'),
                'ok': False,
                'error': str(e),
            })
            print(f"  -> error: {e}")
        time.sleep(args.sleep)

    summary = {
        'total': len(rows),
        'ok': sum(1 for r in rows if r.get('ok')),
        'failed': sum(1 for r in rows if not r.get('ok')),
        'rows': rows,
    }
    out_json.write_text(json.dumps(summary, ensure_ascii=False, indent=2), 'utf-8')
    print(f"saved: {out_json}")


if __name__ == '__main__':
    main()
