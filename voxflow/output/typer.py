from __future__ import annotations

import ctypes
import logging
import threading
import time
from typing import Callable, Optional, TYPE_CHECKING

import keyboard
import win32clipboard
import win32gui

from .clipboard import TemporaryClipboard

if TYPE_CHECKING:
    from .context import AppContext

log = logging.getLogger(__name__)


class TextTyper:
    """
    将识别文字注入当前焦点窗口。
    策略：先尝试还原焦点 → 剪贴板粘贴（主）→ 粘贴失败时触发兜底回调。
    """

    def __init__(self, config, fallback_callback: Optional[Callable[[str], None]] = None,
                 *, clipboard_hwnd: int) -> None:
        self._clipboard = TemporaryClipboard(clipboard_hwnd)
        self._config = config
        self._fallback_cb = fallback_callback   # 粘贴失败时弹兜底卡片

    def output(self, text: str, ctx: "Optional[AppContext]" = None) -> None:
        """恢复录音开始时的窗口。失去目标时只提示手动复制。"""
        if not text:
            return
        if not ctx or not ctx.hwnd:
            log.info("跳过自动粘贴，录音开始时未找到目标窗口")
            self._fallback(text)
            return
        _try_restore_focus(ctx.hwnd, ctx.focused_child_hwnd)
        self._send(text, ctx.hwnd)

    def repaste(self, text: str, ctx: "AppContext") -> None:
        """重贴只发给按键时的前台窗口，等用户松开组合键再发送 Ctrl+V。"""
        if not text or not ctx or not ctx.hwnd:
            return
        deadline = time.monotonic() + 1.5
        modifiers = (0x10, 0x11, 0x12, 0x5B, 0x5C)  # Shift、Ctrl、Alt、左右 Win
        while any(ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8000 for vk in modifiers):
            if time.monotonic() >= deadline:
                return
            time.sleep(0.01)
        self._send(text, ctx.hwnd)

    def _send(self, text: str, hwnd: int) -> None:
        if not win32gui.IsWindow(hwnd) or win32gui.GetForegroundWindow() != hwnd:
            log.info("跳过自动粘贴，目标窗口已关闭或未获得焦点")
            self._fallback(text)
            return
        if self._config.output_mode == "keystrokes":
            self._inject_keystrokes(text, hwnd)
        else:
            self._paste(text, hwnd)

    def _paste(self, text: str, hwnd: int) -> None:
        seq = self._clipboard.put(text)
        if seq is None:
            log.info("跳过自动粘贴，剪贴板已由其他窗口接管")
            self._fallback(text)
            return
        try:
            time.sleep(0.05)
            if win32clipboard.GetClipboardSequenceNumber() != seq:
                log.info("跳过自动粘贴，剪贴板内容已更新")
                self._fallback(text)
                return
            if win32gui.GetForegroundWindow() != hwnd:
                log.info("跳过自动粘贴，粘贴前窗口焦点已变化")
                self._fallback(text)
                return
            keyboard.send("ctrl+v")
            log.info("已向目标窗口发送 Ctrl+V")
        finally:
            timer = threading.Timer(0.5, self._clipboard.restore, args=(seq,))
            timer.daemon = True
            timer.start()

    # ── 虚拟按键（备用） ─────────────────────────────────────────────────

    def _inject_keystrokes(self, text: str, hwnd: int) -> None:
        """
        逐字符发送 WM_CHAR。
        适合不支持 Ctrl+V 的场景（某些终端/游戏）。
        CJK 字符使用 SendInput Unicode 事件。
        """
        try:
            import win32api
            import win32con
            for ch in text:
                vk = win32api.VkKeyScan(ch)
                if vk != -1:
                    win32api.keybd_event(vk & 0xFF, 0, 0, 0)
                    win32api.keybd_event(vk & 0xFF, 0, win32con.KEYEVENTF_KEYUP, 0)
                else:
                    # Unicode 字符通过 KEYEVENTF_UNICODE 发送
                    win32api.keybd_event(0, ord(ch), win32con.KEYEVENTF_UNICODE, 0)
                    win32api.keybd_event(0, ord(ch),
                                        win32con.KEYEVENTF_UNICODE | win32con.KEYEVENTF_KEYUP, 0)
                time.sleep(0.002)
        except Exception:
            log.exception("虚拟按键注入失败，回退到剪贴板")
            self._paste(text, hwnd)

    # ── 兜底 ─────────────────────────────────────────────────────────────

    def _fallback(self, text: str) -> None:
        """交给用户决定是否复制，不改动其他应用刚写入的剪贴板。"""
        if self._fallback_cb:
            threading.Thread(
                target=self._fallback_cb, args=(text,), daemon=True
            ).start()


