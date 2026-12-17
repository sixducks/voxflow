from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import yaml

def _get_root() -> Path:
    """打包环境（PyInstaller）下用 exe 所在目录，开发环境用项目根目录。"""
    import sys
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).parent.parent

ROOT = _get_root()
CONFIG_PATH = ROOT / "config.yaml"


@dataclass
class VoxFlowConfig:
    # Hotkey
    hotkey: str = "f8"
    repaste_hotkey: str = "ctrl+shift+f8"
    hotkey_mode: str = "toggle"          # ptt / toggle / hybrid
    hybrid_threshold_ms: int = 500

    # ASR（SenseVoice-Small / FunASR）
    model_size: str = "sensevoice-small"
    device: str = "cuda"                 # cuda / cpu（CUDA 失败自动降级 CPU）
    language: Optional[str] = None       # None = 自动判别；zh / en

    # Output
    output_mode: str = "clipboard"       # clipboard / keystrokes

    # Audio
    sample_rate: int = 16000
    input_device: Optional[str] = None

    # UI — 录音悬浮条（波形 + 计时 + 场景名）
    overlay_enabled: bool = True

    # UI — 说话气泡（转录完成后在悬浮按钮旁弹出文字）
    speech_bubble_enabled: bool = True

    # UI — 悬浮录音按钮
    float_btn_enabled: bool = False
    float_btn_x: int = -1          # -1 = 使用默认位置（屏幕右侧）
    float_btn_y: int = -1
    float_btn_image: str = ""      # 当前激活的空闲图路径，空 = 内置设计
    float_btn_image_rec: str = ""  # 当前激活的录音图路径，空 = 自动生成（红圈叠加）
    # 预设列表，每项为 dict: {name, idle, rec}；旧版 str 列表由 load_config 自动迁移
    float_btn_images: list = field(default_factory=list)


def load_config() -> VoxFlowConfig:
    if not CONFIG_PATH.exists():
        cfg = VoxFlowConfig()
        save_config(cfg)
        return cfg

    with open(CONFIG_PATH, encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}

    cfg = VoxFlowConfig()
    for key, val in data.items():
        if hasattr(cfg, key):
            setattr(cfg, key, val)

    # 迁移：旧版 float_btn_images 为 str 列表 → dict 列表
    if cfg.float_btn_images and isinstance(cfg.float_btn_images[0], str):
        cfg.float_btn_images = [
            {"name": Path(p).name, "idle": p, "rec": ""}
            for p in cfg.float_btn_images
        ]

    return cfg


def save_config(cfg: VoxFlowConfig) -> None:
    import dataclasses
    data = dataclasses.asdict(cfg)
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        yaml.dump(data, f, allow_unicode=True, sort_keys=False)
