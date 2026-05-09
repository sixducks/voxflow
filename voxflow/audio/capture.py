from __future__ import annotations

import collections
import logging
import threading
from typing import Optional

import numpy as np

log = logging.getLogger(__name__)

# 环形缓冲区最大 60 秒
_MAX_SECONDS = 60


class AudioCapture:
    """
    使用 sounddevice 持续采集麦克风输入。
    - start_recording() / stop_recording() 控制录音区间
    - 采样率固定 16000 Hz mono（Whisper 原生格式，无需重采样）
    """

    def __init__(self, config) -> None:
        self._config = config
        self._sr = config.sample_rate
        self._buf: collections.deque[np.ndarray] = collections.deque(
            maxlen=int(self._sr * _MAX_SECONDS / 512)
        )
        self._recording = threading.Event()
        self._stream = None
        self._lock = threading.Lock()
        self._current_level: float = 0.0

    # ── 内部 ──────────────────────────────────────────────────────────────

    def _callback(self, indata: np.ndarray, frames: int, time, status) -> None:
        if status:
            log.warning("sounddevice 状态: %s", status)
        self._current_level = float(np.sqrt(np.mean(indata[:, 0] ** 2)))
        if self._recording.is_set():
            self._buf.append(indata[:, 0].copy())   # 只取第 0 通道

    # ── 公开 API ──────────────────────────────────────────────────────────

    def open(self) -> None:
        """打开音频流（可重复调用以重试）。"""
        import sounddevice as sd

        # 先清理可能残留的损坏流
        self.close()

        # 确定目标设备：配置项 > 系统默认 > 枚举第一个输入设备
        if self._config.input_device is not None:
            device = self._config.input_device
        else:
            try:
                sd.query_devices(kind='input')   # 验证默认输入设备是否可用
                device = None
            except Exception:
                # WDM-KS 等 API 可能没有"默认输入设备"，枚举后按优先级选设备
                all_devs = sd.query_devices()
                hostapis = sd.query_hostapis()

                # "microsoft" 过滤各语言版本的 Sound Mapper（中文"声音映射器"等）
                _SKIP_NAMES = ("microsoft sound mapper", "mapper", "primary", "microsoft")
                _API_PRIO   = {"Windows WASAPI": 0, "MME": 1,
                               "Windows DirectSound": 2, "Windows WDM-KS": 3}

                candidates = []
                for i, d in enumerate(all_devs):
                    api_name = hostapis[d['hostapi']]['name']
                    if d['max_input_channels'] <= 0:
                        continue
                    if api_name == 'ASIO':
                        continue
                    # 跳过虚拟映射器（捕获到的是近似静音）
                    if any(s in d['name'].lower() for s in _SKIP_NAMES):
                        continue
                    prio = _API_PRIO.get(api_name, 99)
                    candidates.append((prio, i, d['name'], api_name))

                # WASAPI > MME > DirectSound > WDM-KS
                candidates.sort(key=lambda x: x[0])

                if not candidates:
                    raise RuntimeError("未找到任何麦克风设备，请检查 Windows 麦克风权限")

                for _, candidate, dev_name, api_name in candidates:
                    try:
                        stream = sd.InputStream(
                            samplerate=self._sr,
                            channels=1,
                            dtype="float32",
                            blocksize=512,
                            device=candidate,
                            callback=self._callback,
                            latency="high",
                        )
                        stream.start()
                        self._stream = stream
                        log.info("音频流已打开 [%s Hz, 设备=%d: %s (%s), 延迟=high]",
                                 self._sr, candidate, dev_name, api_name)
                        return
                    except Exception as exc:
                        log.warning("设备 %d (%s) 打开失败: %s", candidate, dev_name, exc)
                raise RuntimeError("所有输入设备均无法打开，请检查 Windows 麦克风权限")

        last_exc: Exception | None = None
        # 先尝试低延迟，失败则退回高延迟（部分 Windows MME / WDM-KS 驱动不支持低延迟）
        for latency in ("low", "high"):
            try:
                stream = sd.InputStream(
                    samplerate=self._sr,
                    channels=1,
                    dtype="float32",
                    blocksize=512,
                    device=device,
                    callback=self._callback,
                    latency=latency,
                )
                stream.start()
                self._stream = stream   # 只有 start() 成功才赋值
                log.info("音频流已打开 [%s Hz, 设备=%s, 延迟=%s]",
                         self._sr, device if device is not None else "默认", latency)
                return
            except Exception as exc:
                log.warning("音频流打开失败 (latency=%s): %s", latency, exc)
                last_exc = exc

        raise RuntimeError(f"无法打开麦克风: {last_exc}")

    def close(self) -> None:
        if self._stream:
            self._stream.stop()
            self._stream.close()
            self._stream = None

    def start_recording(self) -> None:
        with self._lock:
            self._buf.clear()
            self._recording.set()
        log.debug("录音开始")

    def stop_recording(self) -> Optional[np.ndarray]:
        """
        停止录音，返回本次录音的 float32 numpy 数组（16kHz mono）。
        若未采集到有效音频则返回 None。
        """
        self._recording.clear()
        with self._lock:
            chunks = list(self._buf)
            self._buf.clear()

        if not chunks:
            log.debug("无音频数据")
            return None

        audio = np.concatenate(chunks).astype(np.float32)
        log.debug("录音停止，%.2f 秒，%d 采样", len(audio) / self._sr, len(audio))
        return audio

    def get_level(self) -> float:
        """返回最近一帧的 RMS 音量（0.0–1.0 浮点，始终更新）。"""
        return self._current_level

    @property
    def is_open(self) -> bool:
        """麦克风流是否已成功打开（不检查 active，避免瞬态误判）。"""
        return self._stream is not None

    @property
    def is_recording(self) -> bool:
        return self._recording.is_set()
