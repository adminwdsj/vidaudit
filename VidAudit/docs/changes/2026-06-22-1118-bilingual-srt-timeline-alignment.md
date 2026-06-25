# 中英文 SRT 时间轴对齐修复

时间：2026-06-22 11:18

## 问题

用户在剪映中导入 `rE9itjErtxM` 的中英文 SRT 后发现：中英文字幕对不上。

经检查：

- 中文 `rE9itjErtxM.zh.txt`：239 行。
- 英文 `rE9itjErtxM.en.txt`：286 行。
- 源语言 `rE9itjErtxM.default-only.txt`：151 行。
- 中英文时间戳从第 2 条开始错位：
  - 中文第 2 条：`[00:04] 故障体血条出来了！`
  - 英文第 2 条：`[00:02] I think it's already started.`

## 根因

此前为了优化英文 SRT 的阅读体验，对英文字幕做了按句拆分和时间点重排；但中文字幕仍然沿用旧翻译时间轴。

因此：

- 英文字幕更细：286 行；
- 中文字幕较粗：239 行；
- 两者导入剪辑软件后无法上下轨对齐。

## 修复策略

中英文字幕必须共用同一套时间轴。

本次确定以英文 `.en.txt` 为主时间轴，因为英文字幕已经完成更细粒度断句，更适合作为剪辑字幕轨道。随后重新生成中文字幕：

`英文字幕 .en.txt（主时间轴） → 逐行对齐翻译 → 中文字幕 .zh.txt`

要求：

1. 中文行数必须等于英文行数。
2. 第 N 条中文必须对应第 N 条英文。
3. 每一行时间戳必须完全一致。
4. 禁止中文翻译合并、拆分、删除、新增字幕行。

## 代码变更

### `lib/translate_subtitles.py`

新增：

- `_build_aligned_chinese_system()`
- `_build_aligned_chinese_user_prompt()`
- `_timestamped_rows()`
- `_force_timestamp_signature()`
- `translate_english_to_chinese_aligned()`

`translate_english_to_chinese_aligned()` 会：

- 读取 `<vid>.en.txt`；
- 使用英文字幕时间戳作为唯一时间轴；
- 分块翻译为中文；
- 每块翻译后强制恢复期望时间戳；
- 最终输出 `<vid>.zh.txt`；
- 校验中文时间戳列表是否与英文完全一致。

### `lib/pipeline_guard.py`

在默认无后缀的自动中文字幕生成路径中，优先调用：

```python
translate_english_to_chinese_aligned(...)
```

后续普通视频生成中英文字幕时，会优先保持中英文时间轴一致。

## 服务器修复与验证

已对 `rE9itjErtxM` 重新生成对齐版中文字幕，并重建前端。

验证结果：

```text
VERIFY_ZH_COUNT 286
VERIFY_EN_COUNT 286
VERIFY_TS_EQUAL True
```

前 10 条对齐样例：

```text
1 00:00 ZH= 爸爸，因为故障在这里扩散…… | EN= Dad, thanks to the glitch spreading here...
2 00:02 ZH= 我觉得它已经开始了。 | EN= I think it's already started.
3 00:05 ZH= 你能看到故障体进度条吗？ | EN= Can you see the Glitch bar?
4 00:07 ZH= 说明它开始吞掉世界了。 | EN= That means it's begun consuming the world.
5 00:10 ZH= 伙计，我们不能让它全吞掉。 | EN= We can't let it consume everything, man.
```

构建验证：

- Astro build 成功；
- 报告页面 HTML 同时包含中文和英文字幕；
- `com.vidaudit.server` 已重启。

## 结果

重新从报告页导出的中文 SRT 和英文 SRT：

- 行数一致；
- 每条时间戳一致；
- 第 N 条中文对应第 N 条英文；
- 导入剪映/剪辑软件后，上下两条字幕轨道应能按时间轴对齐。
