# 2026-06-18 16:07 多语言无字幕视频 STT 兜底增强

## 背景

用户反馈：YouTube 视频没有字幕时，需要把葡萄牙语视频的语音直接解成字幕；并且能力不应只覆盖葡萄牙语，而应覆盖更多语言。

此前系统主要依赖远程 Mimo/Whisper 兼容 STT。远程 STT 偶发空文本、无效文本或网关失败时，系统只能返回 `no_subs`，导致无字幕视频无法继续分析。

## 模型选择结论

用户提供的模型列表里，大多数是文本/图像/代码/聊天模型。经服务器实测，当前 `mcfan` OpenAI 兼容网关下，这些 chat 模型无法真正读取音频二进制：

- `mimo-pro`：返回“没有看到音频文件”；
- `mimo`：返回“请提供音频文件”；
- `gpt-5.5` / `gpt-5.4`：返回“未收到音频文件”；
- `nv-nano-omni`：网关转发 OpenRouter 失败；
- `gem-31-pro` / Gemini free 系列：后端连接失败。

因此，真正适合“解字幕”的不是普通聊天模型，而是 ASR/Whisper 类模型，或明确支持音频输入的多模态 ASR 接口。

## 本次改动

### 1. 增加通用音频模型池

文件：`lib/whisper_stt.py`

新增 `VIDAUDIT_CHAT_ASR_MODELS` 候选池，默认顺序：

```text
mimo-pro,mimo,nv-nano-omni,gpt-5.5,gpt-5.4,gem-31-pro,gemini-flash-lite-free,Gemini-Flash-Free
```

用途：远程 Whisper/Mimo 失败后，尝试 OpenAI 兼容 `/chat/completions` 音频输入。

同时加入无效返回识别：

- “no audio file attached”
- “please provide the audio file”
- “未收到音频文件”
- “请上传音频文件”
- 过短文本
- 时间戳不足

这些结果不会再被当成有效字幕。

### 2. 增加本地 `whisper.cpp` 兜底

当远程 STT 和通用音频模型池都失败时，系统自动调用服务器本地 `whisper.cpp`：

- 安装位置：`/opt/homebrew/bin/whisper-cli`
- 模型默认搜索路径：
  - `data/models/whisper/ggml-small.bin`
  - `data/models/whisper/ggml-base.bin`
  - `data/models/whisper/ggml-tiny.bin`
- 当前已部署模型：`~/srv/vidaudit/data/models/whisper/ggml-tiny.bin`

本地 Whisper 会先把音频转换为 16k 单声道 WAV，再执行多语言识别。

### 3. 支持更多语言

本地 Whisper 多语言模型支持自动识别与多语言转写，覆盖常见语言，包括但不限于：

- 葡萄牙语
- 西班牙语
- 英语
- 法语
- 德语
- 意大利语
- 日语
- 韩语
- 中文
- 俄语
- 阿拉伯语等

系统仍然会把转写出的源语言字幕交给后续翻译链路，最终生成中文二配台本。

## 服务器验证

验证视频：`rE9itjErtxM`

服务器音频文件：

```text
~/srv/vidaudit/data/cache/rE9itjErtxM.audio.mp3
```

验证结果：

```text
MODEL_PATH /Users/macminim4/srv/vidaudit/data/models/whisper/ggml-tiny.bin exists True
AUDIO_MB 3.62
本地 Whisper 转写成功: 16757字
LOCAL_OK_CHARS 16757 SEGS 151 VALID True
WROTE /Users/macminim4/srv/vidaudit/data/cache/rE9itjErtxM.default-only.txt
```

输出字幕预览为葡萄牙语时间戳字幕，例如：

```text
[00:00] Pai, há graças a diminuição daqui...
[00:12] Pai, tá que ele se esperado?...
[00:19] Mescula todo aí...
```

说明：无 YouTube 字幕的视频现在已经能通过本地 Whisper 解出葡语字幕，并通过有效性校验。

## 当前策略

无字幕视频的 STT 顺序：

1. 远程主 STT：`WHISPER_MODEL`
2. 远程 fallback STT：`WHISPER_FALLBACK_MODEL`
3. 通用音频模型池：`VIDAUDIT_CHAT_ASR_MODELS`
4. 本地 `whisper.cpp` 多语言模型

## 后续建议

当前为了先跑通，使用 `ggml-tiny.bin`，速度快但准确率一般。若葡语或其他非英语内容需要更高质量，建议后续下载并启用：

- `ggml-base.bin`：速度与质量折中；
- `ggml-small.bin`：质量更好，但模型约 465MB，下载和推理更慢；
- `ggml-medium.bin`：质量更高，但资源占用更大。

只需要把模型放到 `~/srv/vidaudit/data/models/whisper/`，系统会按 `small > base > tiny` 优先选择。
