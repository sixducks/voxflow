from __future__ import annotations

import logging
from dataclasses import dataclass

import psutil
import win32gui
import win32process

from ..windows import get_gui_thread_info

log = logging.getLogger(__name__)


@dataclass
class AppContext:
    app_name: str
    hwnd: int = 0
    focused_child_hwnd: int = 0  # 用于恢复浏览器等应用内的输入焦点


def _read_context(hwnd: int) -> AppContext:
    if not hwnd:
        return AppContext("unknown")
    _, pid = win32process.GetWindowThreadProcessId(hwnd)
    name = psutil.Process(pid).name().lower().removesuffix(".exe")
    info = get_gui_thread_info(hwnd)
    return AppContext(name, hwnd, (info.hwndFocus or 0) if info else 0)


def get_context_for_hwnd(hwnd: int) -> AppContext:
    """界面按钮触发时，保留此前记录的外部窗口。"""
    try:
        return _read_context(hwnd)
    except Exception as exc:
        log.debug("读取目标窗口失败: %s", exc)
        return AppContext("unknown", hwnd)


def get_active_context() -> AppContext:
    """快捷键触发时读取当前窗口。无法确定目标时跳过自动粘贴。"""
    try:
        return _read_context(win32gui.GetForegroundWindow())
    except Exception as exc:
        log.debug("获取前台窗口失败: %s", exc)
        return AppContext("unknown")
