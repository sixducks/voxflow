"""ASR 引擎：SenseVoice-Small（FunASR / PyTorch 后端）。

听写引擎只返回识别原文。标点与查找替换由文本后处理模块负责。
"""
from __future__ import annotations


def create_asr_engine(config):
    from .sensevoice import SenseVoiceEngine
    return SenseVoiceEngine(config)
