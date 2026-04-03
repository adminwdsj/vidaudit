## Step 03.05 评级格式修正

本阶段由程序直接校正评级格式，不调用 LLM。

- 执行结果：已按统一 V7 口径重算并回填
- 修正前：S / 8.12
- 修正后：A / 8.18
- 作用范围：同步更新 report.md、step-03-01-distill.md、report_summary.json，并回写数据库/前端产物
