# 2026-06-18 15:35 字幕消失 / 异常短字幕误判修复

## 背景

用户反馈：新分析出来的字幕“都没有了”。服务器检查发现，旧报告字幕资产仍存在，问题集中在新任务 `rE9itjErtxM`：

- `rE9itjErtxM.default-only.txt` 只有 24 字，内容为 `[00:00] think> / <chinese>`；
- `rE9itjErtxM.zh.txt` 只有 12 字，内容为 `[00:00] 想想看。`；
- Pipeline 日志多次显示 `✓ zh | rE9itjErtxM.zh.txt | 12字`，说明异常短字幕被当作有效中文字幕复用，后续报告基于几乎无字幕的材料生成。

这不是前端字幕面板被关闭，而是字幕缓存被 STT 的无效占位输出污染。

## 根因

原逻辑只做了极弱校验：

- `pipeline.py` 的 `_has_source_subtitle()` 只检查文件是否存在，不检查字幕是否有效；
- `ingest.py` 的 STT 兜底只在 `len(text.strip()) < 20` 时拒绝，而本次占位文本长度为 24 字，刚好绕过；
- `pipeline_guard.py` 读取已有 `.zh.txt` 时只检查非空，导致 12 字中文占位字幕被长期复用；
- STT 英文识别返回“无效但非空”文本后，旧逻辑直接返回，不会继续尝试自动语言识别或分段识别。

## 修改内容

### 1. 新增统一字幕有效性校验

文件：`lib/pipeline_guard.py`

新增：

- `is_valid_subtitle_text()`
- `is_valid_subtitle_file()`
- `_subtitle_timestamp_hits()`

校验规则包括：

- 最小字符数；
- 最小时间戳行数；
- 拦截 `<chinese>`、`think>`、`<think>`、`</think>` 等占位/思考标签；
- 去掉时间戳后的实际内容不能过短。

### 2. 加强源字幕和中文字幕读取

文件：`lib/pipeline_guard.py`

- `source_subtitle_path()` 现在只返回有效字幕文件，不再只看存在性；
- `load_source_text_for_analysis()` 会拒绝无效或过短源字幕；
- `load_zh_text_if_exists()` 会拒绝无效或过短中文字幕；
- `ensure_zh_optional()` 遇到已有但无效的 `.zh.txt` 会删除并重新翻译，而不是直接返回。

### 3. 入库阶段拒绝坏字幕缓存

文件：`ingest.py`

- 缓存命中时必须通过 `is_valid_subtitle_file()`；
- 下载到的 VTT 转 TXT 后必须通过有效性校验，否则进入 STT；
- STT 结果必须至少满足更高阈值（默认 120 字、3 条时间戳），否则不写入 `default-only.txt`；
- 防止 `[00:00] think> / <chinese>` 这种占位内容污染后续分析。

### 4. STT 无效输出继续自动语言/分段兜底

文件：`ingest.py`

新增 `_ensure_valid_stt_result()`：

- 英文 STT 如果返回无效短文本，不再算成功；
- 自动继续尝试自动语言识别；
- 整段失败后继续分段识别；
- 分段识别同样会校验每段结果，避免短占位输出被拼进最终字幕。

### 5. Pipeline 开始前清理坏字幕缓存

文件：`pipeline.py`

- `_has_source_subtitle()` 改为只认有效源字幕；
- 新增 `_cleanup_invalid_subtitle_cache()`；
- 如果发现 `.zh.txt`、`.default-only.txt`、`.en.txt` 等无效，会删除坏缓存和相关翻译指标，再重新入库/STT；
- 如果最终仍拿不到有效字幕，会明确失败，不再继续生成“看起来完整、实际无字幕”的报告。

## 服务器处理

已在服务器上清理 `rE9itjErtxM` 的坏缓存：

- 删除 `rE9itjErtxM.zh.txt`（12 字）；
- 删除 `rE9itjErtxM.default-only.txt`（24 字）；
- 删除 `rE9itjErtxM.en.txt` / 报告目录里的坏字幕资产；
- 删除 `rE9itjErtxM.translation_metrics.json` 和 `rE9itjErtxM.terms.json`。

## 验证

本地验证：

```bash
python3 -m py_compile ingest.py pipeline.py lib/pipeline_guard.py
```

关键校验结果：

- `[00:00] think>\n<chinese>` 被判为无效；
- `[00:00] 想想看。` 被判为无效；
- 足够长度且包含 3 条时间戳的字幕被判为有效。

服务器验证：

- 代码已同步到服务器并重启 `com.vidaudit.server`；
- `rE9itjErtxM` 重新入库时，STT 再次返回 24 字占位文本，但已被拒绝，没有写回缓存；
- 第二轮验证显示英文 STT 无效后会继续进入自动语言识别和分段 STT，而不是直接接受坏结果。

## 影响

- 已有正常字幕报告不受影响；
- 后续新任务不会再因为 20–30 字占位 STT 被误判为完整字幕；
- 对 YouTube 无字幕且 STT 服务也拿不到有效文本的视频，任务会明确提示缺少有效字幕，而不是生成误导性的“假完整报告”。
