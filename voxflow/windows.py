"""录音快捷键、文字输出和悬浮窗共用的 Win32 窗口操作。"""
from __future__ import annotations

import ctypes
from contextlib import suppress
from ctypes import wintypes
from tkinter import TclError


class _GuiThreadInfo(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("hwndActive", wintypes.HWND),
        ("hwndFocus", wintypes.HWND),
        ("hwndCapture", wintypes.HWND),
        ("hwndMenuOwner", wintypes.HWND),
        ("hwndMoveSize", wintypes.HWND),
        ("hwndCaret", wintypes.HWND),
        ("rcCaret", wintypes.RECT),
    ]


def get_gui_thread_info(hwnd: int) -> _GuiThreadInfo | None:
    """后台线程用目标窗口的线程 ID 查询其焦点和菜单状态。"""
    user32 = ctypes.windll.user32
    thread_id = user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), None)
    info = _GuiThreadInfo(cbSize=ctypes.sizeof(_GuiThreadInfo))
    if thread_id and user32.GetGUIThreadInfo(thread_id, ctypes.byref(info)):
        return info
    return None


def set_noactivate(window) -> None:
    """尽量在 Tk 悬浮窗首次显示前设置，避免抢走输入焦点。"""
    GWL_EXSTYLE = -20
    WS_EX_NOACTIVATE = 0x08000000
    WS_EX_TOOLWINDOW = 0x00000080
    try:
        hwnd = wintypes.HWND(window.winfo_id())
        user32 = ctypes.windll.user32
        style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)
    except (AttributeError, OSError, TclError):
        pass


def close_popup(window) -> None:
    """销毁悬浮窗之前清除 Tk 的焦点记录，避免焦点跳回主窗口。"""
    with suppress(TclError):
        window.tk.call("focus", "")
    with suppress(TclError):
        window.withdraw()
    with suppress(TclError):
        window.destroy()
