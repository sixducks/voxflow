"""VoxFlow 的 Windows 启动检查。安装前只能使用标准库。"""
from __future__ import annotations

import ctypes
import hashlib
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import sysconfig

ROOT = Path(__file__).resolve().parents[1]
VENV = ROOT / ".venv"
REQUIREMENTS = ROOT / "requirements.txt"
READY = VENV / ".voxflow-ready"
TORCH_VERSION = "2.11.0"


def environment_key() -> str:
    """正常启动只检查本地文件，不启动 pip 或加载模型。"""
    digest = hashlib.sha256(REQUIREMENTS.read_bytes())
    digest.update(Path(__file__).read_bytes())
    digest.update(sys.version.encode())
    # 卸载、安装或更换依赖后重新核对。排除运行时创建的字节码缓存。
    packages = Path(sysconfig.get_path("purelib"))
    for name in sorted(os.listdir(packages)):
        if name != "__pycache__":
            digest.update(name.encode("utf-8") + b"\0")
    return digest.hexdigest()


def ready() -> bool:
    try:
        return READY.read_text(encoding="ascii") == environment_key()
    except (OSError, UnicodeError):
        return False


def select_wheel(driver: int, capability: int) -> str:
    """按驱动支持的 CUDA 版本和首张显卡的计算能力选择 PyTorch。"""
    if capability >= 100:
        return "cu128" if driver >= 12080 else "cpu"
    if capability >= 75 and driver >= 12060:
        return "cu126"
    return "cpu"


def detect_wheel() -> str:
    try:
        cuda = ctypes.WinDLL("nvcuda.dll", winmode=0x00000800)  # 仅从 System32 加载
        driver, device, major, minor = (ctypes.c_int() for _ in range(4))
        if (cuda.cuInit(0) or cuda.cuDriverGetVersion(ctypes.byref(driver))
                or cuda.cuDeviceGet(ctypes.byref(device), 0)
                or cuda.cuDeviceComputeCapability(ctypes.byref(major), ctypes.byref(minor), device)):
            return "cpu"
        return select_wheel(driver.value, 10 * major.value + minor.value)
    except (AttributeError, OSError):
        return "cpu"


def python(*args: str, **kwargs) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-I", "-X", "utf8", *args], cwd=ROOT, **kwargs)


def install(*args: str) -> None:
    env = os.environ.copy()
    # 不继承用户为其他项目指定的 pip 安装目录。
    for name in ("PIP_TARGET", "PIP_PREFIX", "PIP_ROOT", "PIP_USER"):
        env.pop(name, None)
    python("-m", "pip", "--disable-pip-version-check", "--no-input", "--require-virtualenv",
           "install", "--timeout", "90", *args, check=True, env=env)


def install_torch(wheel: str) -> None:
    label = "CPU" if wheel == "cpu" else "NVIDIA 显卡"
    print(f"正在安装 {label} 版 PyTorch 和 TorchAudio，下载可能需要几分钟。", flush=True)
    version = f"{TORCH_VERSION}+{wheel}"
    install(f"torch=={version}", f"torchaudio=={version}",
            "--index-url", f"https://download.pytorch.org/whl/{wheel}")


def torch_device() -> str | None:
    # 用独立进程验证，退出后 Windows 才会释放安装目录中的 DLL。
    result = python("-c", """
import torch, torchaudio
if torch.cuda.is_available():
    torch.zeros(1, device='cuda').item()
    print('cuda')
else:
    print('cpu')
""", stdout=subprocess.PIPE, text=True)
    if result.returncode == 0 and result.stdout.strip() in {"cpu", "cuda"}:
        return result.stdout.strip()
    return None


def prepare(cpu_only: bool) -> None:
    if ready():
        return
    READY.unlink(missing_ok=True)
    if importlib.util.find_spec("pip") is None:
        python("-m", "ensurepip", "--upgrade", check=True)

    wheel = None
    if not all(importlib.util.find_spec(name) for name in ("torch", "torchaudio")):
        wheel = "cpu" if cpu_only else detect_wheel()
        try:
            install_torch(wheel)
        except subprocess.CalledProcessError:
            if wheel == "cpu":
                raise
            print("显卡版安装失败，正在尝试 CPU 版。", flush=True)
            wheel = "cpu"
            install_torch(wheel)

    print("正在检查并补齐 VoxFlow 的依赖。", flush=True)
    install("-r", str(REQUIREMENTS))
    device = torch_device()
    if not device and wheel in ("cu126", "cu128"):
        print("显卡版未通过运行检查，正在切换到 CPU 版。", flush=True)
        install_torch("cpu")
        device = torch_device()
    if not device:
        raise RuntimeError("PyTorch 无法运行，请按 README 检查 Python 和运行库。")
    print("正在验证语音识别和桌面组件。", flush=True)
    # FunASR 在没有系统 FFmpeg 时会打印 Linux 安装提示，VoxFlow 使用随包附带的版本。
    python("-c", "import tkinter, sounddevice, win32gui, customtkinter, pystray, "
           "psutil, keyboard, pyperclip, yaml, imageio_ffmpeg, numpy; from funasr import AutoModel",
           stdout=subprocess.DEVNULL, check=True)
    sys.path.insert(0, str(ROOT))
    from voxflow.config import CONFIG_PATH, VoxFlowConfig, save_config

    if not CONFIG_PATH.exists():
        save_config(VoxFlowConfig(device=device))
    READY.write_text(environment_key(), encoding="ascii")
    print("环境已就绪。首次启动会下载听写模型，约 900 MB。", flush=True)


def main() -> int:
    if Path(sys.prefix).resolve() != VENV.resolve() or sys.prefix == sys.base_prefix:
        print("请双击 VoxFlow.bat，程序只会在项目的 .venv 中安装依赖。", file=sys.stderr)
        return 1
    if "--check" in sys.argv:
        return 0 if ready() else 1
    try:
        prepare("--cpu" in sys.argv)
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"安装失败，请检查网络和磁盘空间。\n{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
