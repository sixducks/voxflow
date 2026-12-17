# 🎙 VoxFlow

<p align="center">
  <b>全局语音输入 · 100% 本地 · 零 API Key · 任意应用直接说话</b><br>
  <sub>Press a hotkey → speak → text appears. Fully offline, nothing leaves your machine.</sub>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/platform-Windows%2010%2F11-blue?logo=windows" />
  <img src="https://img.shields.io/badge/python-3.10–3.12-blue?logo=python&logoColor=white" />
  <img src="https://img.shields.io/badge/ASR-SenseVoice--Small-orange" />
  <img src="https://img.shields.io/badge/offline-100%25-success" />
  <img src="https://img.shields.io/badge/license-MIT-green" />
</p>

---

<p align="center">
  <img src="assets/demo.png" width="860" alt="VoxFlow 界面截图" />
</p>

---

## 为什么用 VoxFlow？

大多数语音输入要么依赖云端（延迟高、隐私风险），要么只能在固定应用里用。VoxFlow 的目标是：**按下快捷键，在任何窗口说话，文字直接出现在光标处** —— 而且**全程本地、不联网、不需要任何 API Key**。

- **100% 本地离线**：SenseVoice-Small 在你的 GPU/CPU 上推理，音频不出本机，没有云、没有账号、没有 Key
- **快**：SenseVoice 非自回归解码，单句通常 < 0.5 s，自带标点与数字规整（ITN）
- **全局注入**：微信、Word、浏览器、IDE、终端……任意应用一视同仁
- **确定性后处理**：按 app 的标点策略 + 用户自维护的查找替换表 —— 结果可预期、零延迟、不会被 AI "改跑题"

---

## 核心功能

| 功能 | 说明 |
|------|------|
| **全局快捷键** | 在任意窗口直接语音输入，无需切换应用 |
| **三种触发模式** | PTT（按住）/ Toggle（单击切换）/ Hybrid（短按切换·长按按住） |
| **长句听写** | 超过 30 秒时，停录后会在音量较低处自动分段识别，合并成一条结果 |
| **取消和重贴** | 录音时按 Esc 放弃本次听写，空闲时按 Ctrl + Shift + F8 粘贴最近一条历史记录 |
| **本地 ASR** | SenseVoice-Small（FunASR）：中文准、速度快、自带标点；中英多语自动判别 |
| **按 app 标点策略** | 聊天去句号、代码保留 ASCII 标点、其余转中文标点 —— 确定性，无需 LLM |
| **查找替换** | 自维护的「错→对」表，转录后直接生效（专有名词、口头禅、固定缩写） |
| **悬浮录音按钮** | 桌面常驻按钮，支持自定义 PNG / GIF 动图 |
| **历史记录** | 每次转录记录原文与结果，随时复制重用 |
| **会议文件转写** | 导入 MP4 / M4A / MP3 / WAV，本地转写并区分说话人；试听后填写姓名，导出 TXT / SRT |

> 注：自本版起，VoxFlow 移除了云端 LLM 润色、场景提示词、词典自动学习与日报功能，全面转向「本地、确定、私密」。需要重度改写/摘要的用户可继续使用旧版。

### 会议文件转写

打开 **会议转写**，选择会议录音或视频。默认会自动估算说话人数；如果已知人数，也可以在导入前选择 2–6 人。处理完成后：

1. 点击每位说话人的 **试听**，确认其声音；
2. 把“说话人 1 / 2 / 3”改成真实姓名；
3. 复制全文，或导出带姓名和时间戳的 TXT / SRT。

会议音频和转写结果都在本机处理，不调用云端 API，也不消耗 Token。快捷键听写继续使用 SenseVoice；会议转写使用带时间戳的 Paraformer，并组合 FSMN-VAD、CT-Punc 和 CAM++ 区分说话人。首次使用需要联网下载约 2 GB 的会议模型，下载完成后可离线使用；一次会议处理结束后会释放会议模型，避免长期占用显存。媒体解码使用 FFmpeg，源码运行时可安装系统 FFmpeg，打包版会随 `imageio-ffmpeg` 一起分发。

---

## 系统要求

| 项目 | 要求 |
|------|------|
| 操作系统 | Windows 10 / 11（64 位） |
| Python | 3.10 – 3.12（funasr 部分依赖在 3.13/3.14 暂无预编译 wheel） |
| 显卡 | 推荐 NVIDIA GPU；无显卡可用 CPU（较慢） |
| 内存 | 8 GB 以上 |
| 网络 | 听写模型首次约 900 MB；首次使用会议转写另需约 2 GB，之后完全离线 |

---

## 快速开始

```bash
git clone https://github.com/Aivar216/voxflow.git
cd voxflow

python -m venv .venv
.venv\Scripts\activate

# 1) 先装 PyTorch（按你的 CUDA 驱动选 wheel；CPU 用户去掉 --index-url）
pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu126

# 2) 再装其余依赖
pip install -r requirements.txt

# 3) 复制配置（可选，首次运行会自动生成）
copy config.yaml.example config.yaml

# 4) 启动
python run.py
```

