from __future__ import annotations

import logging
import tkinter as tk
from pathlib import Path

from ..windows import set_noactivate

log = logging.getLogger(__name__)

_SIZE = 52          # 按钮直径（px）
_CLICK_THRESHOLD = 5  # 判定拖拽的最小位移（px）

# 色键：圆形之外区域填此颜色，通过 -transparentcolor 让 Windows 完全透明掉
# 用极暗的近黑色（不用纯黑避免与深色 UI 元素冲突）
_CHROMA_HEX = "#010203"
_CHROMA_RGB = (1, 2, 3)


class FloatingButton:
    """
    常驻悬浮录音按钮。
    - 无边框、半透明、始终置顶
    - WS_EX_NOACTIVATE：点击时不抢焦点
    - 支持拖拽移动，区分点击与拖拽
    - 内置空闲和录音图，也可使用自定义 PNG/JPG/GIF
    """

    def __init__(self, on_click, on_position_change=None, on_built=None) -> None:
        self._on_click_cb = on_click
        self._on_position_change = on_position_change
        self._on_built = on_built   # callback(hwnd) 窗口创建后通知外部排除此 hwnd

        self._root: tk.Toplevel | None = None
        self._canvas: tk.Canvas | None = None

        # 位置
        self._last_x: int | None = None
        self._last_y: int | None = None

        # 拖拽状态
        self._press_x = 0
        self._press_y = 0
        self._did_drag = False

        # 录音状态
        self._is_recording = False

        # 每帧为 (PhotoImage, 毫秒)。保留图片引用，两个状态共用一个定时器。
        self._idle_frames = []
        self._recording_frames = []
        self._gif_after: str | None = None
        self._visible = False

    # ── 公开 API ────────────────────────────────────────────────────────────

    def show(self, x: int = -1, y: int = -1,
             image_path: str = "", image_path_rec: str = "") -> None:
        """在 Tk 主线程中调用。首次调用时 lazy 构建窗口。"""
        if self._root is None:
            self._build()
        self._idle_frames = _load_frames(image_path, _make_idle_photo)
        self._recording_frames = _load_frames(image_path_rec, _make_recording_photo)
        if x != -1:
            self._last_x = x
        if y != -1:
            self._last_y = y
        self._apply_position()
        self._root.deiconify()
        self._visible = True
        self._restart_animation()

    def hide(self) -> None:
        self._visible = False
        self._stop_animation()
        if self._root:
            self._root.withdraw()

    def set_recording(self, state: bool) -> None:
        """由 app.schedule 在 Tk 主线程中切换显示状态。"""
        self._is_recording = state
        self._restart_animation()

    # ── 内部构建 ─────────────────────────────────────────────────────────────

    def _build(self) -> None:
        root = tk.Toplevel()
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.attributes("-alpha", 0.92)
        root.wm_attributes("-transparentcolor", _CHROMA_HEX)   # 色键区域完全透明
        root.configure(bg=_CHROMA_HEX)
        root.geometry(f"{_SIZE}x{_SIZE}")
        set_noactivate(root)     # 必须在 update_idletasks 之前设置，窗口出现前已设 WS_EX_NOACTIVATE
        root.update_idletasks()

        cv = tk.Canvas(root, width=_SIZE, height=_SIZE,
                       bg=_CHROMA_HEX, highlightthickness=0, bd=0)
        cv.pack()
        self._canvas = cv
        self._root = root

        # 通知外部注册此 hwnd，避免被 _poll_foreground_window 误记为目标应用
        if self._on_built:
            try:
                self._on_built(root.winfo_id())
            except Exception:
                pass

        # 事件绑定
        cv.bind("<ButtonPress-1>",   self._on_press)
        cv.bind("<B1-Motion>",       self._on_drag)
        cv.bind("<ButtonRelease-1>", self._on_release)

    def _apply_position(self) -> None:
        if self._last_x is not None and self._last_y is not None:
            x, y = self._last_x, self._last_y
        else:
            sw = self._root.winfo_screenwidth()
            x = sw - _SIZE - 16
            y = 200
        self._root.geometry(f"{_SIZE}x{_SIZE}+{x}+{y}")

    # ── 静态图和 GIF 共用同一套绘制逻辑 ──────────────────────────────────

    def _stop_animation(self) -> None:
        if self._gif_after is not None:
            self._root.after_cancel(self._gif_after)
            self._gif_after = None

    def _restart_animation(self) -> None:
        self._stop_animation()
        if self._visible:
            self._draw_frame(0)

    def _draw_frame(self, index: int) -> None:
        frames = self._recording_frames if self._is_recording else self._idle_frames
        photo, delay = frames[index]
        self._canvas.delete("all")
        if photo is None:
            color = "#ff3b30" if self._is_recording else "#007aff"
            self._canvas.create_oval(2, 2, _SIZE - 2, _SIZE - 2, fill=color, outline="")
        else:
            self._canvas.create_image(0, 0, anchor="nw", image=photo)
        if len(frames) > 1:
            self._gif_after = self._root.after(delay, self._draw_frame, (index + 1) % len(frames))

    # ── 拖拽 / 点击 ───────────────────────────────────────────────────────────

    def _on_press(self, e: tk.Event) -> None:
        self._press_x = e.x_root
        self._press_y = e.y_root
        self._did_drag = False

    def _on_drag(self, e: tk.Event) -> None:
        dx = abs(e.x_root - self._press_x)
        dy = abs(e.y_root - self._press_y)
        if dx > _CLICK_THRESHOLD or dy > _CLICK_THRESHOLD:
            self._did_drag = True
        if self._root:
            win_x = e.x_root - _SIZE // 2
            win_y = e.y_root - _SIZE // 2
            self._root.geometry(f"+{win_x}+{win_y}")
            self._last_x = win_x
            self._last_y = win_y

    def _on_release(self, e: tk.Event) -> None:
        if self._did_drag:
            x = self._root.winfo_x() if self._root else self._last_x
            y = self._root.winfo_y() if self._root else self._last_y
            self._last_x = x
            self._last_y = y
            if self._on_position_change:
                self._on_position_change(x, y)
        else:
            self._on_click_cb()


