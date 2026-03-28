from __future__ import annotations

import json
import re
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
CACHE_DIR = BASE_DIR / "docs" / ".sub_cache"

EMO_EXCLAIM = {"啊", "哇", "天哪", "我的天", "不会吧", "完了", "糟了", "惨了", "要命"}
EMO_CONFLICT = {"不行", "不准", "不许", "别", "快跑", "快", "停", "住手", "小心", "救命", "怎么办", "来不及", "死", "杀", "打", "揍", "冲", "逃"}
EMO_LAUGH = {"哈哈", "嘿", "喂", "嘻嘻", "哦", "噗", "笑死", "搞笑", "逗"}
EMO_SURPRISE = {"等等", "什么", "啥", "真的吗", "不是吧", "怎么", "居然", "竟然", "原来"}


def parse_subs(text: str) -> list[tuple[float, str]]:
    lines = []
    for line in str(text or "").split("\n"):
        m = re.match(r"\[(\d+):(\d+)\]\s*(.*)", line.strip())
        if not m:
            continue
        sec = int(m.group(1)) * 60 + int(m.group(2))
        txt = m.group(3).strip()
        if txt:
            lines.append((float(sec), txt))
    return lines


def _window_features(subs: list[tuple[float, str]], win_start: float, win_end: float) -> dict | None:
    window = [(s, t) for s, t in subs if win_start <= s < win_end]
    if len(window) < 2:
        return None

    n = len(window)
    dur = max(win_end - win_start, 1.0)
    lines_per_sec = n / dur
    rapid = sum(1 for i in range(1, n) if window[i][0] - window[i - 1][0] <= 3)
    rapid_ratio = rapid / max(n - 1, 1)
    short_ratio = sum(1 for _, t in window if len(t) <= 6) / n
    punct = sum(t.count("！") + t.count("!") + t.count("？") + t.count("?") for _, t in window)
    punct_density = punct / n

    def _hit(wordset: set[str]) -> float:
        return sum(1 for _, t in window for w in wordset if w in t) / n

    return {
        "lines_per_sec": lines_per_sec,
        "rapid_ratio": rapid_ratio,
        "short_ratio": short_ratio,
        "punct_density": punct_density,
        "exclaim": _hit(EMO_EXCLAIM),
        "conflict": _hit(EMO_CONFLICT),
        "laugh": _hit(EMO_LAUGH),
        "surprise": _hit(EMO_SURPRISE),
        "music_density": sum(1 for _, t in window if "[音乐]" in t or "[music]" in t.lower()) / n,
        "long_pause_ratio": sum(1 for i in range(1, n) if window[i][0] - window[i - 1][0] > 5) / max(n - 1, 1),
    }


def _score_window(feat: dict, position_ratio: float, prev_feat: dict | None) -> float:
    s = 0.0
    s += feat["rapid_ratio"] * 10
    s += min(feat["punct_density"] * 6, 12)
    s += feat["conflict"] * 18
    s += feat["exclaim"] * 8
    s += feat["surprise"] * 10
    s += feat["laugh"] * 6
    s += feat["short_ratio"] * 6
    s += feat["music_density"] * 20
    s += feat["long_pause_ratio"] * 8

    if prev_feat:
        conflict_delta = feat["conflict"] - prev_feat["conflict"]
        if conflict_delta > 0.1:
            s += conflict_delta * 25
        punct_delta = feat["punct_density"] - prev_feat["punct_density"]
        if punct_delta > 0.2:
            s += punct_delta * 10
        if prev_feat["lines_per_sec"] > 0:
            density_ratio = feat["lines_per_sec"] / prev_feat["lines_per_sec"]
            if density_ratio > 1.3:
                s += min((density_ratio - 1.0) * 20, 18)
        rapid_delta = feat["rapid_ratio"] - prev_feat["rapid_ratio"]
        if rapid_delta > 0.15:
            s += rapid_delta * 12
        music_delta = feat["music_density"] - prev_feat["music_density"]
        if music_delta > 0:
            s += music_delta * 15

    if position_ratio <= 0.05:
        s *= 0.5
    elif 0.55 <= position_ratio <= 0.85:
        s *= 1.10
    elif position_ratio >= 0.90:
        s *= 1.08
    return round(s, 2)


def _fmt_ts(sec: float) -> str:
    m, s = divmod(max(int(sec), 0), 60)
    return f"{m:02d}:{s:02d}"


def _load_duration(vid: str, fallback_subs: list[tuple[float, str]]) -> float:
    meta_path = CACHE_DIR / f"{vid}.meta.json"
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            duration = float(meta.get("duration") or 0)
            if duration > 0:
                return duration
        except (json.JSONDecodeError, OSError, ValueError, TypeError):
            pass
    if fallback_subs:
        return float(fallback_subs[-1][0] + 10)
    return 0.0


def predict_replay_probabilities(vid: str, sub_text: str, max_segments: int = 5) -> list[dict]:
    subs = parse_subs(sub_text)
    if not subs:
        return []

    duration = _load_duration(vid, subs)
    if duration <= 0:
        return []

    window_sec = 30.0
    step_sec = 10.0
    windows = []
    prev_feat = None
    t = 0.0
    while t + window_sec <= duration:
        feat = _window_features(subs, t, t + window_sec)
        if feat:
            pos = (t + window_sec / 2) / duration
            prev_feat_for_score = prev_feat if prev_feat is not None else _window_features(subs, max(0, t - window_sec), t)
            score = _score_window(feat, pos, prev_feat_for_score)
            windows.append({
                "start": t,
                "end": t + window_sec,
                "score": score,
                "position": round(pos, 3),
            })
            prev_feat = feat
        t += step_sec

    if not windows:
        return []

    windows.sort(key=lambda w: w["score"], reverse=True)
    selected = []
    for item in windows:
        overlap = False
        for picked in selected:
            center_a = (item["start"] + item["end"]) / 2
            center_b = (picked["start"] + picked["end"]) / 2
            if abs(center_a - center_b) < window_sec:
                overlap = True
                break
        if overlap:
            continue
        selected.append(item)
        if len(selected) >= max_segments:
            break

    selected.sort(key=lambda w: w["start"])
    max_score = max((item["score"] for item in selected), default=1.0) or 1.0
    out = []
    for item in selected:
        prob = max(0.05, min(0.95, item["score"] / max_score))
        out.append({
            "start": item["start"],
            "end": item["end"],
            "probability": round(prob, 2),
            "score": item["score"],
        })
    return out


def format_replay_predictions(items: list[dict]) -> str:
    if not items:
        return ""
    lines = ["## 各段落预测重播概率（规则模型参考）"]
    for item in items:
        prob = float(item.get("probability") or 0)
        if prob >= 0.75:
            hint = "很可能被重播"
        elif prob >= 0.5:
            hint = "可能被重播"
        else:
            hint = "较低"
        lines.append(
            f"- [{_fmt_ts(float(item.get('start') or 0))}-{_fmt_ts(float(item.get('end') or 0))}] p={prob:.2f} ← {hint}"
        )
    return "\n".join(lines)
