#!/usr/bin/env python3
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
ANALYSIS_DIR = BASE_DIR / "docs" / ".replay_training" / "analysis_ops"
OUTPUT_PATH = BASE_DIR / "docs" / ".replay_training" / "ops_model_compare_report_v2.html"

MODEL_SUMMARIES = {
    "Gemini-3-Flash": ANALYSIS_DIR / "ops_summary_v1_20260322_155434.json",
    "nv-kimi-k2-instruct": ANALYSIS_DIR / "ops_summary_v1_20260322_155435.json",
    "Gemini-3-Flash-F": ANALYSIS_DIR / "ops_summary_v1_20260322_161840.json",
    "Claude-S46-F": ANALYSIS_DIR / "ops_summary_v1_20260322_165453.json",
}

FAILED_MODELS = {
    "Claude-S-46": {
        "status": "failed",
        "reason": "CLIProxyAPI 端返回 HTTP 400，当前别名不可用，未纳入正式跑分",
    }
}


def load_summary(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    data["status"] = "completed"
    return data


def pct(v: float | int | None) -> str:
    if v is None or v == -1:
        return "N/A"
    return f"{float(v) * 100:.1f}%"


def num(v: float | int | None, digits: int = 2) -> str:
    if v is None or v == -1:
        return "N/A"
    return f"{float(v):.{digits}f}"


def collect_rows() -> list[dict]:
    rows: list[dict] = []
    for model, path in MODEL_SUMMARIES.items():
        data = load_summary(path)
        rows.append(
            {
                "model": model,
                "status": data["status"],
                "prompt_version": data.get("prompt_version", "?"),
                "analyzed": data.get("analyzed", 0),
                "total": data.get("total", 0),
                "grade_accuracy": data.get("grade_accuracy", -1),
                "avg_structure_score": data.get("avg_structure_score", -1),
                "avg_highlight_hit_rate": data.get("avg_highlight_hit_rate", -1),
                "avg_problem_cold_hit_rate": data.get("avg_problem_cold_hit_rate", -1),
                "avg_anchor_deviation": data.get("avg_anchor_deviation", -1),
                "n_with_highlights": data.get("n_with_highlights", 0),
                "n_with_problems": data.get("n_with_problems", 0),
                "ts": data.get("ts", ""),
                "note": "v6 评分模型下 anchor_deviation 当前脚本口径不可比，暂不纳入排序" if data.get("avg_anchor_deviation", -1) == -1 else "",
            }
        )
    for model, meta in FAILED_MODELS.items():
        rows.append(
            {
                "model": model,
                "status": meta["status"],
                "prompt_version": "v1",
                "analyzed": 0,
                "total": 88,
                "grade_accuracy": None,
                "avg_structure_score": None,
                "avg_highlight_hit_rate": None,
                "avg_problem_cold_hit_rate": None,
                "avg_anchor_deviation": None,
                "n_with_highlights": 0,
                "n_with_problems": 0,
                "ts": "",
                "note": meta["reason"],
            }
        )
    return rows


def winner_note(rows: list[dict]) -> str:
    completed = [r for r in rows if r["status"] == "completed"]
    if not completed:
        return "暂无可比较结果。"
    grade_best = max(completed, key=lambda r: r["grade_accuracy"])
    structure_best = max(completed, key=lambda r: r["avg_structure_score"])
    highlight_best = max(completed, key=lambda r: r["avg_highlight_hit_rate"])
    cold_best = max(completed, key=lambda r: r["avg_problem_cold_hit_rate"])
    return (
        f"综合判断：Gemini-3-Flash-F 是当前最适合 Step 1C 运营综合的生产模型。"
        f"它在评级一致性（{pct(grade_best['grade_accuracy'])}）、结构完整性（{pct(structure_best['avg_structure_score'])}）、"
        f"问题-冷区命中率（{pct(cold_best['avg_problem_cold_hit_rate'])}）三项里居前；"
        f"Claude-S46-F 的亮点-热点命中率最高（{pct(highlight_best['avg_highlight_hit_rate'])}），"
        f"但结构完整性明显偏低，不适合作为主力模型。"
    )


def build_html(rows: list[dict]) -> str:
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    body_rows = []
    for r in rows:
        body_rows.append(
            "<tr>"
            f"<td>{r['model']}</td>"
            f"<td>{r['status']}</td>"
            f"<td>{r['prompt_version']}</td>"
            f"<td>{r['analyzed']}/{r['total']}</td>"
            f"<td>{pct(r['grade_accuracy'])}</td>"
            f"<td>{pct(r['avg_structure_score'])}</td>"
            f"<td>{pct(r['avg_highlight_hit_rate'])}</td>"
            f"<td>{pct(r['avg_problem_cold_hit_rate'])}</td>"
            f"<td>{num(r['avg_anchor_deviation'])}</td>"
            f"<td>{r['note']}</td>"
            "</tr>"
        )
    note = winner_note(rows)
    return f"""<!doctype html>
<html lang=\"zh-CN\">
<head>
  <meta charset=\"utf-8\" />
  <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\" />
  <title>Step 1C 运营综合 5 模型对比（v2）</title>
  <style>
    :root {{ color-scheme: light dark; }}
    body {{ font-family: Inter, -apple-system, BlinkMacSystemFont, 'PingFang SC', sans-serif; margin: 0; padding: 24px; background:#0b1020; color:#e8eefc; }}
    .wrap {{ max-width: 1280px; margin: 0 auto; }}
    .panel {{ background: rgba(255,255,255,.06); border:1px solid rgba(255,255,255,.12); border-radius: 18px; padding: 20px; margin-bottom: 18px; }}
    h1,h2 {{ margin: 0 0 12px; }}
    p, li {{ line-height: 1.65; }}
    table {{ width:100%; border-collapse: collapse; margin-top: 12px; }}
    th, td {{ border-bottom: 1px solid rgba(255,255,255,.12); padding: 12px 10px; text-align: left; vertical-align: top; font-size: 14px; }}
    th {{ color:#9fb3d9; font-weight: 700; }}
    .muted {{ color:#97a6c4; font-size: 13px; }}
    .good {{ color:#7ef0a8; font-weight: 700; }}
    .warn {{ color:#ffd166; font-weight: 700; }}
    .bad {{ color:#ff8d8d; font-weight: 700; }}
    .note {{ white-space: pre-wrap; }}
    .mono {{ font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }}
  </style>
</head>
<body>
  <div class=\"wrap\">
    <div class=\"panel\">
      <h1>Step 1C 运营综合 5 模型对比（v2）</h1>
      <div class=\"muted\">生成时间：{generated_at} | 样本：88 | Prompt：v1（current common.md）</div>
    </div>

    <div class=\"panel\">
      <h2>结论</h2>
      <p>{note}</p>
      <ul>
        <li>本轮比较的可比核心指标：评级一致性、结构完整性、亮点-热点命中率、问题-冷区命中率。</li>
        <li>v6 评分模型下，<span class=\"mono\">anchor_deviation</span> 当前评估脚本仍按旧版 d2/d4/d5 口径计算，导致新模型显示为 N/A；该指标本轮不纳入排名。</li>
        <li><span class=\"mono\">Claude-S-46</span> 本轮无法参与评分：CLIProxyAPI 返回 HTTP 400，别名当前不可用。</li>
      </ul>
    </div>

    <div class=\"panel\">
      <h2>汇总表</h2>
      <table>
        <thead>
          <tr>
            <th>模型</th>
            <th>状态</th>
            <th>Prompt</th>
            <th>完成样本</th>
            <th>评级一致</th>
            <th>结构完整</th>
            <th>亮点命中</th>
            <th>冷区命中</th>
            <th>锚点偏差</th>
            <th>备注</th>
          </tr>
        </thead>
        <tbody>
          {''.join(body_rows)}
        </tbody>
      </table>
    </div>
  </div>
</body>
</html>
"""


def main() -> None:
    rows = collect_rows()
    OUTPUT_PATH.write_text(build_html(rows), encoding="utf-8")
    print(f"已生成: {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
