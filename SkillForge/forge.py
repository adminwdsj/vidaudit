#!/usr/bin/env python3
"""SkillForge 命令行入口。

用法:
  python3 forge.py analyze <视频链接/文件路径/文字>
  python3 forge.py analyze <输入> --skill maizen
  python3 forge.py skills
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from engine.analyzer import analyze
from engine.skill_loader import list_skills, load_skill


def cmd_analyze(args):
    user_input = " ".join(args.input)
    force_skill = args.skill or ""
    print(f"\n{'='*50}")
    print(f"  SkillForge 分析")
    print(f"{'='*50}")

    result = analyze(user_input, force_skill=force_skill)

    if result.get("error"):
        print(f"\n✗ 出错了: {result['error']}")
        return

    print(f"\n{'='*50}")
    print(f"  分析结果")
    print(f"{'='*50}")

    if result.get("scores"):
        scores = result["scores"]
        print(f"\n  总分: {scores['total_score']}  评级: {scores['grade']}")
        print(f"  {'─'*40}")
        for d in scores.get("dimensions", []):
            bar = '█' * int(d['score']) + '░' * (10 - int(d['score']))
            print(f"  {d['label']:12s}  {bar} {d['score']}/10")

    analysis = result.get("analysis", {})
    if analysis.get("highlights"):
        print(f"\n  亮点:")
        for h in analysis["highlights"]:
            print(f"    ✓ {h}")

    if analysis.get("issues"):
        print(f"\n  问题:")
        for i in analysis["issues"]:
            print(f"    ✗ {i}")

    if analysis.get("suggestions"):
        print(f"\n  建议:")
        for s in analysis["suggestions"]:
            print(f"    → {s}")

    if result.get("report_path"):
        print(f"\n  报告已保存: {result['report_path']}")


def cmd_skills(args):
    skills = list_skills()
    print(f"\n可用知识包 ({len(skills)} 个):")
    print(f"{'─'*50}")
    for s in skills:
        status_icon = "✓" if s.get("status") == "active" else "○"
        print(f"  {status_icon} {s['id']:30s} {s.get('name', '')}")
    print()


def main():
    parser = argparse.ArgumentParser(description="SkillForge 视频内容分析系统")
    sub = parser.add_subparsers(dest="command")

    p_analyze = sub.add_parser("analyze", help="分析视频/脚本/文本/图片")
    p_analyze.add_argument("input", nargs="+", help="视频链接/文件路径/文字内容")
    p_analyze.add_argument("--skill", default="", help="指定知识包 ID")
    p_analyze.set_defaults(func=cmd_analyze)

    p_skills = sub.add_parser("skills", help="查看所有可用知识包")
    p_skills.set_defaults(func=cmd_skills)

    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        return

    args.func(args)


if __name__ == "__main__":
    main()