# ── 模块级辅助函数 ────────────────────────────────────────────────────────────

def _try_restore_focus(hwnd: int, child_hwnd: int = 0) -> None:
    """
    将焦点归还到录音时记录的目标窗口（hwnd）及其子控件（child_hwnd）。

    录音或识别期间用户可能切走，
    或者 VoxFlow 悬浮条在创建时抢走焦点。使用 AttachThreadInput 绕过
    Windows 对 SetForegroundWindow 的限制，强制把目标窗口拉到前台。

    child_hwnd：录音开始时通过 GetGUIThreadInfo 捕获的焦点子控件。
    浏览器（Chrome/Edge）在 SetForegroundWindow 后不会自动恢复内部输入框焦点，
    需额外调用 SetFocus(child_hwnd) 才能让 Ctrl+V 落到正确位置。
    """
    try:
        if not hwnd or not win32gui.IsWindow(hwnd):
            return

        # 一次性读取当前前台窗口，避免两次调用之间的竞态
        fg_hwnd = win32gui.GetForegroundWindow()

        my_tid = ctypes.windll.kernel32.GetCurrentThreadId()
        fg_tid  = ctypes.windll.user32.GetWindowThreadProcessId(fg_hwnd, None)

        if fg_hwnd != hwnd:
            # 附加线程输入队列，使 SetForegroundWindow 不受限制
            attached = False
            if fg_tid and fg_tid != my_tid:
                attached = bool(ctypes.windll.user32.AttachThreadInput(my_tid, fg_tid, True))

            ctypes.windll.user32.AllowSetForegroundWindow(0xFFFFFFFF)
            try:
                win32gui.SetForegroundWindow(hwnd)
            except Exception:
                # SetForegroundWindow 失败时尝试 BringWindowToTop
                try:
                    ctypes.windll.user32.BringWindowToTop(hwnd)
                except Exception:
                    pass

            if attached:
                ctypes.windll.user32.AttachThreadInput(my_tid, fg_tid, False)

            time.sleep(0.08)   # 给 Windows 时间完成焦点切换

        # 还原浏览器等应用内的子控件焦点。
        # SetForegroundWindow 只把窗口拉到前台，Chrome/Edge 不会自动
        # 重新聚焦上次的渲染区，需要显式调用 SetFocus(child_hwnd)。
        if child_hwnd and win32gui.IsWindow(child_hwnd):
            # 必须取 child_hwnd 自身所在的线程，而非顶层窗口的线程。
            # Chrome 的渲染子控件（chrome_renderwidgethosthwnd）运行在独立的渲染线程，
            # 若附加到顶层窗口的线程，SetFocus 会静默失败。
            child_tid = ctypes.windll.user32.GetWindowThreadProcessId(child_hwnd, None)
            attached_target = False
            if child_tid and child_tid != my_tid:
                attached_target = bool(
                    ctypes.windll.user32.AttachThreadInput(my_tid, child_tid, True)
                )
            ctypes.windll.user32.SetFocus(child_hwnd)
            if attached_target:
                ctypes.windll.user32.AttachThreadInput(my_tid, child_tid, False)
            time.sleep(0.03)   # 等待子控件焦点稳定

    except Exception as e:
        log.debug("_try_restore_focus 失败: %s", e)
