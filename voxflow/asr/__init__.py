"""ASR 引擎：SenseVoice-Small（FunASR / PyTorch 后端）。

引擎暴露 transcribe / ready / is_ready / last_logprob 接口，main 通过
create_asr_engine 取得实例。文字后处理（标点、查找替换、按 app 策略）
不在此层，统一由 voxflow.text.postprocess 负责。
"""
from __future__ import annotations


def create_asr_engine(config):
    from .sensevoice import SenseVoiceEngine
    return SenseVoiceEngine(config)
