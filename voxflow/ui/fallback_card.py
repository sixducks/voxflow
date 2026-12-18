from __future__ import annotations

import threading
import tkinter as tk

import pyperclip

from ..windows import close_popup, set_noactivate

_AUTO_CLOSE_MS = 5000


class FallbackCard:
    """
    粘贴失败时从右下角滑入的提示卡片。
    - 显示识别文字
    - 点复制时才改动剪贴板
    - 5 秒自动关闭
    """

    def __init__(self) -> None:
        self._tk_root = None

    def set_tk_root(self, root) -> None:
        """在 Tk App 创建后、主线程中调用，确保后续 show() 可安全调度到主线程。"""
        self._tk_root = root

    def show(self, text: str) -> None:
        """任意线程安全调用；通过 after() 切回 Tk 主线程创建窗口。"""
        if self._tk_root:
            self._tk_root.after(0, self._create, text)
        else:
            # 兜底：set_tk_root 未调用时保留旧行为
            threading.Thread(
                target=self._create, args=(text,), daemon=True
            ).start()

    def _create(self, text: str) -> None:
        root = tk.Toplevel()
        root.withdraw()
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.attributes("-alpha", 0.97)
        root.configure(bg="#ffffff")
        root.update_idletasks()
        set_noactivate(root)

        W = 300
        sw = root.winfo_screenwidth()
        sh = root.winfo_screenheight()

        outer = tk.Frame(root, bg="#ffffff",
                         highlightthickness=1, highlightbackground="#d1d1d6")
        outer.pack(fill="both", expand=True)

        # 标题行
        head = tk.Frame(outer, bg="#f2f2f7")
        head.pack(fill="x")
        tk.Label(head, text="未自动粘贴",
                 font=("Microsoft YaHei UI", 12, "bold"),
                 bg="#f2f2f7", fg="#1c1c1e",
                 padx=12, pady=8, anchor="w").pack(side="left", fill="x", expand=True)

        tk.Button(head, text="✕", command=lambda: close_popup(root),
                  font=("Microsoft YaHei UI", 11), relief="flat",
                  bg="#f2f2f7", fg="#6c6c70",
                  padx=8, pady=0, cursor="hand2").pack(side="right", padx=4)

        sep = tk.Frame(outer, bg="#e5e5ea", height=1)
        sep.pack(fill="x")

        # 文字区域
        body = tk.Frame(outer, bg="#ffffff", padx=12, pady=8)
        body.pack(fill="both", expand=True)

        txt_frame = tk.Frame(body, bg="#f2f2f7",
                             highlightthickness=1, highlightbackground="#e5e5ea")
        txt_frame.pack(fill="x", pady=(0, 8))
        preview = text[:26] + ("…" if len(text) > 26 else "")
        tk.Label(txt_frame, text=preview,
                 font=("Microsoft YaHei UI", 13),
                 bg="#f2f2f7", fg="#1c1c1e",
                 wraplength=250, justify="left",
                 padx=8, pady=6).pack(anchor="w")

        # 复制按钮
        copy_btn = tk.Button(
            body,
            text="复制到剪贴板",
            font=("Microsoft YaHei UI", 12, "bold"),
            bg="#007aff", fg="#ffffff",
            activebackground="#0062cc", activeforeground="#ffffff",
            relief="flat", cursor="hand2",
            command=lambda: self._copy(text, copy_btn),
        )
        copy_btn.pack(fill="x", ipady=6)

        root.update_idletasks()
        H = outer.winfo_reqheight()
        y = sh - H - 60
        root.geometry(f"{W}x{H}+{sw - 24}+{y}")
        root.deiconify()

        # 自动关闭
        root.after(_AUTO_CLOSE_MS, close_popup, root)

        # 滑入动画（从右侧）
        for offset in range(W, -1, -20):
            root.geometry(f"{W}x{H}+{sw - W - 24 + offset}+{y}")
            root.update()

    @staticmethod
    def _copy(text: str, btn: tk.Button) -> None:
        pyperclip.copy(text)
        btn.config(text="✓ 已复制！", bg="#34c759")
        btn.after(1500, lambda: btn.config(text="复制到剪贴板", bg="#007aff"))
