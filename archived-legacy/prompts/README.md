# 提示词库

## 活跃模型

`kimi`, `coder-model`, `gemini-3.0-pro`, `gpt-5.2`

模型配置见 `audit-web/model-settings.json`。

## 目录结构

```
prompts/
  step1/          # Step 1 发散分析
    common.md     # 公共基础提示词
    <model>.md    # 模型特化（模板变量：{{common}}）
  step2/          # Step 2 ROI 决策
    common.md
    <model>.md
  step3/          # Step 3 主编顾问
    distiller.md  # 唯一提示词（无模型特化）
  cover/          # 封面分析（视觉模型）
    analyst.md    # 唯一提示词（无模型特化）
  translate/      # 字幕翻译（中文二配台本）
    <model>/
      system.md
      user_full.md
      user_chunk.md
      translate_rules.md
      polish_system.md
      polish_user.md
```

## 加载逻辑

- Step1/2: `load_prompt(step, model)` 读 `common.md` + `{model}.md`，支持前缀匹配回退
- Step3: 只读 `distiller.md`
- Cover: 只读 `cover/analyst.md`（视觉模型，输入封面图片+元数据）
- Translate: 读 `translate/{model}/` 下 6 个文件，若目录不存在则回退到 `gpt-5.2/`

模板变量：
- Step1/2: `{{common}}` — 公共提示词内容
- Translate: `{{style_note}}`, `{{all_text}}`, `{{chunk_text}}`, `{{context_section}}`, `{{script_text}}`

## 封面模型约定

- `Gemini-3-Flash` 是当前项目里**最适合做封面评分**的模型，也是 `cover` 阶段默认模型。
- 原因：在本项目三轮封面专项训练和实际对比测试里，`Gemini-3-Flash` 对少儿封面的**视觉钩子、巨大化猎奇、体量反差、移动端识别、点击契约**判断最稳定，整体比 `gemini-3-free` 和 `claude-s46-free` 更适合生产使用。
- 若未来同事或 agent 调整封面评分模型，除非有新的专项验证证据，否则默认继续使用 `Gemini-3-Flash`。
- 配置位置：`audit-web/model-settings.json` 的 `current.cover`。
- 测试页面：`cover_ab_test.html` / `scripts/cover_ab_test.py` 已明确标注该约定。

## 关键设计决策

1. 受众决定标准：先判断视频给谁看，再用那个群体的视角评判
2. 尊重市场反馈：高播放量视频用"学习+优化"姿态
3. 节奏容忍度按时长动态：19 分钟视频不该用 3 分钟视频的节奏标准
4. 问题只列致命伤：不是"还能更好"就算问题
5. 精彩段落全面捕获：反派出现、反转、追逐、搞笑、牺牲都要抓住
6. 好桥段带模式标签：为未来知识库做数据准备
