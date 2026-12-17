from __future__ import annotations

import ctypes
import ctypes.wintypes
import logging
import queue
import threading
import time
from dataclasses import dataclass
from typing import Literal

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class InputEvent:
    action: Literal["toggle", "release", "cancel", "repaste"]
    source: Literal["hotkey", "ui", "float"] = "hotkey"
    hwnd: int = 0
    press_id: int = 0


# ── Windows API 常量 ──────────────────────────────────────────────────────────
WM_HOTKEY    = 0x0312
WM_QUIT      = 0x0012
WM_CANCELMODE = 0x001F  # 取消菜单/拖拽等 modal 状态
MOD_ALT      = 0x0001
MOD_CTRL     = 0x0002
MOD_SHIFT    = 0x0004
MOD_WIN      = 0x0008
MOD_NOREPEAT = 0x4000   # 防止长按时连续触发
KEYEVENTF_KEYUP = 0x0002
VK_ESCAPE    = 0x1B

_HOTKEY_ID   = 1001     # 任意整数，作为此热键的 ID
_CANCEL_ID   = 1002
_REPASTE_ID  = 1003
_WM_RECORDING = 0x8001

_MOD_MAP: dict[str, int] = {
    "alt": MOD_ALT,
    "ctrl": MOD_CTRL, "control": MOD_CTRL,
    "shift": MOD_SHIFT,
    "win": MOD_WIN, "windows": MOD_WIN, "super": MOD_WIN,
}

