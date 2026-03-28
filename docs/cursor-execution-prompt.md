# Cursor 执行引导 — Pipeline 优化落地

> 把本文件内容作为首轮 prompt 发给 Cursor，建立工作契约。
> 后续每个 Phase 单独开一个 Cursor 对话，引用本文件 + 指南中对应章节。

---

## 第一步：发给 Cursor 的总纲 Prompt（直接复制）

```
你是这个项目的协作开发者。我有一份 Pipeline 优化指南（docs/pipeline-optimization-guide.md），
它是由另一个 AI Agent 在审计完整个代码库后生成的改造方案。

## 工作模式

1. **辩证执行，不盲从指南**
   - 指南中的代码片段是"伪代码级参考"，不是可以直接粘贴的成品
   - 每个改动前，你必须先读相关源文件的实际代码，理解当前实现
   - 如果你发现指南的方案与实际代码有冲突、有更好的做法、或有遗漏，
     请先说明你的判断，我们讨论后再动手

2. **逐 Phase 推进，每步验收**
   - 我会按优先级一次给你一个 Phase
   - 每个 Phase 完成后，跑验收命令确认通过再进入下一个
   - 如果验收不通过，先排查修复，不要跳到下一步

3. **最小改动原则**
   - 改现有文件，不要重写整个文件
   - 不要"顺手"重构不在本 Phase 范围内的代码
   - 保持 git diff 干净，每个 Phase 一个 commit

4. **你应该质疑的地方**
   - 指南说"新建文件"→ 先想能不能在现有文件中加一个函数解决
   - 指南给的正则/解析逻辑 → 先看实际数据格式是否匹配
   - 指南给的阈值（如 0.7, 0.35）→ 这些是估算值，跑完数据后可能需要调整
   - 指南假设的数据结构（如 calibration.json 的字段）→ 先确认实际结构

请先阅读 docs/pipeline-optimization-guide.md 全文，然后告诉我：
1. 你对整体方案的理解（用 3 句话概括）
2. 你觉得哪些地方可能有问题或需要调整
3. 确认你准备好从 Phase 0 开始
```

---

## 第二步：逐 Phase 下发（每个 Phase 开新对话或在同一对话继续）

### Phase 0 — 概念拆分（P0，最先做）

```
开始执行 Phase 0: 概念拆分。参考 docs/pipeline-optimization-guide.md 第二章 Phase 0。

请先做：
1. 读 prompts/step1_story/common.md，找到当前"精彩段落"的定义位置
2. 读 prompts/step1_ops/common.md，了解运营如何引用"精彩段落"
3. 读 prompts/step3/distiller.md，了解蒸馏如何使用"亮点"

然后告诉我你打算怎么改，我确认后再动手。

验收：python3 pipeline.py <一个视频ID> 跑通，报告中出现"重播热点"标签。
```

### Phase 1 — Few-Shot 注入（P0）

```
开始执行 Phase 1: Few-Shot 样本注入。参考指南 Phase 1。

请先做：
1. 读 audit-web/reports/ 下是否存在 heatmap-calibration.json，确认实际数据结构
2. 读 lib/llm_client.py 的 load_prompt() 函数，了解 prompt 加载机制
3. 读 pipeline.py 的 step1_triangle()，找到编剧 prompt 的构建位置

关键质疑点：
- 指南建议新建 lib/few_shot_highlights.py，你觉得有必要单独建文件吗？
  还是在 lib/llm_client.py 或 scripts/heatmap_calibrate.py 中加函数更合理？
- calibration 数据的实际字段名可能和指南假设的不同，以实际为准

验收：python3 scripts/heatmap_calibrate.py 输出平均 F1
```

### 3.1 + 3.2 — 运营瘦身 + 蒸馏去重（P1，可合并做）

```
开始执行 3.1 运营输入瘦身 + 3.2 蒸馏去重。参考指南第三章 3.1 和 3.2。

请先做：
1. 读 pipeline.py 的 _build_ops_user_msg()，看实际拼接逻辑
2. 读 pipeline.py 的 step3_distill()，看 user_parts 的构建
3. 估算当前 user_msg 的实际长度（可以加 print(len(...)) 临时测量）

关键质疑点：
- 指南建议新建 lib/summary_extractor.py，但提取逻辑可能很简单，
  想想是不是直接在 pipeline.py 里写两个私有函数就够了
- 指南的正则表达式是猜的，必须对照实际的编剧/数据输出格式来写
- "封面较短可保留全文" → 先确认封面输出到底多长

验收：跑一个视频，打印 ops user_msg 和 step3 user_msg 的字数
```

### Phase 2 — Step 3.7 校准反馈循环（P1）

```
开始执行 Phase 2: Step 3.7 校准反馈循环。参考指南 Phase 2。

这是最复杂的改动，请特别注意：
1. 先读 pipeline.py 的 STAGE_REGISTRY 和 run_pipeline()，理解阶段注册机制
2. 读 scripts/heatmap_calibrate.py 的 calibrate_video()，确认它的入参和返回值
3. 确认 extract_highlights() 是否存在，如果不存在需要自己实现

关键质疑点：
- 修正 prompt 让 LLM "只改亮点深拆章节" 实际上很难控制，
  可能需要更严格的输出格式约束或后处理验证
- 用蒸馏模型做修正 vs 用更轻量的方式（如程序化替换），哪个更可靠？
- 0.7 的命中率阈值可能需要根据实际数据调整

验收：跑一个已知低命中率的视频，观察 Step 3.7 是否触发并修正
```

### 后续 Phase 按需下发

```
3.3 纯文本替代锚点 → 读 lib/anchor_scores.py 后执行
3.4 自审 FAIL 标记 → 读 pipeline.py 的返工逻辑后执行
4.x 前端模块化 → 这个最好人工规划拆分边界，让 Cursor 逐模块迁移
Phase 3-4 → 需要积累足够校准数据后再做，暂不下发
```
P2 待办——"功能 Phase 全部完成后，统一重编号为语义化命名（如 calibrate、self_audit、grade_fix）"。这比数字编号更好，彻底避免编号跳跃问题。
---

## 给你自己的备忘

### 每个 Phase 完成后做的事

1. `git diff` 检查改动范围是否合理
2. 跑验收命令
3. 选一个视频端到端测试：`python3 pipeline.py <vid>`
4. 如果通过，`git add <相关文件> && git commit -m "feat: Phase X - <描述>"`
5. 在指南末尾更新基线数据

### 如果 Cursor 上下文满了

- 开新对话，把上一轮的 git diff 和验收结果贴进去作为上下文
- 引用指南中下一个 Phase 的章节
- 不需要重复整份指南

### 你应该否决 Cursor 的情况

- 它想一次改 3 个以上文件但没法说清依赖关系
- 它跳过了"先读文件"直接开始写代码
- 它说"我重写了整个函数"而不是最小修改
- 它改了不在当前 Phase 范围内的代码
