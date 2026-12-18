"""临时借用 Windows 剪贴板，恢复时不覆盖用户新复制的内容。"""
from __future__ import annotations

import logging
import threading
import time
from contextlib import contextmanager

import win32clipboard as clipboard

log = logging.getLogger(__name__)


class TemporaryClipboard:
    def __init__(self, hwnd: int) -> None:
        self._hwnd = hwnd
        self._lock = threading.Lock()
        self._pending = None

    @contextmanager
    def _open(self):
        deadline = time.monotonic() + 0.5
        while True:
            try:
                clipboard.OpenClipboard(self._hwnd)
                break
            except clipboard.error:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.01)
        try:
            yield
        finally:
            clipboard.CloseClipboard()

    @staticmethod
    def _snapshot():
        # 文件和截图没有普通文本时，也不要把它们还原成空字符串。
        for fmt in (clipboard.CF_HDROP, clipboard.CF_UNICODETEXT, clipboard.CF_DIB):
            if clipboard.IsClipboardFormatAvailable(fmt):
                if fmt == clipboard.CF_UNICODETEXT:
                    return fmt, clipboard.GetClipboardData(fmt)
                return fmt, clipboard.GetGlobalMemory(clipboard.GetClipboardDataHandle(fmt))
        if clipboard.CountClipboardFormats():
            raise RuntimeError("剪贴板格式无法安全恢复")
        return None

    @staticmethod
    def _write(value) -> None:
        clipboard.EmptyClipboard()
        if value is not None:
            fmt, data = value
            if fmt == clipboard.CF_UNICODETEXT:
                clipboard.SetClipboardText(data, fmt)
            else:
                clipboard.SetClipboardData(fmt, data)

    def put(self, text: str) -> int | None:
        """返回 Windows 完成写入后的版本号，期间被其他窗口覆盖则返回 None。"""
        with self._lock:
            with self._open():
                seq = clipboard.GetClipboardSequenceNumber()
                if self._pending and self._pending[0] == seq:
                    # 连续两次听写之间还没恢复，沿用第一次之前的内容。
                    original = self._pending[1]
                else:
                    original = self._snapshot()
                try:
                    self._write((clipboard.CF_UNICODETEXT, text))
                except Exception:
                    self._write(original)
                    raise

            # CloseClipboard 会补充兼容文本格式并递增版本号。先取最终版本，
            # 再核对所有者，避免把刚被其他窗口复制的内容当成自己的写入。
            seq = clipboard.GetClipboardSequenceNumber()
            try:
                owner = clipboard.GetClipboardOwner()
            except clipboard.error:  # 剪贴板没有所有者
                owner = None
            if owner != self._hwnd:
                self._pending = None
                return None
            self._pending = (seq, original)
            return seq

    def restore(self, seq: int) -> None:
        try:
            with self._lock, self._open():
                if not self._pending or self._pending[0] != seq:
                    return
                _, original = self._pending
                self._pending = None
                if seq == clipboard.GetClipboardSequenceNumber():
                    self._write(original)
        except Exception:
            log.warning("未能恢复原剪贴板", exc_info=True)
