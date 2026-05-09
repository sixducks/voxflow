from __future__ import annotations

import tkinter as tk

# ── 气泡几何参数 ──────────────────────────────────────────────────────────────
_CHROMA_HEX = "#010203"
_CHROMA_RGB = (1, 2, 3)
_BG_RGB     = (44, 44, 48)      # 气泡背景（深灰，与悬浮按钮同色系）

_BUBBLE_W   = 220               # 气泡固定宽度（px）
_RADIUS     = 10                # 圆角半径
_PAD_X      = 14                # 水平内边距
_PAD_Y      = 9                 # 垂直内边距
_LINE_H     = 20                # bbox 失败时的兜底行高
_TAIL_H        = 9              # 尖角高度
_TAIL_BASE_L   = 155            # 尖角底边左端 x
_TAIL_BASE_R   = 185            # 尖角底边右端 x
_TAIL_TIP_X    = 208            # 尖角尖端 x（右偏约 30px，斜向指向右下方按钮）
_TEXT_COLOR    = "#f2f2f7"
_FONT          = ("Microsoft YaHei UI", 11)

# ── 行为参数 ──────────────────────────────────────────────────────────────────
_DISPLAY_MS = 2500              # 气泡显示时长（ms）
_MAX_CHARS  = 28                # 超出后截断并加省略号
_BTN_SIZE   = 52                # 悬浮按钮尺寸（用于定位）
_TIP_OFFSET = 5                 # 尖端距按钮左边缘的水平偏移（px）
_TIP_GAP    = 5                 # 尖端与按钮顶部之间的垂直间距


class SpeechBubble:
    """
    转录完成后在悬浮按钮左上方弹出传统说话气泡，_DISPLAY_MS 后自动消失。

    撤销方式（4 步，零残留）：
      1. 删除本文件 voxflow/ui/speech_bubble.py
      2. main.py：移除 import、bubble=SpeechBubble()、bubble.show()、bubble.dismiss()
      3. config.py：移除 speech_bubble_enabled 字段
      4. app.py：移除 ROW_BUBBLE/SUB_BUBBLE 常量与对应开关代码块
    """

    def __init__(self) -> None:
        self._root: tk.Toplevel | None = None
        self._after_id: str | None = None
        self._photo = None          # 防止 PhotoImage 被 GC 回收

    # ── 公开 API ──────────────────────────────────────────────────────────────

    def show(self, text: str, btn_x: int = -1, btn_y: int = -1) -> None:
        """在 Tk 主线程中调用。btn_x/y 为悬浮按钮左上角屏幕坐标。"""
        self._dismiss()
        if not text:
            return
        display = text[:_MAX_CHARS] + ("…" if len(text) > _MAX_CHARS else "")
        self._build(display, btn_x, btn_y)

    def dismiss(self) -> None:
        """主动关闭（下次录音开始时调用）。"""
        self._dismiss()

    # ── 内部实现 ──────────────────────────────────────────────────────────────

    def _dismiss(self) -> None:
        if self._after_id and self._root:
            try:
                self._root.after_cancel(self._after_id)
            except Exception:
                pass
        self._after_id = None
        if self._root:
            try:
                self._root.tk.call("focus", "")  # 清空 Tkinter 内部焦点记录，防止 destroy() 将焦点重定向到主窗口
            except Exception:
                pass
            try:
                self._root.withdraw()
            except Exception:
                pass
            try:
                self._root.destroy()
            except Exception:
                pass
        self._root = None
        self._photo = None

    def _build(self, text: str, btn_x: int, btn_y: int) -> None:
        # ── 构建窗口与画布（先用临时大高度） ─────────────────────────────
        root = tk.Toplevel()
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.wm_attributes("-transparentcolor", _CHROMA_HEX)
        root.configure(bg=_CHROMA_HEX)
        _set_noactivate(root)

        cv = tk.Canvas(root, width=_BUBBLE_W, height=400,
                       bg=_CHROMA_HEX, highlightthickness=0, bd=0)
        cv.pack()

        # ── 第一步：渲染文字，让 Tk 完成折行计算 ─────────────────────────
        txt_id = cv.create_text(
            _PAD_X, _PAD_Y,
            text=text, anchor="nw",
            font=_FONT, fill=_TEXT_COLOR,
            width=_BUBBLE_W - _PAD_X * 2,
        )
        root.update_idletasks()          # 强制 Tk 完成布局计算

        # ── 第二步：读取实测文字高度，精确计算气泡尺寸 ──────────────────
        bbox     = cv.bbox(txt_id)
        text_h   = (bbox[3] - bbox[1]) if bbox else _LINE_H
        bubble_h = _PAD_Y + text_h + _PAD_Y
        canvas_h = bubble_h + _TAIL_H

        # ── 第三步：用实际尺寸画 PIL 气泡，插入文字层之下 ───────────────
        photo = _draw_bubble(bubble_h, canvas_h)
        self._photo = photo
        img_id = cv.create_image(0, 0, anchor="nw", image=photo)
        cv.tag_lower(img_id, txt_id)     # 背景压到文字层下面
        cv.configure(height=canvas_h)

        # ── 定位窗口 ─────────────────────────────────────────────────────
        if btn_x >= 0 and btn_y >= 0:
            x = (btn_x + _TIP_OFFSET) - _TAIL_TIP_X
            y = (btn_y - _TIP_GAP)    - (canvas_h - 1)
        else:
            sw = root.winfo_screenwidth()
            x = sw - _BUBBLE_W - 24
            y = 60

        sh = root.winfo_screenheight()
        x = max(8, x)
        y = max(8, min(y, sh - canvas_h - 8))

        root.geometry(f"{_BUBBLE_W}x{canvas_h}+{x}+{y}")
        self._root = root
        self._after_id = root.after(_DISPLAY_MS, self._dismiss)


# ── 工具函数 ──────────────────────────────────────────────────────────────────

def _draw_bubble(bubble_h: int, canvas_h: int):
    """PIL 绘制气泡形状：圆角矩形 + 向下的尖角三角，返回 ImageTk.PhotoImage。"""
    from PIL import Image, ImageDraw, ImageTk

    img  = Image.new("RGB", (_BUBBLE_W, canvas_h), _CHROMA_RGB)
    draw = ImageDraw.Draw(img)

    # 气泡主体（圆角矩形）
    draw.rounded_rectangle(
        [0, 0, _BUBBLE_W - 1, bubble_h - 1],
        radius=_RADIUS,
        fill=_BG_RGB,
    )

    # 尖角三角形：底边在气泡右侧底部，尖端右偏，斜向指向右下方的悬浮按钮
    # 底边与气泡底部重叠 2px 确保无缝连接
    draw.polygon([
        (_TAIL_BASE_L, bubble_h - 2),   # 左底
        (_TAIL_BASE_R, bubble_h - 2),   # 右底
        (_TAIL_TIP_X,  canvas_h - 1),   # 尖端（右偏，斜向右下）
    ], fill=_BG_RGB)

    return ImageTk.PhotoImage(img)


def _set_noactivate(tk_win) -> None:
    """阻止气泡窗口抢走目标应用的键盘焦点。"""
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
