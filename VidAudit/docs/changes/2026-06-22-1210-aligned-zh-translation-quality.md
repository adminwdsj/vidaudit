# 对齐中文字幕翻译质量修复

时间：2026-06-22 12:10

## 问题

用户反馈当前中文字幕翻译质量有问题，要求仔细调整，同时确保中英文字幕继续对齐。

抽查 `rE9itjErtxM.zh.srt` 后发现，虽然中英文时间轴已经一致，但中文偏直译，不适合游戏视频二配：

- `Dad` 被翻成“爸爸”，语境中更自然是“爸”；
- `Glitch bar` 被翻成“故障体进度条”，游戏语境更适合“故障体血条”；
- `man` 被机械翻成“伙计”；
- 部分短字幕因英文断句很细，中文出现半截句，例如“它最先影响那边，不过现在还没”；
- 语气整体偏书面，不像中文少儿 Minecraft 视频台词。

## 修复

### 1. 强化对齐中文字幕提示词

文件：`lib/translate_subtitles.py`

将 `translate_english_to_chinese_aligned()` 使用的提示词从“字幕翻译师”改为“少儿游戏视频中文配音导演”，但继续保持强约束：

- 必须保留每一行时间戳；
- 输出行数必须和输入英文行数一致；
- 第 N 行中文必须对应第 N 行英文；
- 禁止合并、拆分、删除、新增字幕行。

同时加强中文质量要求：

- 儿童 Minecraft/游戏剧情视频风格；
- 短、急、自然；
- 不直译、不翻译腔；
- `Dad` 优先译为“爸”；
- `man / bro / dude` 不机械翻成“伙计”；
- `Glitch` 统一为“故障体”，`Glitch bar` 统一为“故障体血条”。

### 2. 新增对齐中文字幕后处理

新增 `_polish_aligned_chinese_text()`：

- 将“爸爸”改为“爸”；
- 清除机械词“伙计”；
- 将“故障体进度条/故障进度条”统一为“故障体血条”；
- 将部分翻译腔短语改成更自然表达；
- 保留原时间戳和行结构。

### 3. 重新生成 `rE9itjErtxM` 中文字幕

使用英文 `rE9itjErtxM.en.txt` 的 286 条时间轴重新生成中文：

```text
VERIFY_ZH_COUNT 286
VERIFY_EN_COUNT 286
VERIFY_TS_EQUAL True
```

质量检查：

```text
VERIFY_BAD_WORD_伙计 0
VERIFY_BAD_WORD_进度条 0
```

半截句扫描：

```text
VERIFY_SUSPICIOUS_COUNT 0
```

前 10 条样例：

```text
1 00:00 ZH= 爸，故障在这扩散了… | EN= Dad, thanks to the glitch spreading here...
2 00:02 ZH= 好像已经开始了。 | EN= I think it's already started.
3 00:05 ZH= 看到故障体血条了吗？ | EN= Can you see the Glitch bar?
4 00:07 ZH= 它在吞这个世界。 | EN= That means it's begun consuming the world.
5 00:10 ZH= 不能让它全吞了！ | EN= We can't let it consume everything, man.
```

### 4. 构建与部署

- 已将新 `rE9itjErtxM.zh.txt` 写入 `data/cache` 和 `data/reports`；
- 已运行 `scripts/build_frontend_assets.py`；
- Astro build 成功；
- 已重启 `com.vidaudit.server`。

## 结果

重新从报告页导出的中文 SRT：

- 中文更自然，更像游戏视频二配台词；
- 没有“伙计”“故障体进度条”等明显直译词；
- 无扫描出的半截句；
- 中英文仍然都是 286 条；
- 每一条时间戳完全一致，可继续在剪辑软件中对齐使用。
