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
    hotkey: str = "ctrl+alt+space"
    hotkey_mode: str = "ptt"          # ptt / toggle / hybrid
    hybrid_threshold_ms: int = 500

    # ASR
    model_size: str = "large-v3-turbo"
    device: str = "cuda"
    compute_type: str = "int8_float16"
    language: Optional[str] = None
    beam_size: int = 1
    vad_filter: bool = True
    rms_threshold: float = 0.003

    # LLM — 当前激活配置（由 llm_active_profile 指向的 profile 写入）
    llm_enabled: bool = False
    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_api_key: str = ""
    llm_model: str = "llama-3.3-70b-versatile"
    llm_timeout_s: int = 10
    llm_max_context_tokens: int = 8192

    # LLM 多配置管理
    # 每条 profile 为 dict: {name, base_url, api_key, model}
    llm_profiles: list = field(default_factory=list)
    llm_active_profile: str = ""

    # LLM 分流：ASR 置信度阈值（avg_logprob，越接近 0 越置信）
    # 高于此值且词典无命中时跳过 LLM，-1.0 = 禁用分流
    asr_confidence_threshold: float = -0.15

    # Dictionary
    dictionary_learning: bool = True
    dictionary_min_freq: int = 2

    # Output
    output_mode: str = "clipboard"    # clipboard / keystrokes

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
    # 预设列表，每项为 dict: {name, idle, rec}
    # 向后兼容：旧版若为 str 列表，load_config 自动迁移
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

    # Auto-enable LLM if a key is present
    if cfg.llm_api_key and not cfg.llm_enabled:
        cfg.llm_enabled = True

    # 迁移：旧版无 profiles 时，将当前单条配置升级为第一个 profile
    if cfg.llm_api_key and not cfg.llm_profiles:
        cfg.llm_profiles = [{
            "name":     "默认",
            "base_url": cfg.llm_base_url,
            "api_key":  cfg.llm_api_key,
            "model":    cfg.llm_model,
        }]
        cfg.llm_active_profile = "默认"

    return cfg


def save_config(cfg: VoxFlowConfig) -> None:
    import dataclasses
    data = dataclasses.asdict(cfg)
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        yaml.dump(data, f, allow_unicode=True, sort_keys=False)
