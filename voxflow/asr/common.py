from __future__ import annotations

import logging
from collections.abc import Iterator
from typing import Optional

import numpy as np

log = logging.getLogger(__name__)

_PREWARM_SILENCE = np.zeros(8000, dtype=np.float32)  # 0.5s 静音，用于预热


def split_recording(audio: np.ndarray, sample_rate: int) -> Iterator[np.ndarray]:
    """最多 30 秒一段，在末尾 5 秒中找最安静的 160 毫秒，从中间切开。"""
    start = 0
    limit = 30 * sample_rate
    frame = max(1, sample_rate // 50)  # 约 20 ms
    while len(audio) - start > limit:
        # 即使刚超过 30 秒，也给最后一段至少留出 2 秒。
        end = min(start + limit, len(audio) - 2 * sample_rate)
        begin = end - 250 * frame
        frames = audio[begin:end].reshape(-1, frame)
        power = np.mean(frames * frames, axis=1)
        quiet = int(np.argmin(np.convolve(power, np.ones(8), mode="valid")))
        cut = begin + (quiet + 4) * frame
        yield audio[start:cut]
        start = cut
    yield audio[start:]


def transcribe_recording(engine, audio: np.ndarray, sample_rate: int) -> str:
    """同一条听写只输出一次。各段原文合并后再统一处理标点和替换规则。"""
    parts: list[str] = []
    for segment in split_recording(audio, sample_rate):
        text = (engine.transcribe(segment) or "").strip()
        if not text:
            continue
        if parts and parts[-1][-1].isascii() and text[0].isascii() and text[0].isalnum():
            parts.append(" ")
        parts.append(text)
    return "".join(parts)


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
