from __future__ import annotations

import logging
import re
import threading
from pathlib import Path
from typing import Optional

import numpy as np

# ASCII → 中文标点映射（仅在中文语境下使用的符号）
_PUNCT_MAP = str.maketrans({
    ",":  "，",
    "?":  "？",
    "!":  "！",
    ":":  "：",
    ";":  "；",
    "(":  "（",
    ")":  "）",
})
# 句号单独处理：不替换数字之间的小数点（如 3.14）
_DOT_RE = re.compile(r"(?<!\d)\.(?!\d)")

# Whisper 幻觉字符过滤：模型在低置信度或静音边界时会输出这些特殊符号
# □■▪▫▬▭▮▯ 方块类、♪♫♬♩ 音符类、U+FFFD 替换字符、U+200B 零宽空格等
_HALLUCINATION_CHARS = re.compile(
    r"[�"           # Unicode 替换字符 □
    r"■-◿"     # 几何形状块（□■◆◇○●等）
    r"♠-♯"     # 音乐符号及花色（♪♫♬♩♠♣♥♦）
    r"​‌‍﻿"  # 零宽空格、零宽连接符、BOM
    r"]+"
)

log = logging.getLogger(__name__)

_PREWARM_SILENCE = np.zeros(8000, dtype=np.float32)  # 0.5s 静音，用于预热


def _normalize_zh_punct(text: str) -> str:
    """将 ASR 输出中的 ASCII 标点替换为对应的中文标点，并过滤 Whisper 幻觉字符。"""
    text = _HALLUCINATION_CHARS.sub("", text)
    text = text.translate(_PUNCT_MAP)
    text = _DOT_RE.sub("。", text)
    return text


class ASREngine:
    """faster-whisper 封装。启动后台线程加载模型并预热，消除首次使用卡顿。"""

    def __init__(self, config) -> None:
        self._config = config
        self._model = None
        self.ready = threading.Event()
        self._lock = threading.Lock()
        self.last_logprob: float = -1.0   # 最近一次转录的平均对数概率（越接近 0 越置信）
        t = threading.Thread(target=self._load_and_prewarm, daemon=True, name="asr-loader")
        t.start()

    # ── 内部 ──────────────────────────────────────────────────────────────

    @staticmethod
    def _resolve_model_path(model_size: str) -> str:
        """
        优先使用程序目录下的 models/<model_size>/ 本地文件夹（离线分发）；
        若不存在则回退到模型名称，由 faster-whisper 自动下载。
        """
        import sys
        if getattr(sys, "frozen", False):
            app_root = Path(sys.executable).parent
        else:
            app_root = Path(__file__).parent.parent.parent   # 项目根目录

        local_dir = app_root / "models" / model_size
        if local_dir.is_dir() and any(local_dir.iterdir()):
            log.info("使用本地模型: %s", local_dir)
            return str(local_dir)

        log.info("本地模型未找到，将从网络下载: %s", model_size)
        return model_size

    def _load_and_prewarm(self) -> None:
        from faster_whisper import WhisperModel

        device       = self._config.device
        compute_type = self._config.compute_type

        # 若配置 CUDA 但加载/预热失败，自动降级到 CPU
        fallback_tried = False
        while True:
            try:
                model_path = self._resolve_model_path(self._config.model_size)
                log.info("加载模型 %s [%s/%s]…", self._config.model_size,
                         device, compute_type)

                self._model = WhisperModel(
                    model_path,
                    device=device,
                    compute_type=compute_type,
                    local_files_only=Path(model_path).is_dir(),
                )

                # 预热：触发 CUDA kernel 编译，消除首次转录延迟
                log.info("预热模型中…")
                list(self._model.transcribe(_PREWARM_SILENCE, language="zh")[0])

                log.info("模型就绪 ✓ [%s/%s]", device, compute_type)
                self.ready.set()
                return

            except Exception as exc:
                if not fallback_tried and device != "cpu":
                    log.warning(
                        "CUDA 加载失败（%s），自动降级到 CPU", exc
                    )
                    self._model = None
                    device       = "cpu"
                    compute_type = "int8"
                    fallback_tried = True
                else:
                    log.exception("模型加载失败")
                    self.ready.set()   # 仍然 set，避免 main loop 永久阻塞
                    return

    def _build_initial_prompt(self) -> str:
        """
        构建 initial_prompt：
        1. 使用口语化风格前缀，让 Whisper 偏向输出日常口语词汇，减少文言/书面词替换；
        2. 追加词典中的高频正确词汇，辅助专有名词识别。

        注意：initial_prompt 被 Whisper 当作"前一句的转录结果"来条件化当前解码，
        口语化措辞能有效抑制输出文绉绉的替换词（如"予以"/"系"/"该"等）。
        """
        # 口语化前缀：用对话体代替正式体，引导 Whisper 输出自然口语
        base = "好的，我说一下，这个事情是这样的，"
        try:
            dict_path = Path(__file__).parent.parent.parent / "data" / "dictionary.json"
            if dict_path.exists():
                import json
                data = json.loads(dict_path.read_text(encoding="utf-8"))
                entries = data.get("entries", [])
                if entries:
                    terms = "、".join(e["correct"] for e in entries[:40])
                    base += f"常用词：{terms}，"
        except Exception:
            pass
        return base

    # ── 公开 API ──────────────────────────────────────────────────────────

    def transcribe(self, audio: np.ndarray) -> str:
        """
        将 16kHz mono float32 numpy 数组转录为文字。
        若模型未就绪则阻塞等待。
        """
        if not self.ready.is_set():
            log.debug("等待模型加载…")
            self.ready.wait()

        if self._model is None:
            log.error("模型未加载，无法转录")
            return ""

        # 静音保护：峰值极低（真正空白）才跳过，不用 RMS 阈值以兼容低增益麦克风
        peak = float(np.max(np.abs(audio)))
        if peak < 0.001:
            log.debug("峰值=%.5f，视为静音，跳过转录", peak)
            return ""

        # 归一化到目标峰值 0.3，补偿麦克风增益差异（最大 50x，避免噪声过度放大）
        gain = min(0.3 / peak, 50.0)
        if gain > 1.5:
            log.debug("音频增益补偿 %.1fx（峰值 %.4f→%.4f）", gain, peak, peak * gain)
        audio = (audio * gain).clip(-1.0, 1.0)

        initial_prompt = self._build_initial_prompt()

        # 仅当 vad_filter 启用时才传入 vad_parameters，避免版本兼容问题
        extra_kwargs: dict = {}
        if self._config.vad_filter:
            extra_kwargs["vad_parameters"] = {"speech_pad_ms": 600}

        with self._lock:
            gen, _ = self._model.transcribe(
                audio,
                language=self._config.language,          # None = 自动识别
                beam_size=self._config.beam_size,
                temperature=0,                           # 关闭随机采样，消除随机幻觉词
                condition_on_previous_text=False,        # 不用上段解码结果接龙，避免文言/书面词污染
                vad_filter=self._config.vad_filter,
                initial_prompt=initial_prompt,
                **extra_kwargs,
            )
            segs = list(gen)   # 必须先收集，才能同时读 text 和 logprob
            text = "".join(s.text for s in segs).strip()
            self.last_logprob = (
                sum(s.avg_logprob for s in segs) / len(segs) if segs else -1.0
            )

        text = _normalize_zh_punct(text)
        log.debug("转录结果: %r", text)
        return text

    @property
    def is_ready(self) -> bool:
        return self.ready.is_set() and self._model is not None
