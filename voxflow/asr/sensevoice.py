from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Optional

import numpy as np

from .common import _PREWARM_SILENCE, preprocess_audio

log = logging.getLogger(__name__)


class SenseVoiceEngine:
    """
    SenseVoice-Small（FunASR / PyTorch 后端）封装。

    接口：transcribe / ready / is_ready / last_logprob。本类只输出模型原文
    （剥离 <|zh|><|NEUTRAL|> 等富文本标签后）；标点规整、查找替换、按 app
    策略等后处理统一交给 voxflow.text.postprocess。last_logprob 固定为 -1.0
    （占位：非自回归解码无对数概率，当前无消费方）。
    """

    # SenseVoice 支持的语种标签；config.language=None 时用 auto 自动判别
    _LANG_MAP = {None: "auto", "": "auto", "zh": "zh", "en": "en"}

    def __init__(self, config) -> None:
        self._config = config
        self._model = None
        self.ready = threading.Event()
        self._lock = threading.Lock()
        self.last_logprob: float = -1.0   # SenseVoice 无对数概率，固定哨兵值
        t = threading.Thread(target=self._load_and_prewarm, daemon=True,
                             name="asr-loader-sensevoice")
        t.start()

    # ── 内部 ──────────────────────────────────────────────────────────────

    @staticmethod
    def _resolve_model_path(model_size: str) -> str:
        """
        优先使用程序目录下的 models/<model_size>/ 本地文件夹（离线分发）；
        否则回退到 ModelScope 模型 ID，由 FunASR 自动下载。
        """
        import sys
        if getattr(sys, "frozen", False):
            app_root = Path(sys.executable).parent
        else:
            app_root = Path(__file__).parent.parent.parent   # 项目根目录

        local_dir = app_root / "models" / model_size
        if local_dir.is_dir() and any(local_dir.iterdir()):
            log.info("使用本地 SenseVoice 模型: %s", local_dir)
            return str(local_dir)

        log.info("本地 SenseVoice 模型未找到，将从 ModelScope 下载")
        return "iic/SenseVoiceSmall"

    def _device_str(self, device: str) -> str:
        """config.device（cuda/cpu）→ FunASR 设备串（cuda:0/cpu）。"""
        return "cuda:0" if device == "cuda" else "cpu"

    def _load_and_prewarm(self) -> None:
        try:
            from funasr import AutoModel
        except ImportError:
            log.error(
                "未安装 FunASR，无法使用 SenseVoice。请执行："
                "pip install funasr torchaudio"
            )
            self.ready.set()   # 仍然 set，避免 main loop 永久阻塞
            return

        device = self._config.device

        # 若配置 CUDA 但加载/预热失败，自动降级到 CPU
        fallback_tried = False
        while True:
            try:
                model_path = self._resolve_model_path(self._config.model_size)
                is_local = Path(model_path).is_dir()
                log.info("加载 SenseVoice 模型 %s [%s]…", model_path, device)

                self._model = AutoModel(
                    model=model_path,
                    device=self._device_str(device),
                    disable_update=True,       # 跳过 ModelScope 版本检查，加速启动 / 离线可用
                    trust_remote_code=is_local,  # 本地目录需信任其中的 model.py
                )

                # 预热：触发 kernel 编译/权重搬运，消除首次转录延迟
                log.info("预热 SenseVoice 模型中…")
                self._model.generate(
                    input=_PREWARM_SILENCE, cache={},
                    language="auto", use_itn=True,
                )

                log.info("SenseVoice 模型就绪 ✓ [%s]", device)
                self.ready.set()
                return

            except Exception as exc:
                if not fallback_tried and device != "cpu":
                    log.warning("SenseVoice CUDA 加载失败（%s），自动降级到 CPU", exc)
                    self._model = None
                    device = "cpu"
                    fallback_tried = True
                else:
                    log.exception("SenseVoice 模型加载失败")
                    self.ready.set()   # 仍然 set，避免 main loop 永久阻塞
                    return

    # ── 公开 API ──────────────────────────────────────────────────────────

    def transcribe(self, audio: np.ndarray) -> str:
        """将 16kHz mono float32 numpy 数组转录为文字。模型未就绪则阻塞等待。"""
        if not self.ready.is_set():
            log.debug("等待 SenseVoice 模型加载…")
            self.ready.wait()

        if self._model is None:
            log.error("SenseVoice 模型未加载，无法转录")
            return ""

        audio = preprocess_audio(audio)
        if audio is None:
            return ""

        language = self._LANG_MAP.get(self._config.language, "auto")

        with self._lock:
            res = self._model.generate(
                input=audio, cache={},
                language=language,
                use_itn=True,            # 启用逆文本正则化（输出数字/标点）
            )

        if not res:
            log.debug("SenseVoice 返回空结果")
            return ""

        # SenseVoice 原始输出含 <|zh|><|NEUTRAL|><|Speech|> 等富文本标签，
        # 用官方后处理剥离标签，再套用统一的中文标点/幻觉字符归一化。
        raw = res[0].get("text", "")
        try:
            from funasr.utils.postprocess_utils import rich_transcription_postprocess
            raw = rich_transcription_postprocess(raw)
        except Exception:
            # 后处理不可用时退化为手动去除 <|...|> 标签
            import re
            raw = re.sub(r"<\|[^|]*\|>", "", raw)

        text = raw.strip()
        self.last_logprob = -1.0   # 无置信度信号（占位，无消费方）
        log.debug("SenseVoice 转录结果: %r", text)
        return text

    @property
    def is_ready(self) -> bool:
        return self.ready.is_set() and self._model is not None
