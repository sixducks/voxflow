from __future__ import annotations

import logging
from typing import Optional

import numpy as np

log = logging.getLogger(__name__)

_PREWARM_SILENCE = np.zeros(8000, dtype=np.float32)  # 0.5s 静音，用于预热


def preprocess_audio(audio: np.ndarray) -> Optional[np.ndarray]:
    """
    转录前的音频预处理：
      1. 静音保护：峰值极低（真正空白）才跳过，不用 RMS 阈值以兼容低增益麦克风；
      2. 增益归一化：归一化到目标峰值 0.3，补偿麦克风增益差异。

    返回处理后的音频；若判定为静音则返回 None（调用方应据此跳过转录）。
    """
    peak = float(np.max(np.abs(audio)))
    if peak < 0.001:
        log.debug("峰值=%.5f，视为静音，跳过转录", peak)
        return None
    # 最大 50x，避免噪声过度放大
    gain = min(0.3 / peak, 50.0)
    if gain > 1.5:
        log.debug("音频增益补偿 %.1fx（峰值 %.4f→%.4f）", gain, peak, peak * gain)
    return (audio * gain).clip(-1.0, 1.0)
