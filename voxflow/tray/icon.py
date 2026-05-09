from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Callable

from PIL import Image, ImageDraw

log = logging.getLogger(__name__)

_SIZE = 64


# ── 图标绘制 ──────────────────────────────────────────────────────────────────

def _make_icon(size: int = _SIZE, bg: str = "#1e1e2e",
               wave_color: str = "#f0f0f0",
               indicator: str | None = None) -> Image.Image:
    """
    绘制 VoxFlow 应用图标：圆角矩形深色背景 + 声波线条 + 可选状态角标。

    size         — 画布尺寸（正方形）
    bg           — 背景色
    wave_color   — 声波线条颜色
    indicator    — 右下角状态点颜色（None = 不画）
    """
    S = size
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # ── 圆角矩形背景 ────────────────────────────────────────────────────────
    corner_r = max(S // 5, 4)
    d.rounded_rectangle([1, 1, S - 1, S - 1], radius=corner_r, fill=bg)

    # ── 声波：5 条竖线，居中对称，圆头 ──────────────────────────────────────
    cx = S // 2
    cy = S // 2
    bar_w = max(S // 13, 3)                      # 线宽，随尺寸缩放
    bar_gap = max(S // 7, 5)                      # 线间距
    heights = [S * 38 // 100, S * 26 // 100, S * 16 // 100]  # 中/次/外

    # 中线
    _bar(d, cx, cy, bar_w, heights[0], wave_color)
    # 两侧对称
    for i, h in enumerate(heights[1:], start=1):
        for sign in (-1, 1):
            _bar(d, cx + sign * i * bar_gap, cy, bar_w, h, wave_color)

    # ── 状态角标（右下角） ──────────────────────────────────────────────────
    if indicator:
        dot_r = max(S // 8, 4)
        dx = S - dot_r - max(S // 20, 2)
        dy = S - dot_r - max(S // 20, 2)
        # 白色镶边 + 彩色内圆
        d.ellipse([dx - dot_r, dy - dot_r, dx + dot_r, dy + dot_r],
                  fill="white")
        inner = max(dot_r - 2, 2)
        d.ellipse([dx - inner, dy - inner, dx + inner, dy + inner],
                  fill=indicator)

    return img


def _bar(d: ImageDraw.ImageDraw, cx: int, cy: int,
         w: int, h: int, color: str) -> None:
    """画一条居中的圆头竖线。"""
    r = w // 2
    d.rounded_rectangle(
        [cx - r, cy - h // 2, cx + r, cy + h // 2],
        radius=r, fill=color,
    )


# ── 预生成三种状态图标（托盘用） ─────────────────────────────────────────────

_ICONS = {
    "idle":       _make_icon(indicator=None),
    "recording":  _make_icon(indicator="#ff3b30"),
    "processing": _make_icon(indicator="#ff9500"),
}


# ── 公开 API ─────────────────────────────────────────────────────────────────

def get_app_icon() -> Image.Image:
    """返回应用图标的 PIL Image（无状态指示），供主窗口 iconphoto 使用。"""
    return _make_icon(indicator=None)


_ICO_PATH = Path(__file__).parent.parent.parent / "assets" / "voxflow.ico"


def ensure_ico() -> Path:
    """确保 assets/voxflow.ico 存在（首次启动时自动生成多尺寸 ICO）。"""
    if _ICO_PATH.exists():
        return _ICO_PATH
    _ICO_PATH.parent.mkdir(parents=True, exist_ok=True)
    # 最大尺寸放第一个，PIL ICO 才会正确保存所有尺寸
    sizes = [256, 64, 48, 32, 16]
    imgs = [_make_icon(size=s, indicator=None) for s in sizes]
    imgs[0].save(_ICO_PATH, format="ICO", append_images=imgs[1:])
    log.info("已生成应用图标: %s", _ICO_PATH)
    return _ICO_PATH


# ── 托盘图标类 ───────────────────────────────────────────────────────────────

class TrayIcon:
    """系统托盘图标，三种状态：idle / recording / processing。"""

    def __init__(self, on_show_window: Callable, on_quit: Callable) -> None:
        self._on_show = on_show_window
        self._on_quit = on_quit
        self._icon = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(
            target=self._run, daemon=True, name="tray"
        )
        self._thread.start()

    def _run(self) -> None:
        try:
            import pystray

            def _safe_show(icon, item):
                try:
                    self._on_show()
                except Exception:
                    log.exception("打开窗口失败")

            def _safe_quit(icon, item):
                try:
                    self._on_quit()
                except Exception:
                    log.exception("退出失败")
                    import os; os._exit(0)   # 兜底强制退出

            def _menu():
                return pystray.Menu(
                    pystray.MenuItem("打开 VoxFlow", _safe_show, default=True),
                    pystray.Menu.SEPARATOR,
                    pystray.MenuItem("退出", _safe_quit),
                )

            self._icon = pystray.Icon(
                "VoxFlow",
                _ICONS["idle"],
                "VoxFlow — 就绪",
                menu=_menu(),
            )
            self._icon.run_detached()
        except Exception:
            log.exception("托盘图标启动失败")

    def set_state(self, state: str, tooltip: str = "") -> None:
        """state: idle / recording / processing"""
        if self._icon is None:
            return
        self._icon.icon  = _ICONS.get(state, _ICONS["idle"])
        self._icon.title = tooltip or f"VoxFlow — {state}"

    def stop(self) -> None:
        if self._icon:
            self._icon.stop()
