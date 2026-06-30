# 准确优先的中英文对齐字幕修复

时间：2026-06-22 13:46

## 背景

用户确认需求：中文字幕不能只是自然，还必须准确忠实英文，并且中英文字幕必须对得上。

此前一版为提升中文口语自然度，部分字幕存在意译过头或信息省略的问题，例如：

- 英文 `You keep searching over there, and if you find the Glitch, come back. I had no idea.` 中的 `I had no idea` 被省略；
- 个别跨行英文被改写成更顺口中文，但严格逐意看有信息损失；
- 人名偶尔被保留为英文 `Chic/Cadu`，未统一为中文术语。

## 修复目标

新的优先级：

1. 准确忠实英文原意；
2. 中英文条数和时间戳严格一致；
3. 在不牺牲准确性的前提下保持中文自然。

## 代码调整

文件：`lib/translate_subtitles.py`

### 1. 重写对齐中文字幕提示词

将 `translate_english_to_chinese_aligned()` 的系统提示词从“中文配音导演/自然改写”调整为“专业中英字幕校译师/准确优先”。

新增硬性规则：

- 不能漏译：人物、动作、判断、否定、数量、对象、地点都要体现；
- 不能乱译：不能为了顺口添加英文没有的剧情、因果、情绪或结论；
- 不能过度概括：英文包含两个意思时，中文也要尽量保留两个意思；
- 英文跨行半句时，中文可以承接，但不能丢信息；
- 输出前自检每行中文是否忠实表达对应英文。

### 2. 固化术语后处理

在 `_polish_aligned_chinese_text()` 中补充：

- `Chic` → `奇克`
- `Cadu` → `卡杜`
- `Gui` → `圭`

同时保留：

- `Glitch` → `故障体`
- `Glitch bar` → `故障体血条`

## 重新生成与验证

已强制重新生成 `rE9itjErtxM.zh.txt`。

验证结果：

```text
VERIFY_ZH_COUNT 286
VERIFY_EN_COUNT 286
VERIFY_TS_EQUAL True
VERIFY_ENGLISH_NAMES_LEFT 0
```

关键抽查：

```text
PAIR 64 02:16
EN=You keep searching over there, and if you find the Glitch, come back. I had no idea.
ZH=你继续在那边找，如果找到故障体，就回来。我完全不知道。

PAIR 111-112 03:52-03:53
EN=He's already taken 20% of the world, and we can't let him finish / this base.
ZH=他已经占领了世界的20%，我们不能让他完成 / 这个基地。

PAIR 166-167 06:10-06:14
EN=This is a corrupted block, and from what I've studied, if we can / make tools with this ore, we can destroy Glitch blocks.
ZH=这是被污染的方块，根据我的研究，如果我们能 / 用这种矿石做工具，就能摧毁故障体方块。
```

## 部署

- 已部署 `lib/translate_subtitles.py` 到服务器；
- 已更新 `data/cache/rE9itjErtxM.zh.txt`；
- 已更新 `data/reports/rE9itjErtxM.zh.txt`；
- 已运行 `scripts/build_frontend_assets.py`；
- Astro build 成功；
- 已重启 `com.vidaudit.server`；
- 已同步本地 `/Users/admin/001-Web/rE9itjErtxM.zh.srt`。

## 结论

当前版本相比上一版更符合用户目标：

- 以翻译准确为第一优先级；
- 中英文 286 条逐条对应；
- 时间戳完全一致；
- 人名和术语统一；
- 可用于导出中英文 SRT 后在剪辑软件中对齐使用。

注意：机器翻译不能保证 100% 人工审校级无误，如需发布级字幕，仍建议对最终 SRT 做人工抽检或全量审校。
