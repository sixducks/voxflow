from __future__ import annotations

import logging
import threading
import time
import tkinter as tk

log = logging.getLogger(__name__)

# 波形参数（横向 bar，纵向排列）
_BAR_COUNT = 14
_BAR_H     = 4      # 每条 bar 的高度（px）
_BAR_GAP   = 3      # bar 间距（px）
_BAR_MAX_W = 36     # 满幅时 bar 宽度（px）
_BAR_MIN_W = 4      # 静音时 bar 宽度（px）

# 整体尺寸
_W = 68
_CANVAS_H = _BAR_COUNT * (_BAR_H + _BAR_GAP) - _BAR_GAP
_H = _CANVAS_H + 80   # 上下各留 padding + app名 + 计时器

# 音量阈值（兼容 DJI Mic Mini 等低增益麦克风，RMS ≈ 0.001）
_SILENCE = 0.0005
_REF     = 0.008


class RecordingOverlay:
    """
    录音时显示的竖向悬浮胶囊条。
    - 无边框，半透明白色背景
    - 可拖拽移动，记住上次位置
    - 显示：应用名 + 纵向波形动画 + 录音时长
    """

    def __init__(self) -> None:
        self._root: tk.Toplevel | None = None
        self._canvas: tk.Canvas | None = None
        self._time_var: tk.StringVar | None = None
        self._running = False
        self._start_ts = 0.0
        self._drag_x = 0
        self._drag_y = 0
        self._anim_thread: threading.Thread | None = None
        self._level_fn = None
        # 记住上次拖拽后的位置（None = 使用默认位置）
        self._last_x: int | None = None
        self._last_y: int | None = None

    # ── 公开 API ──────────────────────────────────────────────────────────

    def show(self, app_name: str = "", level_fn=None) -> None:
        """在 Tk 主线程中调用。level_fn：无参可调用，返回当前麦克风 RMS 音量。"""
        self._cleanup()
        self._start_ts = time.monotonic()
        self._running = True
        self._level_fn = level_fn
        self._build(app_name)
        self._anim_thread = threading.Thread(
            target=self._animate_loop, daemon=True
        )
        self._anim_thread.start()

    def hide(self) -> None:
        """在 Tk 主线程中调用。"""
        self._running = False
        self._cleanup()

    def _cleanup(self) -> None:
        root = self._root
        self._root = None
        self._canvas = None
        if root:
            try:
                root.tk.call("focus", "")  # 清空 Tkinter 内部焦点记录，防止 destroy() 将焦点重定向到主窗口
            except Exception:
                pass
            try:
                root.withdraw()
            except Exception:
                pass
            try:
                root.destroy()
            except Exception:
                pass

    # ── 构建窗口 ──────────────────────────────────────────────────────────

    @staticmethod
    def _set_noactivate(tk_win) -> None:
        """阻止悬浮窗抢走目标应用的输入焦点。"""
        try:
            import ctypes
            GWL_EXSTYLE      = -20
            WS_EX_NOACTIVATE = 0x08000000
            WS_EX_TOOLWINDOW = 0x00000080
            hwnd = tk_win.winfo_id()
            cur  = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            ctypes.windll.user32.SetWindowLongW(
                hwnd, GWL_EXSTYLE, cur | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
            )
        except Exception:
            pass

    def _build(self, app_name: str) -> None:
        root = tk.Toplevel()
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.attributes("-alpha", 0.82)
        root.configure(bg="#ffffff")
        self._set_noactivate(root)   # 必须在 update_idletasks 之前设置，否则窗口出现瞬间会激活并抢走浏览器焦点
        root.update_idletasks()

        # 位置：记住上次位置，否则默认屏幕右上角
        if self._last_x is not None and self._last_y is not None:
            x, y = self._last_x, self._last_y
        else:
            sw = root.winfo_screenwidth()
            x = sw - _W - 24
            y = 60
        root.geometry(f"{_W}x{_H}+{x}+{y}")

        # 外框
        frame = tk.Frame(root, bg="#f8f8f8", bd=0,
                         highlightthickness=1, highlightbackground="#d1d1d6")
        frame.pack(fill="both", expand=True)

        # ── 应用名（顶部）──────────────────────────────────────────────────
        _app_display = app_name[:8] + "…" if len(app_name) > 8 else app_name
        self._time_var = tk.StringVar(value="0.0s")

        tk.Label(frame, text=_app_display,
                 font=("Microsoft YaHei UI", 10),
                 bg="#f8f8f8", fg="#8e8e93",
                 anchor="center").pack(pady=(8, 4))

        # ── 纵向波形 Canvas（居中）────────────────────────────────────────
        cx = _W // 2 - 1   # canvas 中心 x
        cv = tk.Canvas(frame, width=_W - 16, height=_CANVAS_H,
                       bg="#f8f8f8", highlightthickness=0)
        cv.pack(pady=0)
        self._canvas = cv
        self._bars = []
        for i in range(_BAR_COUNT):
            y0 = i * (_BAR_H + _BAR_GAP)
            y1 = y0 + _BAR_H
            mid = (_W - 16) // 2
            bar = cv.create_rectangle(
                mid - _BAR_MIN_W // 2, y0,
                mid + _BAR_MIN_W // 2, y1,
                fill="#007aff", outline="", width=0,
            )
            self._bars.append(bar)

        # ── 红点 + 计时（底部）───────────────────────────────────────────
        bottom = tk.Frame(frame, bg="#f8f8f8")
        bottom.pack(pady=(6, 8))

        dot_cv = tk.Canvas(bottom, width=8, height=8, bg="#f8f8f8",
                           highlightthickness=0)
        dot_cv.pack(side="left", padx=(0, 4))
        dot_cv.create_oval(0, 0, 8, 8, fill="#ff3b30", outline="")

        tk.Label(bottom, textvariable=self._time_var,
                 font=("Microsoft YaHei UI", 10),
                 bg="#f8f8f8", fg="#1c1c1e",
                 width=5, anchor="w").pack(side="left")

        # ── 拖拽绑定 ──────────────────────────────────────────────────────
        def _bind_drag(widget):
            widget.bind("<ButtonPress-1>", self._on_drag_start)
            widget.bind("<B1-Motion>",     self._on_drag_move)
            for child in widget.winfo_children():
                _bind_drag(child)

        _bind_drag(root)
        self._root = root

    # ── 拖拽 ─────────────────────────────────────────────────────────────

    def _on_drag_start(self, e: tk.Event) -> None:
        self._drag_x = e.x_root - self._root.winfo_x()
        self._drag_y = e.y_root - self._root.winfo_y()

    def _on_drag_move(self, e: tk.Event) -> None:
        nx = e.x_root - self._drag_x
        ny = e.y_root - self._drag_y
        self._root.geometry(f"+{nx}+{ny}")
        # 记住位置，下次显示时复用
        self._last_x = nx
        self._last_y = ny

    # ── 动画 ─────────────────────────────────────────────────────────────

    def _animate_loop(self) -> None:
        import math, random
        phase = [random.random() * 6.28 for _ in range(_BAR_COUNT)]
        t = 0.0
        mid = (_W - 16) // 2

        while self._running and self._root:
            # 更新计时
            elapsed = time.monotonic() - self._start_ts
            try:
                self._root.after(0, self._time_var.set, f"{elapsed:.1f}s")
            except Exception:
                break

            # 获取麦克风音量
            level = 0.0
            if self._level_fn is not None:
                try:
                    level = self._level_fn()
                except Exception:
                    pass

            # 计算各 bar 宽度（横向，从中心向两侧延伸）
            if level < _SILENCE:
                half_ws = [_BAR_MIN_W / 2] * _BAR_COUNT
            else:
                scale = min(level / _REF, 1.0)
                half_ws = [
                    (_BAR_MIN_W + (_BAR_MAX_W - _BAR_MIN_W) * scale
                     * abs(math.sin(t * 3.2 + phase[i]))) / 2
                    for i in range(_BAR_COUNT)
                ]

            def _redraw(hws=half_ws):
                if not self._canvas:
                    return
                for i, hw in enumerate(hws):
                    y0 = i * (_BAR_H + _BAR_GAP)
                    y1 = y0 + _BAR_H
                    self._canvas.coords(
                        self._bars[i],
                        mid - hw, y0, mid + hw, y1,
                    )

            try:
                self._root.after(0, _redraw)
            except Exception:
                break

            t += 0.07
            time.sleep(0.05)