_VK_MAP: dict[str, int] = {
    **{c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"},
    **{f"f{i}": 0x6F + i for i in range(1, 13)},   # F1=0x70 … F12=0x7B
    "space": 0x20, "tab": 0x09,
    "enter": 0x0D, "return": 0x0D,
    "esc": 0x1B, "escape": 0x1B,
    "backspace": 0x08,
    "delete": 0x2E, "del": 0x2E,
    "insert": 0x2D, "ins": 0x2D,
    "home": 0x24, "end": 0x23,
    "pageup": 0x21, "page_up": 0x21, "pgup": 0x21,
    "pagedown": 0x22, "page_down": 0x22, "pgdn": 0x22,
    "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
    # 锁定键 / 特殊键
    "caps_lock": 0x14, "capslock": 0x14, "caps": 0x14,
    "num_lock": 0x90, "numlock": 0x90,
    "scroll_lock": 0x91, "scrolllock": 0x91,
    "print_screen": 0x2C, "printscreen": 0x2C, "prtsc": 0x2C,
    "pause": 0x13, "break": 0x13,
    # 小键盘数字
    **{f"num{i}": 0x60 + i for i in range(10)},     # num0=0x60 … num9=0x69
    "num_multiply": 0x6A, "num_add": 0x6B,
    "num_subtract": 0x6D, "num_decimal": 0x6E, "num_divide": 0x6F,
}


class _GUITHREADINFO(ctypes.Structure):
    """GetGUIThreadInfo 所需的最小结构体（只关注 hwndMenuOwner）。"""
    _fields_ = [
        ("cbSize",        ctypes.c_ulong),
        ("flags",         ctypes.c_ulong),
        ("hwndActive",    ctypes.c_void_p),
        ("hwndFocus",     ctypes.c_void_p),
        ("hwndCapture",   ctypes.c_void_p),
        ("hwndMenuOwner", ctypes.c_void_p),
        ("hwndMoveSize",  ctypes.c_void_p),
        ("hwndCaret",     ctypes.c_void_p),
        ("rcCaret",       ctypes.c_long * 4),
    ]


def _dismiss_alt_menu(user32) -> None:
    """
    消除浏览器因 Alt 键按下产生的"菜单栏待激活"状态。

    RegisterHotKey 拦截 Alt+key 组合时，浏览器仍先收到 Alt 的
    WM_SYSKEYDOWN，进入"Alt-menu-armed"状态。Alt 松开后浏览器若
    判断无菜单项被选中，会把焦点移至菜单栏（Chrome/Edge 表现为弹出
    右上角三点菜单）。本函数在热键触发后立即：
    1. 若检测到原生 Win32 菜单已打开（hwndMenuOwner 非零），注入
       合成 VK_ESCAPE 关闭它；
    2. 向前台窗口发送 WM_CANCELMODE，取消任何 modal / armed 状态。
    """
    try:
        fg_hwnd = user32.GetForegroundWindow()
        if not fg_hwnd:
            return

        fg_tid = user32.GetWindowThreadProcessId(fg_hwnd, None)
        gti = _GUITHREADINFO(cbSize=ctypes.sizeof(_GUITHREADINFO))
        if user32.GetGUIThreadInfo(fg_tid, ctypes.byref(gti)) and gti.hwndMenuOwner:
            # 有菜单打开，注入 Escape 关闭
            user32.keybd_event(VK_ESCAPE, 0, 0, 0)
            user32.keybd_event(VK_ESCAPE, 0, KEYEVENTF_KEYUP, 0)

        # 无论菜单是否打开，都取消 Alt-armed 状态
        user32.PostMessageW(fg_hwnd, WM_CANCELMODE, 0, 0)
    except Exception:
        pass


def _parse(hotkey_str: str) -> tuple[int, int]:
    """将 'alt+z' 之类的字符串解析为 (modifiers, vk_code)。"""
    mods = MOD_NOREPEAT
    vk   = 0
    unknown: list[str] = []

    for part in hotkey_str.lower().split("+"):
        part = part.strip()
        if not part:
            continue
        if part in _MOD_MAP:
            mods |= _MOD_MAP[part]
        elif part in _VK_MAP:
            vk = _VK_MAP[part]
        elif len(part) == 1:
            # 单字符兜底：用 VkKeyScanW 查询系统键值（覆盖符号键、数字键等）
            result = ctypes.windll.user32.VkKeyScanW(ord(part))
            if result != -1:
                vk = result & 0xFF
            else:
                unknown.append(part)
        else:
            unknown.append(part)

    if unknown:
        log.warning("快捷键解析：未识别的按键名 %s（快捷键=%r），注册可能失败",
                    unknown, hotkey_str)
    return mods, vk


def shortcut_error(combo: str, other: str = "") -> str:
    """设置界面和从配置文件加载的快捷键使用相同的保留键规则。"""
    parsed = _parse(combo)
    if parsed == (MOD_NOREPEAT, VK_ESCAPE):
        return "Esc 用于取消录音，请换一个快捷键"
    if parsed == (MOD_NOREPEAT | MOD_CTRL, ord("V")):
        return "Ctrl + V 用于粘贴文字，请换一个快捷键"
    if not parsed[1]:
        return "不支持这个按键，请换一个快捷键"
    if other and parsed == _parse(other):
        return "录音和粘贴需要使用不同的快捷键"
    return ""


class HotkeyListener:
    """
    全局快捷键监听（基于 RegisterHotKey，系统级注册，不受休眠/锁屏/UAC 影响）。
    支持三种模式：ptt / toggle / hybrid。
    """

    def __init__(self, config, event_queue: queue.Queue, on_error=None) -> None:
        self._config    = config
        self._q         = event_queue
        self._mode      = config.hotkey_mode
        self._threshold = config.hybrid_threshold_ms / 1000.0

        self._on_error = on_error
        self._recording = False
        self._running           = False
        self._thread_id: int    = 0     # 监听线程的 Win32 线程 ID
        self._thread: threading.Thread | None = None

    # ── 按键逻辑（与 Windows API 无关）────────────────────────────────────

    def _on_press(self, vk: int) -> None:
        # 只有消费队列的线程决定开始还是停止。松键事件只对应这一次按下。
        press_id = time.monotonic_ns()
        self._q.put(InputEvent("toggle", press_id=press_id))
        if self._mode in ("ptt", "hybrid"):
            threading.Thread(
                target=self._poll_release, args=(vk, press_id, self._mode),
                daemon=True, name="hotkey-release-poll",
            ).start()

    def _poll_release(self, vk: int, press_id: int, mode: str) -> None:
        user32 = ctypes.windll.user32
        while self._running and (user32.GetAsyncKeyState(vk) & 0x8000):
            time.sleep(0.01)
        held = (time.monotonic_ns() - press_id) / 1e9
        if self._running and (mode == "ptt" or held >= self._threshold):
            self._q.put(InputEvent("release", press_id=press_id))

    def set_recording(self, active: bool) -> None:
        """只在录音期间占用 Esc。注册和注销都由热键消息线程执行。"""
        self._recording = active
        if self._thread_id:
            ctypes.windll.user32.PostThreadMessageW(self._thread_id, _WM_RECORDING, 0, 0)

    # ── 生命周期 ──────────────────────────────────────────────────────────

    def start(self) -> None:
        self._running = True
        self._thread  = threading.Thread(
            target=self._run, daemon=True, name="hotkey-listener"
        )
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        self._post_quit()

    def update_hotkey(self, new_hotkey: str, new_mode: str | None = None) -> None:
        """运行时换键：停止旧线程，用新配置重启。"""
        self._config.hotkey = new_hotkey
        if new_mode:
            self._mode = new_mode
            self._config.hotkey_mode = new_mode
        # 终止当前监听线程
        self._post_quit()
        if self._thread:
            self._thread.join(timeout=1.0)
        # 重新启动
        if self._running:
            self._thread = threading.Thread(
                target=self._run, daemon=True, name="hotkey-listener"
            )
            self._thread.start()

    def _post_quit(self) -> None:
        """向监听线程的消息队列发送 WM_QUIT，解除 GetMessage 阻塞。"""
        if self._thread_id:
            ctypes.windll.user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)

    # ── 核心循环 ──────────────────────────────────────────────────────────

    def _run(self) -> None:
        user32   = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32

        msg = ctypes.wintypes.MSG()
        user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)  # 先创建线程消息队列
        self._thread_id = kernel32.GetCurrentThreadId()
        registered = set()

        def register(key_id: int, combo: str) -> None:
            mods, vk = _parse(combo)
            other = self._config.hotkey if key_id == _REPASTE_ID else ""
            error = shortcut_error(combo, other) if key_id != _CANCEL_ID else ""
            if not error and user32.RegisterHotKey(None, key_id, mods, vk):
                registered.add(key_id)
            else:
                message = error or f"{combo.upper()} 不可用，请检查快捷键冲突"
                log.warning(message)
                if self._on_error:
                    self._on_error(message)

        def sync_escape() -> None:
            if self._recording and _CANCEL_ID not in registered:
                register(_CANCEL_ID, "esc")
            elif not self._recording and _CANCEL_ID in registered:
                user32.UnregisterHotKey(None, _CANCEL_ID)
                registered.remove(_CANCEL_ID)

        try:
            register(_HOTKEY_ID, self._config.hotkey)
            if self._config.repaste_hotkey:
                register(_REPASTE_ID, self._config.repaste_hotkey)
            sync_escape()
            while self._running and user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == _WM_RECORDING:
                    sync_escape()
                elif msg.message == WM_HOTKEY and msg.wParam in registered:
                    if msg.wParam == _CANCEL_ID:
                        self._q.put(InputEvent("cancel"))
                    elif msg.wParam == _REPASTE_ID:
                        self._q.put(InputEvent("repaste"))
                    else:
                        if msg.lParam & MOD_ALT and not self._recording:
                            _dismiss_alt_menu(user32)
                        self._on_press((msg.lParam >> 16) & 0xFFFF)
        finally:
            for key_id in registered:
                user32.UnregisterHotKey(None, key_id)
            self._thread_id = 0