# ── 工具函数 ─────────────────────────────────────────────────────────────────

def _load_frames(path: str, fallback) -> list:
    """静态图只保留一帧，动图沿用每帧的显示时长。"""
    if path and Path(path).is_file():
        try:
            from PIL import Image, ImageSequence, ImageTk

            frames = []
            with Image.open(path) as img:
                for frame in ImageSequence.Iterator(img):
                    rgba = frame.convert("RGBA").resize((_SIZE, _SIZE), Image.LANCZOS)
                    photo = ImageTk.PhotoImage(_apply_circle_mask(rgba))
                    frames.append((photo, frame.info.get("duration", 100)))
            if frames:
                return frames
        except Exception as exc:
            log.warning("悬浮按钮图片加载失败: %s", exc)
    return [(fallback(), 0)]


def _make_circle_image(content_fn) -> object:
    """
    通用圆形图片生成器。
    - 背景填 _CHROMA_RGB（色键，Windows 渲染时完全透明）
    - 圆形区域由 content_fn(draw, cx, cy) 填充
    - 返回 ImageTk.PhotoImage（RGB 模式，供 Canvas create_image 使用）
    """
    try:
        from PIL import Image, ImageDraw, ImageTk
        img = Image.new("RGB", (_SIZE, _SIZE), _CHROMA_RGB)
        draw = ImageDraw.Draw(img)
        cx = cy = _SIZE // 2
        content_fn(draw, cx, cy)
        return ImageTk.PhotoImage(img)
    except Exception:
        return None


def _make_idle_photo():
    """内置空闲态图：深灰圆 + 白色麦克风（几何居中，弧端点对齐话筒底部）。"""
    def _draw(draw, cx, cy):
        # 深灰背景（中性色，亮/暗桌面均清晰）
        draw.ellipse([1, 1, _SIZE - 2, _SIZE - 2], fill=(50, 50, 55))
        w = (255, 255, 255)
        # 话筒体：12×14px，圆角 6px
        # 图标总高 24px → 顶部 = cy-12，使整体几何居中
        bw, bh = 12, 14
        bx, by = cx - bw // 2, cy - 12
        draw.rounded_rectangle([bx, by, bx + bw, by + bh], radius=6, fill=w)
        # 支架弧：端点 y = ay+ah = by+bh，与话筒底部精确对齐
        aw, ah = 18, 5
        ax = cx - aw // 2
        ay = by + bh - ah
        draw.arc([ax, ay, ax + aw, ay + ah * 2], start=0, end=180, fill=w, width=2)
        # 竖线 + 底座（从弧底 ab 向下延伸）
        ab = ay + ah * 2
        draw.line([cx, ab, cx, ab + 5], fill=w, width=2)
        draw.line([cx - 5, ab + 5, cx + 5, ab + 5], fill=w, width=2)
    return _make_circle_image(_draw)


def _make_recording_photo():
    """内置录音态图：红色圆 + 白色停止方块（居中）。"""
    def _draw(draw, cx, cy):
        draw.ellipse([1, 1, _SIZE - 2, _SIZE - 2], fill=(255, 59, 48))
        sq = 16
        sx, sy = cx - sq // 2, cy - sq // 2
        draw.rounded_rectangle([sx, sy, sx + sq, sy + sq],
                                radius=4, fill=(255, 255, 255))
    return _make_circle_image(_draw)


def _apply_circle_mask(img_rgba):
    """
    将 RGBA 图像裁成圆形并合成到色键背景上，返回 RGB Image。
    用于自定义图片模式。
    """
    from PIL import Image, ImageDraw
    size = img_rgba.size
    # 圆形 mask
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).ellipse([0, 0, size[0] - 1, size[1] - 1], fill=255)
    # 色键背景
    bg = Image.new("RGB", size, _CHROMA_RGB)
    bg.paste(img_rgba.convert("RGB"), mask=mask)
    return bg
