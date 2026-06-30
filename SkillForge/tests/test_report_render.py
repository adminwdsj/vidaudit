from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.report_render import extract_summary, markdown_to_html


class ReportRenderTest(unittest.TestCase):
    def test_markdown_to_html_renders_table_and_heading(self):
        md = """## 总评总览
这是一句总结。

| 维度 | 分数 |
|------|------|
| 钩子 | 8 |
"""
        html = markdown_to_html(md)
        self.assertIn("<h2>总评总览</h2>", html)
        self.assertIn("<table>", html)
        self.assertIn("钩子", html)

    def test_extract_summary_reads_first_paragraph(self):
        md = """## 总评总览
第一句总结。
第二句总结。

## 快速定位
- 内容评级：A
"""
        summary = extract_summary(md)
        self.assertEqual(summary["one_liner"], "第一句总结。")
        self.assertIn("第二句总结。", summary["top_takeaway"])


if __name__ == "__main__":
    unittest.main()
