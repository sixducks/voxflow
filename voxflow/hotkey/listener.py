from __future__ import annotations

import ctypes
import ctypes.wintypes
import logging
import queue
import threading
import time

log = logging.getLogger(__name__)

RECORD_START = "RECORD_START"
RECORD_STOP  = "RECORD_STOP"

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


class HotkeyListener:
    """
    全局快捷键监听（基于 RegisterHotKey，系统级注册，不受休眠/锁屏/UAC 影响）。
    支持三种模式：ptt / toggle / hybrid。
    """

    def __init__(self, config, event_queue: queue.Queue) -> None:
        self._config    = config
        self._q         = event_queue
        self._mode      = config.hotkey_mode
        self._threshold = config.hybrid_threshold_ms / 1000.0

        self._pressed_at: float = 0.0
        self._toggled_on: bool  = False
        self._running           = False
        self._thread_id: int    = 0     # 监听线程的 Win32 线程 ID
        self._current_vk: int   = 0     # 当前注册的主键 VK（PTT 松键检测用）
        self._thread: threading.Thread | None = None

    # ── 按键逻辑（与 Windows API 无关）────────────────────────────────────

    def _on_press(self) -> None:
        self._pressed_at = time.monotonic()
        if self._mode == "ptt":
            self._q.put(RECORD_START)
        elif self._mode == "toggle":
            if not self._toggled_on:
                self._toggled_on = True
                self._q.put(RECORD_START)
            else:
                self._toggled_on = False
                self._q.put(RECORD_STOP)
        elif self._mode == "hybrid":
            if not self._toggled_on:
                self._q.put(RECORD_START)

    def _on_release(self) -> None:
        held = time.monotonic() - self._pressed_at
        if self._mode == "ptt":
            self._q.put(RECORD_STOP)
        elif self._mode == "hybrid":
            if not self._toggled_on:
                if held >= self._threshold:
                    self._q.put(RECORD_STOP)
                else:
                    self._toggled_on = True
            else:
                self._toggled_on = False
                self._q.put(RECORD_STOP)

    def _poll_release(self, vk: int) -> None:
        """PTT / hybrid：轮询主键状态，松开时触发 _on_release。"""
        user32 = ctypes.windll.user32
        while self._running and (user32.GetAsyncKeyState(vk) & 0x8000):
            time.sleep(0.01)
        if self._running:
            self._on_release()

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

        self._thread_id = kernel32.GetCurrentThreadId()
        mods, vk = _parse(self._config.hotkey)
        self._current_vk = vk

        if not user32.RegisterHotKey(None, _HOTKEY_ID, mods, vk):
            err = ctypes.GetLastError()
            log.error("RegisterHotKey 失败 (error=%d)，快捷键可能已被其他程序占用", err)
            return

        log.info("快捷键注册: %s [%s]", self._config.hotkey, self._mode)

        msg = ctypes.wintypes.MSG()
        while self._running:
            # GetMessageW 阻塞直到有消息；返回 0=WM_QUIT，-1=错误
            ret = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if ret == 0 or ret == -1:
                break
            if msg.message == WM_HOTKEY and msg.wParam == _HOTKEY_ID:
                if mods & MOD_ALT:
                    _dismiss_alt_menu(user32)
                self._on_press()
                if self._mode in ("ptt", "hybrid"):
                    threading.Thread(
                        target=self._poll_release,
                        args=(vk,),
                        daemon=True,
                        name="hotkey-release-poll",
                    ).start()

        user32.UnregisterHotKey(None, _HOTKEY_ID)
        self._thread_id = 0
        log.debug("快捷键已注销")
