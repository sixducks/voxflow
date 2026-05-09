# 🎙 VoxFlow

<p align="center">
  <b>全局语音输入 · 本地推理 · 任意应用直接说话</b><br>
  <sub>Press a hotkey → speak → text appears. No cloud, no latency surprises.</sub>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/platform-Windows%2010%2F11-blue?logo=windows" />
  <img src="https://img.shields.io/badge/python-3.10%2B-blue?logo=python&logoColor=white" />
  <img src="https://img.shields.io/badge/ASR-faster--whisper-orange" />
  <img src="https://img.shields.io/badge/GPU-CUDA%20recommended-76b900?logo=nvidia" />
  <img src="https://img.shields.io/badge/license-MIT-green" />
</p>

<p align="center">
  <a href="https://aivar216.github.io/voxflow/demo.html"><b>🖥 在线交互演示 →</b></a>
</p>

---

<p align="center">
  <img src="assets/demo.png" width="860" alt="VoxFlow 界面截图" />
</p>

---

## 为什么用 VoxFlow？

大多数语音输入工具要么依赖云端（延迟高、隐私风险），要么只能在固定应用里用。VoxFlow 的目标是：**按下快捷键，在任何窗口说话，文字直接出现在光标处**。

- **本地推理**：faster-whisper + GPU，单句约 0.5–1 秒，无需联网
- **全局注入**：微信、Word、浏览器、IDE、终端……任意应用一视同仁
- **LLM 润色**：可选。自动去除"那个、嗯、就是"，修正语序；不同应用场景切换不同 Prompt
- **越用越准**：词典自动学习，把 ASR 的常见误识别（"法斯特"→`faster-whisper`）记下来下次修正

---

## 核心功能

| 功能 | 说明 |
|------|------|
| **全局快捷键** | 在任意窗口直接语音输入，无需切换应用 |
| **三种触发模式** | PTT（按住）/ Toggle（单击切换）/ Hybrid（短按切换·长按按住） |
| **本地 ASR** | faster-whisper large-v3-turbo，GPU 单句约 0.5–1 s |
| **LLM 润色** | 兼容 OpenAI 协议，支持 Groq / Cerebras / Ollama 等任意端点 |
| **上下文感知 Prompt** | 微信聊天 / 代码编辑器 / 文档写作，各自一套润色风格 |
| **词典自动学习** | 比对 ASR 与润色结果，积累高频专有名词 |
| **悬浮录音按钮** | 桌面常驻按钮，支持自定义 PNG / GIF 动图 |
| **历史记录** | 每次转录均记录，随时复制重用 |

---

## 系统要求

| 项目 | 要求 |
|------|------|
| 操作系统 | Windows 10 / 11（64 位） |
| 显卡 | NVIDIA GPU（GTX 1060+），已安装最新驱动 |
| 内存 | 8 GB 以上 |
| 网络 | 首次运行需联网，自动下载语音模型（约 800 MB） |

> 无 NVIDIA 显卡时可切换为 CPU 模式（单句约 5–15 秒）。

---

## 快速开始

### 方式一：打包版（推荐）

