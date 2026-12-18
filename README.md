# VoxFlow

在 Windows 上按 <kbd>F8</kbd> 开始录音，再按一次，VoxFlow 会把识别出的文字粘贴到刚才的输入框。也可以导入会议录音，区分说话人，导出带时间戳的逐字稿或字幕。

语音识别在本机运行，无需 API Key。第一次使用时需要联网下载模型。听写模型约 900 MB，首次使用会议转写时另需下载约 2 GB。

[新电脑首次安装](#新电脑首次安装) · [日常更新](#日常更新) · [听写](#听写) · [会议转写](#会议转写) · [换电脑迁移数据](#换电脑迁移数据) · [常见问题](#常见问题)

![VoxFlow 历史记录，展示听写原文、输出结果和复制按钮，内容为示例](assets/demo.png)

## 新电脑首次安装

**在 64 位 Windows 10 或 11 上，下载源码后双击 [VoxFlow.bat](VoxFlow.bat) 即可。** 首次安装需要联网，不必提前装 Python，也不用手动选择 PyTorch 版本。

安装 [Git for Windows](https://git-scm.com/install/windows)，在想存放项目的目录打开 PowerShell，运行下面的命令。

```powershell
git clone https://github.com/sixducks/voxflow.git
```

打开下载好的 `voxflow` 文件夹，双击 `VoxFlow.bat`。安装窗口会显示进度，完成前请不要关闭。显卡版的下载量较大，可能需要几分钟。

主窗口打开后，VoxFlow 会从 ModelScope 下载听写模型。等左上角显示「就绪」，打开记事本，按一次 <kbd>F8</kbd>，说一句「明天下午三点开会」，再按一次 <kbd>F8</kbd>。文字出现在记事本里就可以用了。

如果已经拿到打包好的 Windows 版，复制完整的 `VoxFlow` 目录，保留与 `VoxFlow.exe` 同级的 `_internal` 文件夹，双击 `VoxFlow.exe` 即可。打包版自带运行环境，模型仍在首次使用时下载。

### 第一次启动时会做什么

- 优先复用项目现有的 `.venv`。需要新建时，先找本机可用的 64 位 Python 3.11 或 3.12。找不到就下载 [Astral 提供的便携版 Python](https://github.com/astral-sh/python-build-standalone/releases/tag/20261215)，核对 SHA-256 后解压到项目内的 `.voxflow-runtime`。不会修改系统 PATH。
- 首次安装 PyTorch 时会检测 NVIDIA 显卡和驱动，选择适用的 CUDA 版本。没有兼容显卡或显卡版安装失败时会尝试 CPU 版。已有的 PyTorch 和 TorchAudio 会保留。
- 自动安装 [项目依赖](requirements.txt)，验证语音识别和桌面组件。如果尚无 `config.yaml`，会按检测结果生成初始配置。以后启动时先在本地检查环境，没有变化就直接启动。

如果只想用 CPU，可以在**第一次启动前**进入项目根目录，运行 `.\VoxFlow.bat --cpu`。已有的显卡版环境可以直接在「语音模型 → 计算设备」中选择 `cpu`，从系统托盘退出后重新启动。

<details>
<summary>手动安装（需要指定 Python 或 PyTorch 版本时使用）</summary>

### 1. 准备 Python

安装 [64 位 Python 3.11](https://www.python.org/downloads/windows/)。如果使用 [Python 安装管理器](https://docs.python.org/3/using/windows.html)，可以先运行 `py install 3.11`。

在已经下载的项目根目录打开 PowerShell。

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
```

如果系统找不到 `py`，先用 `python --version` 确认当前版本是 3.11，再用 `python -m venv .venv` 创建虚拟环境。后面的命令直接使用项目里的 Python，无需手动激活虚拟环境。

### 2. 选择 CPU 或 NVIDIA 显卡

下面两组命令**只运行一组**。先安装配套的 PyTorch 和 TorchAudio，再安装 [FunASR](https://github.com/modelscope/FunASR) 等项目依赖。

没有 NVIDIA 显卡，或想先试用时，选 **CPU 版**。

```powershell
.\.venv\Scripts\python.exe -m pip install torch==2.11.0 torchaudio==2.11.0 --index-url https://download.pytorch.org/whl/cpu
```

要用 **NVIDIA 显卡加速**，下面以 CUDA 12.6 为例。如果显卡和驱动需要其他版本，可参考 [PyTorch 官方安装命令](https://pytorch.org/get-started/previous-versions/)。

```powershell
.\.venv\Scripts\python.exe -m pip install torch==2.11.0 torchaudio==2.11.0 --index-url https://download.pytorch.org/whl/cu126
```

### 3. 安装其余依赖并启动

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py
```

首次启动会自动生成 `config.yaml`，并从 ModelScope 下载 SenseVoice-Small。如果安装的是 CPU 版，在「语音模型 → 计算设备」里选择 `cpu`，从系统托盘退出后重新启动。

</details>

## 日常更新

关闭主窗口后程序仍在系统托盘运行。更新前请右键点击托盘图标，选择「退出」，然后在项目根目录打开 PowerShell。

```powershell
git pull --ff-only
.\VoxFlow.bat
```

`git pull` 只更新源码。启动时会检查依赖清单和本地环境，自动补齐缺少的依赖。原有配置和模型缓存可以继续使用。

打包版用户请先备份个人数据，再换用新版的完整程序目录。更新源码不会重新生成 `VoxFlow.exe`。

## 听写

| 想做什么 | 默认操作 |
| --- | --- |
| 开始或结束听写 | 按一次 <kbd>F8</kbd> 开始，再按一次结束 |
| 放弃本次录音 | 录音时按 <kbd>Esc</kbd>，这段音频不会转写，也不会写入历史 |
| 重新粘贴上一句 | 把光标放到目标位置，按 <kbd>Ctrl</kbd> + <kbd>Shift</kbd> + <kbd>F8</kbd> 并松开 |
| 用鼠标录音 | 在「基础设置」打开「悬浮录音按钮」，可以和快捷键交替使用 |
| 只复制文字 | 在 VoxFlow 主窗口点击「开始录音」，结束后自行粘贴 |

「基础设置」可以修改快捷键，也可以选择单击切换（`toggle`）、按住录音（`ptt`），或短按切换、长按录音（`hybrid`）。超过 30 秒的录音会在停录后按音量较低的位置分段识别，合并成一条结果。

「历史记录」保留最近 200 条听写，可以按内容或应用名搜索。自动粘贴后，VoxFlow 会尝试恢复原剪贴板。如果你已经复制了新内容，就保留新内容。部分富文本格式可能无法恢复。

### 专有名词和标点

在「查找替换」中点「＋ 添加」，例如把 `沃克斯 flow` 替换为 `VoxFlow`。规则会用于之后的听写，不会修改历史记录。

微信等聊天应用默认去掉中文句号，代码编辑器保留原始标点，其他应用会将常见英文标点转成中文标点。应用匹配规则见 [app_rules.yaml](voxflow/text/app_rules.yaml)，其余设置见 [config.yaml.example](config.yaml.example)。

## 会议转写

1. 打开「会议转写」，选择录音或视频。默认自动判断人数，已知人数时可在导入前选择 2 到 6 人。
2. 处理完成后，逐个点击「试听」，确认声音并填写姓名。姓名会自动保存。
3. 点击「复制全文」，或选择「导出」保存为 TXT 逐字稿或 SRT 字幕。

支持 MP4、M4A、MP3、WAV、FLAC、AAC、MOV、MKV 和 WebM。会议转写使用 Paraformer、FSMN-VAD、CT-Punc 和 CAM++。安装项目依赖时会一并安装提供 FFmpeg 的 `imageio-ffmpeg`，通常无需单独配置 FFmpeg。

![VoxFlow 会议转写，展示两位说话人、试听按钮和带时间戳的示例逐字稿](assets/meeting.png)

## 换电脑迁移数据

如果想沿用旧电脑的设置，在两台电脑上都退出 VoxFlow，先备份目标目录，再按需复制以下文件。表中路径以源码运行的项目根目录为准。

| 内容 | 文件或目录 |
| --- | --- |
| 录音快捷键、触发模式、设备等设置 | `config.yaml` |
| 自定义查找替换规则 | `data/replacements.json` |
| 听写历史、每日统计 | `data/history.json`、`data/stats/` |
| 会议逐字稿、说话人姓名和本地音频副本 | `data/meetings/` |

配置、历史、统计和会议文件不会通过 Git 自动同步。`data/replacements.json` 是仓库跟踪的文件，修改后会出现在 `git status` 里。提交代码前请确认其中没有私人词条。

迁移源码版时不用复制 `.venv` 或 `.voxflow-runtime`，启动脚本会在新电脑上准备环境。如果用过自定义悬浮按钮图片，也要把原图带过去，路径变化后在「基础设置」重新选择。会议原始录音或视频请另行备份。

## 常见问题

**双击启动后没有看到窗口**

先看系统托盘。安装中断后，检查网络和磁盘空间，再双击 `VoxFlow.bat` 重试。也可以用 [VoxFlow_debug.bat](VoxFlow_debug.bat) 查看详细报错。若电脑限制 PowerShell 脚本运行，可以按上面的手动安装步骤直接启动 `run.py`。

**提示缺少 MSVCP140.dll 或 Visual C++ 运行库**

部分新装的 Windows 系统需要安装 [Microsoft Visual C++ 运行库（x64）](https://learn.microsoft.com/zh-cn/cpp/windows/latest-supported-vc-redist?view=msvc-170)。安装后重新双击 `VoxFlow.bat`。启动脚本不会自动修改系统运行库。

**有录音提示，但没看到文字**

确认 Windows 已允许桌面应用使用麦克风。短于 0.3 秒的录音会被跳过。若「历史记录」里已有文字，点回输入框后用重贴快捷键。浏览器里可以优先使用 F8、F9 等单键，避免含 Alt 的组合键激活菜单栏。

**怎么确认显卡能用**

在项目根目录运行下面的命令。`True` 表示当前环境的 PyTorch 可以使用 CUDA。若返回 `False`，检查显卡驱动和安装的 PyTorch 版本，或在「语音模型」里选择 `cpu` 后重启。

```powershell
.\.venv\Scripts\python.exe -c "import torch; print(torch.cuda.is_available())"
```

## 测试与打包

运行自动化测试。

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py"
```

在安装好依赖的 Windows 电脑上双击 [packaging/build.bat](packaging/build.bat)。成功后，完整程序目录位于 `packaging\dist\VoxFlow\`。分发时请保留整个目录。模型权重不包含在构建产物内。

## 许可协议

MIT