**默认快捷键：`F8`（Toggle 模式，单击开始 / 再次单击停止）**

可以用快捷键开始录音，再点悬浮按钮停止，也可以反过来用。由快捷键或悬浮按钮开始的听写会粘贴到开始时的窗口。由主窗口按钮开始的听写只复制到剪贴板。

- 录音中按 **Esc** 会丢弃本次音频，不识别、不写入历史。平时 Esc 仍由当前应用使用。
- 把光标放到目标输入框，按 **Ctrl + Shift + F8** 并松开，重新粘贴最近一条听写。重贴不会新增历史或计入听写次数。可以在「基础设置 → 粘贴上一条听写」修改或停用快捷键。
- 自动粘贴后，VoxFlow 会尝试恢复之前的剪贴板内容。如果你已经复制了新内容，就保留新内容。富文本格式可能不会保留。

> 建议用单个功能键（F8/F9 等）而非含 Alt 的组合：在浏览器里，含 Alt 的快捷键松开时会被 Chrome/Edge 当成"唤出菜单栏"，抢走网页输入框焦点，导致自动粘贴失败、光标消失。

**打包为 exe：** 双击 `packaging\build.bat`，输出在 `packaging\dist\VoxFlow\`。

---

## 配置说明

首次运行会在同目录生成 `config.yaml`，也可参考 [`config.yaml.example`](config.yaml.example)。

| 配置项 | 说明 |
|--------|------|
| `hotkey` | 录音快捷键，默认 `f8`；建议避免含 Alt 的组合 |
| `hotkey_mode` | `toggle` / `ptt` / `hybrid` |
| `repaste_hotkey` | 重贴最近一条听写，默认 `ctrl+shift+f8`，填 `""` 可停用 |
| `model_size` | `sensevoice-small`（当前唯一后端） |
| `device` | `cuda` / `cpu`（CUDA 加载失败自动降级 CPU） |
| `language` | `null` 自动判别 / `zh` / `en` |
| `output_mode` | `clipboard`（剪贴板粘贴）/ `keystrokes`（逐字按键） |

### 按 app 的标点策略

`voxflow/text/app_rules.yaml` 定义不同应用的确定性后处理（无 LLM）：

| 场景 | 匹配应用 | 效果 |
|------|----------|------|
| 聊天 | 微信、协作… | 中文标点，去掉句号 |
| 代码 / 编辑器 | VS Code、Claude、Studio… | 保留 ASCII 标点不转换 |
| 默认 | 其他所有应用 | ASCII 标点转中文标点 |

### 查找替换

设置 → **查找替换** → 「＋ 添加」填写 `错误/口述 → 替换为`。转录后对输出直接做字符串替换，适合专有名词、固定缩写（如 `沃克斯flow → VoxFlow`）。规则存于 `data/replacements.json`。

---

## 技术栈

| 组件 | 库 |
|------|----|
| 语音识别 | [FunASR · SenseVoice-Small](https://github.com/modelscope/FunASR)（PyTorch 后端） |
| 文本后处理 | 纯 Python（标点策略 + 查找替换，无外部服务） |
| GUI | CustomTkinter |
| 音频采集 | sounddevice |
| 全局快捷键 | Windows RegisterHotKey API（ctypes） |
| 打包 | PyInstaller |

---

## 目录结构

```
voxflow/
├── voxflow/              # 核心源码
│   ├── asr/              # 语音识别引擎（SenseVoice）
│   ├── text/             # 文本后处理（标点策略 + 查找替换）
│   ├── ui/               # 界面（主窗口、悬浮条、气泡…）
│   ├── audio/            # 音频采集
│   ├── hotkey/           # 全局快捷键
│   ├── output/           # 文字注入 + 窗口焦点/上下文
│   └── tray/             # 系统托盘
├── assets/               # 图标资源
├── packaging/            # 打包脚本（PyInstaller）
├── config.yaml.example   # 配置文件示例
├── requirements.txt
└── run.py                # 开发模式入口
```

---

## 常见问题

<details>
<summary><b>识别结果为空</b></summary>

- 检查麦克风是否选对（Windows 麦克风权限 / 输入设备）
- 录音太短（< 0.3 s）会被丢弃，正常说一句话再试

</details>

<details>
<summary><b>浏览器里自动粘贴失败 / 光标消失</b></summary>

- 把快捷键换成不含 Alt 的单键（如 F8）。含 Alt 的组合松开时会触发浏览器菜单栏，抢走网页输入框焦点

</details>

<details>
<summary><b>快捷键无响应</b></summary>

- 以管理员身份运行；或换一个不与其他软件冲突的键

</details>

<details>
<summary><b>首次启动长时间无反应</b></summary>

- 正在后台下载 SenseVoice 模型（~900 MB），耐心等待，不要关闭

</details>

<details>
<summary><b>没有 NVIDIA 显卡</b></summary>

- 设置 → 语音模型 → 计算设备改为 `cpu`，重启生效（CUDA 失败也会自动降级 CPU）

</details>

---

## License

MIT