1. 前往 [Releases](https://github.com/Aivar216/voxflow/releases) 下载最新 `VoxFlow.zip`
2. 解压到任意目录，双击 `VoxFlow.exe`
3. 首次启动自动下载语音模型（约 3–5 分钟），**请勿关闭**
4. 右下角系统托盘出现 VoxFlow 图标即可使用

**默认快捷键：`Alt + CapsLock`（Toggle 模式，单击开始/停止）**

### 方式二：源码运行

```bash
# 1. 克隆仓库
git clone https://github.com/Aivar216/voxflow.git
cd voxflow

# 2. 创建虚拟环境
python -m venv .venv
.venv\Scripts\activate

# 3. 安装 CUDA 依赖（需要 NVIDIA GPU）
pip install nvidia-cublas-cu12

# 4. 安装其余依赖
pip install -r requirements.txt

# 5. 复制配置文件并填入你的设置
copy config.yaml.example config.yaml

# 6. 启动
python run.py
```

**打包为 exe：**
```bash
双击 packaging\build.bat
# 输出：packaging\dist\VoxFlow\
```

---

## 配置说明

首次运行会在同目录生成 `config.yaml`，也可参考 [`config.yaml.example`](config.yaml.example) 手动创建。

### LLM 润色（可选）

填入任意 OpenAI 协议端点即可启用，推荐免费选项：

| 服务商 | 模型 | 速度 | 免费额度 |
|--------|------|------|----------|
| [Groq](https://console.groq.com/) | `llama-3.3-70b-versatile` | ⚡ 极快 | ✅ 有 |
| [Cerebras](https://cloud.cerebras.ai/) | `qwen-3-235b` | ⚡ 极快 | ✅ 有 |
| [Ollama](https://ollama.ai/) | 任意本地模型 | 取决于硬件 | ✅ 完全本地 |

### 场景提示词（上下文感知）

VoxFlow 自动检测当前前台应用，切换润色风格：

| 场景 | 匹配应用 | 效果 |
|------|----------|------|
| 聊天 | 微信、钉钉、飞书… | 口语风格，保留语气词，去掉句号 |
| 代码编辑器 | VS Code、Cursor、PyCharm… | 保留专业术语，适合向 AI 提问 |
| 文档写作 | Notion、Obsidian、Word… | 书面断句，Markdown 格式 |
| 默认 | 其他所有应用 | 通用整理 |

---

## 界面说明

右键系统托盘图标 → **设置**，打开主界面。

<details>
<summary>展开查看详细设置项</summary>

### 基础设置

| 设置项 | 说明 |
|--------|------|
| 录音快捷键 | 点击输入框后按键即可录入 |
| 触发模式 | PTT / Toggle / Hybrid |
| 输入设备 | 选择麦克风，留空使用系统默认 |
| 录音悬浮条 | 录音时显示波形、计时、目标应用名 |
| 说话气泡 | 转录完成后短暂显示识别文字 |
| 悬浮录音按钮 | 桌面常驻按钮，支持自定义动图 |

### 语音模型

| 设置项 | 说明 |
|--------|------|
| 模型大小 | 默认 `large-v3-turbo`，速度与准确率最佳平衡 |
| 计算设备 | `cuda`（GPU）/ `cpu`；修改后重启生效 |
| 识别语言 | 默认自动识别（支持中英文混合） |

### 替换词典

自动学习的专有名词词典，将 ASR 常见误识别纠正为正确写法。  
**手动添加**：设置 → 替换词典 → 填写 `错误写法 -> 正确写法`

</details>

---

## 常见问题

<details>
<summary><b>识别结果为空</b></summary>

- 检查麦克风是否选对（设置 → 输入设备）
- 临时关闭 VAD 静音过滤（`config.yaml` 中 `vad_filter: false`）测试

</details>

<details>
<summary><b>快捷键无响应</b></summary>

- 以**管理员身份**运行 `VoxFlow.exe`
- 检查快捷键是否与其他软件冲突，换一个组合键

</details>

<details>
<summary><b>首次启动长时间无反应</b></summary>

- 正在后台下载语音模型（~800 MB），耐心等待，不要关闭窗口

</details>

<details>
<summary><b>没有 NVIDIA 显卡</b></summary>

- 设置 → 语音模型 → 计算设备改为 `cpu`，计算类型改为 `int8`，重启生效

</details>

<details>
<summary><b>LLM 润色延迟高</b></summary>

- 换用 Groq 或 Cerebras（推理速度极快）
- 或关闭润色，仅使用 ASR 原始结果

</details>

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

---

## 目录结构

```
voxflow/
├── voxflow/              # 核心源码
│   ├── asr/              # 语音识别引擎
│   ├── llm/              # LLM 润色 + 词典 + 上下文
│   ├── ui/               # 界面（主窗口、悬浮条、气泡…）
│   ├── audio/            # 音频采集
│   ├── hotkey/           # 全局快捷键
│   ├── output/           # 文字注入
│   └── tray/             # 系统托盘
├── prompts/              # 场景提示词模板
├── assets/               # 图标资源
├── packaging/            # 打包脚本（PyInstaller）
├── config.yaml.example   # 配置文件示例
├── requirements.txt
└── run.py                # 开发模式入口
```

---

## License

MIT
