from __future__ import annotations

import logging
from dataclasses import dataclass

log = logging.getLogger(__name__)


@dataclass
class AppContext:
    app_name: str        # 进程名（小写，无 .exe）
    window_title: str
    is_editable: bool    # 当前焦点是否在可输入控件
    hwnd: int = 0        # 录音开始时的前台窗口句柄，用于粘贴前还原焦点
    focused_child_hwnd: int = 0  # 前台窗口内的焦点子控件句柄（浏览器渲染区等）


def get_context_for_hwnd(hwnd: int) -> AppContext:
    """通过已知 hwnd 构建 AppContext（用于按钮录音时目标窗口已提前锁定的场景）。"""
    try:
        import win32gui, win32process, psutil
        title    = win32gui.GetWindowText(hwnd)
        _, pid   = win32process.GetWindowThreadProcessId(hwnd)
        proc     = psutil.Process(pid).name().lower().replace(".exe", "")
        editable, child_hwnd = _get_focus_info(hwnd)
        return AppContext(app_name=proc, window_title=title,
                          is_editable=editable, hwnd=hwnd,
                          focused_child_hwnd=child_hwnd)
    except Exception as e:
        log.debug("get_context_for_hwnd 失败: %s", e)
        return AppContext(app_name="unknown", window_title="",
                          is_editable=True, hwnd=hwnd)


def get_active_context() -> AppContext:
    """检测当前前台窗口，返回应用上下文。"""
    try:
        import win32gui
        import win32process
        import psutil

        hwnd = win32gui.GetForegroundWindow()
        title = win32gui.GetWindowText(hwnd)

        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        proc_name = psutil.Process(pid).name().lower().replace(".exe", "")

        editable, child_hwnd = _get_focus_info(hwnd)

        return AppContext(app_name=proc_name, window_title=title,
                         is_editable=editable, hwnd=hwnd,
                         focused_child_hwnd=child_hwnd)

    except Exception as e:
        log.debug("获取前台窗口失败: %s", e)
        return AppContext(app_name="unknown", window_title="", is_editable=True, hwnd=0)


def _get_focus_info(hwnd: int) -> tuple:
    """
    返回 (is_editable: bool, focused_child_hwnd: int)。

    关键：GetFocus() 只返回调用线程自身的焦点控件，从后台线程调用时
    始终返回 NULL。必须使用 GetGUIThreadInfo 查询前台 GUI 线程的焦点。
    focused_child_hwnd 用于粘贴时精确恢复浏览器内子控件焦点。
    """
    try:
        import ctypes
        import ctypes.wintypes

        # ── 1. 通过 GetGUIThreadInfo 获取前台线程的焦点子窗口 ──────────────
        class GUITHREADINFO(ctypes.Structure):
            _fields_ = [
                ("cbSize",        ctypes.wintypes.DWORD),
                ("flags",         ctypes.wintypes.DWORD),
                ("hwndActive",    ctypes.wintypes.HWND),
                ("hwndFocus",     ctypes.wintypes.HWND),
                ("hwndCapture",   ctypes.wintypes.HWND),
                ("hwndMenuOwner", ctypes.wintypes.HWND),
                ("hwndMoveSize",  ctypes.wintypes.HWND),
                ("hwndCaret",     ctypes.wintypes.HWND),
                ("rcCaret",       ctypes.wintypes.RECT),
            ]

        # 前台窗口所属的 GUI 线程 ID
        fg_tid = ctypes.windll.user32.GetWindowThreadProcessId(hwnd, None)
        gti = GUITHREADINFO(cbSize=ctypes.sizeof(GUITHREADINFO))
        focused = hwnd   # 默认回退到主窗口
        child_hwnd = 0
        if ctypes.windll.user32.GetGUIThreadInfo(fg_tid, ctypes.byref(gti)):
            if gti.hwndFocus:
                focused = gti.hwndFocus
                child_hwnd = int(gti.hwndFocus)

        # ── 2. 读取焦点控件类名 ──────────────────────────────────────────
        class_buf = ctypes.create_unicode_buffer(256)
        ctypes.windll.user32.GetClassNameW(focused, class_buf, 256)
        cls = class_buf.value.lower()
        log.debug("焦点控件类名: %r (hwnd=%s)", cls, focused)

        # ── 3. 匹配可输入控件类名 ────────────────────────────────────────
        # 精确匹配
        EDITABLE_EXACT = {
            "edit", "richedit", "richedit20w", "richedit50w",
            "chrome_renderwidgethosthwnd",   # Chrome / Electron / CEF 渲染区
            "chrome_widgetwin_0",            # Chrome / Electron 主窗口（旧版）
            "chrome_widgetwin_1",            # Chrome / Electron 主窗口（主流）
            "mozillawindowclass",             # Firefox
            "consolewindowclass",            # Windows 控制台
            "wechatbrowser",                 # 微信内置浏览器
            "scintilla",                     # Notepad++ / SciTE
            "_wwe",                          # MS Word 编辑区
        }
        # 子串匹配（类名含数字后缀或随机段时同样命中）
        EDITABLE_SUBSTR = {
            "edit", "richedit",
            "chrome_renderwidgethosthwnd",
            "chrome_widgetwin",              # chrome_widgetwin_0/1/2/… 全覆盖
            "internetexplorer_server",
        }
        if cls in EDITABLE_EXACT:
            return (True, child_hwnd)
        if any(sub in cls for sub in EDITABLE_SUBSTR):
            return (True, child_hwnd)

        # ── 4. 保底：检查主窗口类名是否属于已知 Electron/CEF 宿主 ──────────
        # 当 GetGUIThreadInfo 返回的 hwndFocus 就是顶层窗口本身时，
        # 检查顶层窗口是否是 Chrome/Electron 系框架，如果是则视为可编辑。
        main_buf = ctypes.create_unicode_buffer(256)
        ctypes.windll.user32.GetClassNameW(hwnd, main_buf, 256)
        main_cls = main_buf.value.lower()
        if any(sub in main_cls for sub in ("chrome_widgetwin", "cefbrowser",
                                            "cefbrowserwindow", "electronwindow")):
            return (True, child_hwnd)

        return (False, child_hwnd)

    except Exception:
        return (True, 0)   # 回退：假设可粘贴
