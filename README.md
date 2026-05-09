# VoxFlow

全局语音输入工具，按下快捷键即可在任意应用中语音输入文字。基于 faster-whisper 本地推理，支持 GPU 加速，可选 LLM 润色。

---

## 功能概览

- **全局快捷键** — 在任意窗口（微信、Word、浏览器、IDE…）直接语音输入，无需切换应用
- **三种触发模式** — PTT（按住）/ Toggle（单击切换）/ Hybrid（短按切换 · 长按按住）
- **本地 ASR** — faster-whisper large-v3-turbo，GPU 推理单句延迟约 0.5–1 秒
- **LLM 润色** — 可选，自动清理口语填充词、修正语序；上下文感知（微信聊天 / 代码编辑器 / 文档 / 默认各有不同 Prompt）
- **词典自动学习** — 比对 ASR 与润色结果，积累高频专有名词，下次优先纠正
- **悬浮录音按钮** — 可选，桌面常驻按钮，鼠标单击录音，支持自定义 PNG / GIF 图片（含动图）
- **历史记录** — 记录每次转录内容，可随时复制重用

---

## 系统要求

| 项目 | 要求 |
|------|------|
| 操作系统 | Windows 10 / 11（64 位） |
| 显卡 | NVIDIA GPU（GTX 1060 及以上），已安装最新驱动 |
| 内存 | 8 GB 以上 |
| 网络 | 首次运行需联网，自动下载语音模型（约 800 MB） |

> 无 NVIDIA 显卡时可切换为 CPU 模式，速度较慢（单句约 5–15 秒）。

---

## 快速开始（打包版）

1. 解压压缩包到任意目录，例如 `C:\VoxFlow\`
2. 双击 `VoxFlow.exe`
3. 首次启动自动下载语音模型，等待约 3–5 分钟，**请勿关闭**
4. 下载完成后，右下角系统托盘出现 VoxFlow 图标，即可使用

**默认快捷键：`Ctrl + Alt + Space`（PTT 模式，按住说话，松开识别）**

---

## 界面说明

右键系统托盘图标 → **设置**，打开主界面。

### 基础设置

| 设置项 | 说明 |
|--------|------|
| 录音快捷键 | 支持 Alt / Ctrl / Shift + 任意键，点击输入框后按键即可录入 |
| 触发模式 | PTT = 按住录音；Toggle = 单击开始再单击停止；Hybrid = 短按 Toggle / 长按 PTT |
| 输入设备 | 选择麦克风，留空使用系统默认 |
| 录音悬浮条 | 录音时显示波形、计时、目标应用名 |
| 说话气泡 | 转录完成后短暂显示识别文字 |
| 悬浮录音按钮 | 桌面常驻按钮，鼠标点击录音（不抢占输入焦点） |

### 语音模型

| 设置项 | 说明 |
|--------|------|
| 模型大小 | 默认 `large-v3-turbo`，速度与准确率最佳平衡 |
| 计算设备 | `cuda`（GPU）/ `cpu`；修改后重启生效 |
| 识别语言 | 默认 `zh`（中文），可改为 `en` 或留空自动识别 |

### LLM 润色

| 设置项 | 说明 |
|--------|------|
| 启用润色 | 填入 API Key 后自动开启 |
| API URL | 兼容任意 OpenAI 协议端点（OpenAI / Groq / Cerebras / 本地 Ollama…） |
| API Key | 对应服务商的密钥 |
| 模型名称 | 对应服务商支持的模型名 |
| 跳过润色 | ASR 置信度足够高时自动跳过 LLM，降低延迟 |
| 词典自动学习 | 自动积累专有名词 |

**推荐免费选项：**
- [Groq](https://console.groq.com/)：`llama-3.3-70b-versatile`，速度快，有免费额度
- [Cerebras](https://cloud.cerebras.ai/)：`qwen-3-235b`，极速，有免费额度

### 场景提示词

针对不同应用自动切换润色风格：

| 场景 | 匹配应用（进程名关键词） | 风格 |
|------|--------------------------|------|
| 聊天 | weixin、xiezuo | 微信消息风格，保留语气词，去掉句号 |
| 代码编辑器 | claude、code、studio | 清晰对话，去除填充词，适合向 AI 提问 |
| 文档 / 写作 | notion、obsidian | 书面断句，自动 Markdown 格式 |
| 默认 | 其他所有应用 | 通用整理，删填充词，修正语序 |

可在界面中自定义关键词和提示词。

---

## 替换词典

自动学习的专有名词词典，用于将 ASR 常见误识别纠正为正确写法。

例如：ASR 识别为"扣扣"→ 词典记录"QQ"，下次自动替换。

**手动添加**：设置 → 替换词典 → 输入框填写 `错误写法 -> 正确写法`

---

## 常见问题

**识别结果为空**
- 检查麦克风是否选对（设置 → 输入设备）
- 检查 VAD 静音过滤是否误过滤（临时关闭 vad_filter 测试）

**快捷键无响应**
- 以管理员身份运行 VoxFlow.exe
- 检查快捷键是否与其他软件冲突，换一个组合键

**首次启动长时间无反应**
- 正在后台下载语音模型（~800 MB），耐心等待，不要关闭

**没有 NVIDIA 显卡**
- 设置 → 语音模型 → 计算设备改为 `cpu`，计算类型改为 `int8`，重启生效

**LLM 润色延迟高**
- 换用 Groq 或 Cerebras（速度更快）
- 或关闭润色，仅使用 ASR 原始结果

---

## 目录结构（打包版）

```
VoxFlow/
├── VoxFlow.exe          # 主程序
├── config.yaml          # 配置文件（首次运行自动生成）
├── data/
│   ├── history.json     # 历史记录
│   └── dictionary.yaml  # 替换词典
└── _internal/           # 运行时依赖（请勿修改）
```

---

## 开发环境搭建

```bash
# 1. 克隆仓库
git clone <repo-url>
cd voxflow

# 2. 创建虚拟环境
python -m venv .venv
.venv\Scripts\activate

# 3. 安装 CUDA 依赖（需要 NVIDIA GPU）
pip install nvidia-cublas-cu12

# 4. 安装其余依赖
pip install -r requirements.txt

# 5. 启动
python run.py
```

**打包为 exe：**

```bash
双击 packaging\build.bat
# 输出：packaging\dist\VoxFlow\
```

---

## 技术栈

| 组件 | 库 |
|------|----|
| 语音识别 | [faster-whisper](https://github.com/SYSTRAN/faster-whisper)（CTranslate2 后端） |
| LLM 润色 | OpenAI Python SDK（兼容任意 OpenAI 协议端点） |
| GUI | CustomTkinter |
| 音频采集 | sounddevice |
| 全局快捷键 | Windows RegisterHotKey API（ctypes） |
| 中文分词 | jieba + pypinyin |
| 打包 | PyInstaller |
