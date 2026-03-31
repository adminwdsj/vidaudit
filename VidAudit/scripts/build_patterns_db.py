#!/usr/bin/env python3
"""从 .report.md 提取好桥段，输出 patterns.json 知识库。"""
from __future__ import annotations
import json, os, re, sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

from lib.common_utils import load_env_value
_cache_override = os.environ.get("VIDAUDIT_CACHE_DIR", "").strip() or load_env_value("VIDAUDIT_CACHE_DIR", default="")
_reports_override = (
    os.environ.get("REPORTS_DIR", "").strip()
    or os.environ.get("AUDIT_REPORTS_DIR", "").strip()
    or load_env_value("REPORTS_DIR", default="")
    or load_env_value("AUDIT_REPORTS_DIR", default="")
)
CACHE = Path(_cache_override) if _cache_override else (BASE / "docs" / ".sub_cache")
OUT = (Path(_reports_override) if _reports_override else (BASE / "audit-web-astro" / "public" / "reports")) / "patterns.json"

EMOTION_GROUPS = {
    "紧张": ["紧张", "慌", "压迫", "危机", "恐惧升级", "警觉", "焦虑"],
    "惊吓": ["惊吓", "害怕", "恐怖", "发毛", "惊恐", "尖叫"],
    "爆笑": ["爆笑", "好笑", "大笑", "搞笑", "翻车", "社死"],
    "爽感": ["爽", "解气", "反杀", "胜利", "爆燃", "释放", "翻盘"],
    "反转": ["反转", "震惊", "打脸", "意外", "兑现", "顿悟"],
    "期待": ["期待", "好奇", "参与", "预感", "确认", "命中", "心动"],
    "温情": ["温情", "释然", "安心", "满足", "治愈"],
    "解谜": ["谜", "判断", "答题", "辨别", "揭晓", "线索"],
    "猎奇": ["猎奇", "邪典", "诡异", "离谱", "失控"],
}


def load_meta(vid: str) -> dict:
    p = CACHE / f"{vid}.meta.json"
    if p.exists():
        try:
            return json.loads(p.read_text("utf-8"))
        except (json.JSONDecodeError, OSError):
            return {}
    return {}


def normalize_text(text: str) -> str:
    return re.sub(r"\s+", "", str(text or "").strip())


def normalize_emotion(emotion: str) -> tuple[str, list[str]]:
    raw = str(emotion or "").strip()
    if not raw:
        return "未分类", []

    hits: list[str] = []
    compact = normalize_text(raw)
    for group, keywords in EMOTION_GROUPS.items():
      for keyword in keywords:
        if keyword in compact:
          if group not in hits:
            hits.append(group)
          break

    if not hits:
        return "未分类", []
    return hits[0], hits[:2]


def parse_patterns(vid: str, md: str) -> list[dict]:
    """解析好桥段章节，兼容新版（## 延伸参考 -> ### 好桥段 -> #### 桥段名）与旧版（## 好桥段）。"""
    m = re.search(r'###\s*好桥段[^\n]*\n(.*?)(?=\n###\s|\n##\s|\Z)', md, re.S)
    if m:
        block = m.group(1).strip()
    else:
        m = re.search(r'##\s*好桥段[^\n]*\n(.*?)(?=\n##\s|\Z)', md, re.S)
        if not m:
            return []
        block = m.group(1).strip()

    results = []
    chunks = re.split(r'\n(?=####\s)', block)
    for chunk in chunks:
        chunk = chunk.strip()
        if not chunk:
            continue

        name_m = re.match(r'####\s+(.+)', chunk) or re.match(r'###\s+(.+)', chunk)
        if name_m:
            pattern = name_m.group(1).strip()
            pattern = re.sub(r'（.*?）', '', pattern).strip()
            ts_m = re.search(r'时间[：:]\s*[\[【]?(\d{1,3}:\d{2}(?:\s*[-–/]\s*\d{1,3}:\d{2})?|S\d{2}\s*[-–/]\s*S\d{2})[\]】]?', chunk)
            ts = ts_m.group(1).strip() if ts_m else ''
            emo_m = re.search(r'情绪[：:]\s*(.+?)(?:\n|$)', chunk)
            emotion = emo_m.group(1).strip().rstrip('，,。）)') if emo_m else ''
            scene_m = re.search(r'场景[：:]\s*(.+?)(?=\n- |\Z)', chunk, re.S)
            scene = scene_m.group(1).strip().replace('\n', ' ') if scene_m else ''
            reuse_m = re.search(r'复用法[：:]\s*(.+?)(?=\n####|\n###|\Z)', chunk, re.S)
            reuse = reuse_m.group(1).strip().replace('\n', ' ') if reuse_m else ''
            emotion_group, emotion_tags = normalize_emotion(emotion)
            results.append({
                "vid": vid,
                "timestamp": ts,
                "emotion": emotion,
                "emotion_group": emotion_group,
                "emotion_tags": emotion_tags,
                "pattern": pattern,
                "scene": scene,
                "reuse": reuse,
                "raw": chunk,
            })
            continue

        for line in chunk.split('\n'):
            line = re.sub(r'^(?:\d+\.\s*|-\s*)', '', line.strip())
            if not line:
                continue
            ts_m = re.search(r'[\[【](\d{1,3}:\d{2}(?:\s*[-–/]\s*\d{1,3}:\d{2})?)[\]】]', line)
            ts = ts_m.group(1).strip() if ts_m else ''
            emo_m = re.search(r'情绪[：:]\s*(.+?)(?:\s+模式|\s*$)', line)
            emotion = emo_m.group(1).strip().rstrip('，,。') if emo_m else ''
            pat_m = re.search(r'模式[：:]\s*[「「"""]?([^」」"""\n→]+)[」」"""]?', line)
            pattern = pat_m.group(1).strip().strip('"""「」') if pat_m else ''
            sim_m = re.search(r'同类[：:]\s*(.+)', line)
            similar = sim_m.group(1).strip() if sim_m else ''
            if pattern:
                emotion_group, emotion_tags = normalize_emotion(emotion)
                results.append({
                    "vid": vid,
                    "timestamp": ts,
                    "emotion": emotion,
                    "emotion_group": emotion_group,
                    "emotion_tags": emotion_tags,
                    "pattern": pattern,
                    "scene": "",
                    "reuse": similar,
                    "raw": line,
                })
    return results


def build():
    all_patterns = []
    for f in sorted(CACHE.glob("*.report.md")):
        vid = f.name.replace(".report.md", "")
        try:
            md = f.read_text("utf-8")
        except OSError as e:
            print(f"  ⚠ 读取失败 {f.name}: {e}")
            continue
        meta = load_meta(vid)
        patterns = parse_patterns(vid, md)
        for p in patterns:
            p["title"] = meta.get("title", vid)
            p["title_zh"] = meta.get("title_zh", "")
            p["channel"] = meta.get("channel", "")
        all_patterns.extend(patterns)
        print(f"  {vid}: {len(patterns)} 个桥段")

    seen = set()
    unique = []
    for p in all_patterns:
        key = (p["vid"], p["pattern"])
        if key not in seen:
            seen.add(key)
            unique.append(p)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(unique, ensure_ascii=False, indent=2), "utf-8")
    print(f"\n✅ {OUT}: {len(unique)} 个桥段")
    return unique


if __name__ == "__main__":
    build()
