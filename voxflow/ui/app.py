from __future__ import annotations

import json
import logging
import queue as _queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

from ..config import VoxFlowConfig, save_config
from ..hotkey.listener import shortcut_error
from ..text import postprocess as _pp
from ..stats import today as _stats_today, fmt_duration as _stats_fmt
from .meeting_panel import MeetingPanel

# 历史记录持久化路径（最多保留 200 条）
_HISTORY_PATH = Path(__file__).parent.parent.parent / "data" / "history.json"
_HISTORY_MAX  = 200

log = logging.getLogger(__name__)

ctk.set_appearance_mode("light")
ctk.set_default_color_theme("blue")

_W, _H     = 740, 476
_W_MIN, _H_MIN = 680, 416
_SIDEBAR_W = 140

# ── 颜色常量（macOS 浅色风格）─────────────────────────────────────────────
C_BG        = "#f5f5f7"
C_SURFACE   = "#ffffff"
C_SURFACE2  = "#f2f2f7"
C_BORDER    = "#d1d1d6"
C_TEXT      = "#1c1c1e"
C_TEXT2     = "#6c6c70"
C_TEXT3     = "#aeaeb2"
C_ACCENT    = "#007aff"
C_ACCENT_HOVER  = "#0062cc"   # 蓝色按钮 hover
C_GREEN     = "#34c759"
C_RED       = "#ff3b30"
C_DELETE_HOVER  = "#ffe5e5"   # 删除按钮 hover

# ── 字体（macOS 优先，回退到 Windows 最佳中英文字体）──────────────────────
def _detect_fonts() -> tuple[str, str]:
    """返回 (UI字体, 等宽字体)，需在 Tk 初始化后调用。"""
    try:
        from tkinter import font as tkfont
        avail = set(tkfont.families())
        ui = next(
            (f for f in [
                "SF Pro Text", "SF Pro Display", ".AppleSystemUIFont",
                "Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI Variable", "Segoe UI",
            ] if f in avail),
            "Microsoft YaHei UI",
        )
        mono = next(
            (f for f in ["SF Mono", "Menlo", "Cascadia Code", "Cascadia Mono", "Consolas"] if f in avail),
            "Consolas",
        )
        return ui, mono
    except Exception:
        return "Microsoft YaHei UI", "Consolas"


F_UI   = "Microsoft YaHei UI"
F_MONO = "Cascadia Code"

# 控件标准高度
_CTL_H     = 30   # OptionMenu / Entry / Button 统一高度
_CTL_H_SM  = 26   # 列表内紧凑按钮（历史/词典/规则 的删除、复制、编辑）
_CTL_H_DLG = 32   # 对话框主操作按钮


class _S:
    """所有可见 UI 文字的单一来源。修改此处即可全局生效。"""
    # 导航
    NAV_HISTORY   = "历史记录"
    NAV_DICT      = "查找替换"
    NAV_GENERAL   = "基础设置"
    NAV_MODEL     = "语音模型"
    NAV_MEETING   = "会议转写"
    # 节标题
    SEC_RECORD    = "录音"
    SEC_WHISPER   = "语音模型"
    # 行标签
    ROW_HOTKEY    = "录音快捷键"
    ROW_REPASTE   = "粘贴上一条听写"
    ROW_MODE      = "触发模式"
    ROW_DEVICE    = "输入设备"
    ROW_MODEL     = "模型大小"
    ROW_COMPUTE   = "计算设备"
    ROW_LANG      = "识别语言"
    ROW_STATUS    = "模型状态"
    # 行副标题
    SUB_MODE      = "PTT = 按住录音  ·  Toggle = 单击切换  ·  Hybrid = 短按切换/长按按住"
    SUB_MODEL     = "修改后重启生效 · SenseVoice-Small：中文准、快、自带标点（需 pip install funasr torchaudio）"
    SUB_COMPUTE   = "修改后重启生效"
    SUB_LANG      = "修改后重启生效 · 自动识别支持中英文混合"
    ROW_OVERLAY    = "录音悬浮条"
    SUB_OVERLAY    = "录音时显示波形、计时与目标应用名；使用自定义图标时可关闭"
    ROW_BUBBLE     = "说话气泡"
    SUB_BUBBLE     = "转录完成后在悬浮按钮旁短暂显示识别到的文字"
    ROW_FLOAT_BTN  = "悬浮录音按钮"
    SUB_FLOAT_BTN  = "显示悬浮按钮，鼠标单击开始/停止录音"
    ROW_FLOAT_IMG  = "按钮素材库"
    SUB_FLOAT_IMG  = "保存多套图片随时切换，支持 PNG / JPG / GIF 动图"
    BTN_ADD_IMG    = "＋ 添加"
    BTN_USE_IMG    = "使用"
    BTN_DEL_IMG    = "删除"
    # 按钮
    BTN_RECORD    = "开始录音"
    BTN_STOP_REC  = "停止录音"
    BTN_CLEAR     = "清空"
    BTN_DELETE    = "删除"
    BTN_COPY      = "复制"
    BTN_SAVE      = "保存"
    BTN_ADD_WORD  = "＋ 添加"
    BTN_EXPORT    = "导出 CSV"
    BTN_CHANGE_HK = "修改"
    BTN_CONFIRM   = "确认"
    # 状态 / 徽章
    STATUS_READY  = "就绪"
    STATUS_LOAD   = "● 加载中…"
    STATUS_OK     = "● 就绪"
    # 对话框标题
    DLG_HOTKEY    = "修改快捷键"
    DLG_ADD_WORD  = "添加词条"
    # 消息 / 提示
    MSG_EMPTY_HIST    = "暂无记录"
    MSG_EMPTY_DICT    = "暂无规则，点击右上「＋ 添加」手动添加查找替换"
    MSG_CLEAR_HIST    = "确定清空所有历史记录？此操作不可撤销。"
    # 占位符 / 提示文字
    PH_WRONG_WORD = "识别错误词："
    PH_RIGHT_WORD = "正确写法："


# ── 导航项 ────────────────────────────────────────────────────────────────────
_NAV_ITEMS = [
    ("meeting", _S.NAV_MEETING),
    ("history", _S.NAV_HISTORY),
    ("general", _S.NAV_GENERAL),
    ("model",   _S.NAV_MODEL),
    ("dict",    _S.NAV_DICT),
]


class VoxFlowApp(ctk.CTk):
    """主窗口：历史记录 + 设置面板。"""

    def __init__(self, config: VoxFlowConfig,
                 on_hotkey_change=None,
                 on_record_toggle=None,
                 on_float_btn_change=None,
                 meeting_service=None) -> None:
        super().__init__()

        global F_UI, F_MONO
        F_UI, F_MONO = _detect_fonts()

        self._config              = config
        self._on_hotkey_change    = on_hotkey_change
        self._on_record_toggle    = on_record_toggle
        self._on_float_btn_change = on_float_btn_change
        self._meeting_service       = meeting_service
        self._postproc              = None
        self._history: list[dict]   = self._load_history()
        self._latest_text = self._history[0]["text"] if self._history else ""
        self._current_panel         = "history"
        self.last_external_hwnd: int = 0   # 最近一次聚焦的外部窗口句柄

        self.title("VoxFlow")
        self.geometry(f"{_W}x{_H}")
        self.minsize(_W_MIN, _H_MIN)
        self.resizable(True, True)
        self.configure(fg_color=C_BG)

        # 设置窗口图标（统一使用声波图标）
        # iconphoto 传多尺寸 Image，Tkinter 自动选最合适的，比 iconbitmap 清晰
        try:
            from ..tray.icon import _make_icon, ensure_ico
            from PIL import ImageTk
            ensure_ico()  # 确保 .ico 存在（供外部引用）
            self._app_icons = [
                ImageTk.PhotoImage(_make_icon(size=s))
                for s in (256, 64, 48, 32, 16)
            ]
            self.iconphoto(True, *self._app_icons)
        except Exception:
            log.debug("设置窗口图标失败，使用默认图标")

        self._build_status_bar()
        self._build_body()

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(300, self._poll_foreground_window)

        # 线程安全 UI 调度队列（兼容 Python 3.14 中 after() 的线程限制）
        self._ui_queue: _queue.Queue = _queue.Queue()
        self.after(20, self._pump_ui)

        # 监听来自第二个实例的"唤起"消息（WM_APP+1）
        self._bind_show_message()

    # ── 线程安全调度 ──────────────────────────────────────────────────────

    def _pump_ui(self) -> None:
        """主线程轮询：排空后台线程投递的 UI 回调（每 20ms 一次）。"""
        try:
            while True:
                func, args = self._ui_queue.get_nowait()
                try:
                    func(*args)
                except Exception:
                    log.exception("_pump_ui 回调异常")
        except _queue.Empty:
            pass
        self.after(20, self._pump_ui)

    def schedule(self, func, *args) -> None:
        """线程安全：从任意线程调度 func(*args) 在 Tk 主线程执行。"""
        self._ui_queue.put((func, args))

    # ── 状态栏 ────────────────────────────────────────────────────────────

    def _build_status_bar(self) -> None:
        bar = ctk.CTkFrame(self, fg_color=C_SURFACE, corner_radius=0,
                           border_width=0, height=46)
        bar.pack(fill="x")
        bar.pack_propagate(False)

        left = ctk.CTkFrame(bar, fg_color=C_SURFACE2, corner_radius=14)
        left.pack(side="left", padx=14, pady=8, fill="y")

        self._status_dot = ctk.CTkLabel(left, text="●", font=ctk.CTkFont(size=10),
                                         text_color=C_GREEN, width=14)
        self._status_dot.pack(side="left", padx=(10, 2))

        self._status_label = ctk.CTkLabel(left, text=_S.STATUS_READY,
                                           font=ctk.CTkFont(F_UI, 12),
                                           text_color=C_TEXT)
        self._status_label.pack(side="left", padx=(0, 4))

        ctk.CTkLabel(left, text=f"· {self._config.model_size}",
                     font=ctk.CTkFont(F_UI, 11),
                     text_color=C_TEXT3).pack(side="left", padx=(0, 10))

        right = ctk.CTkFrame(bar, fg_color="transparent")
        right.pack(side="right", padx=14, fill="y")

        self._hotkey_badge = ctk.CTkLabel(
            right, text=self._config.hotkey.upper(),
            font=ctk.CTkFont(F_MONO, 11, "bold"),
            text_color=C_TEXT2, fg_color=C_SURFACE2,
            corner_radius=5, padx=8, pady=3)
        self._hotkey_badge.pack(side="left", padx=(0, 8), pady=8)

        self._rec_btn = ctk.CTkButton(
            right, text=_S.BTN_RECORD, width=90, height=_CTL_H,
            font=ctk.CTkFont(F_UI, 12, "bold"),
            fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER, corner_radius=8,
            command=self._toggle_recording)
        self._rec_btn.pack(side="left", pady=8)

    # ── 主体 ─────────────────────────────────────────────────────────────

    def _build_body(self) -> None:
        body = ctk.CTkFrame(self, fg_color=C_BG, corner_radius=0)
        body.pack(fill="both", expand=True)

        # 侧边栏（固定宽度）
        sidebar = ctk.CTkFrame(body, fg_color=C_SURFACE2, corner_radius=0,
                                width=_SIDEBAR_W, border_width=0)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)

        # 顶部占位，使首个导航项与内容区第一个节标题视觉对齐
        ctk.CTkFrame(sidebar, fg_color="transparent", height=10).pack()

        self._nav_buttons: dict[str, ctk.CTkButton] = {}
        for key, label in _NAV_ITEMS:
            # 配置区与内容区之间插入分隔线
            if key == "general":
                ctk.CTkFrame(sidebar, fg_color=C_BORDER, height=1,
                             corner_radius=0).pack(fill="x", padx=8, pady=3)
            btn = ctk.CTkButton(
                sidebar, text=label, anchor="center",
                font=ctk.CTkFont(F_UI, 13),
                fg_color="transparent", hover_color=C_SURFACE2,
                text_color=C_TEXT2, corner_radius=7,
                height=36, width=_SIDEBAR_W - 16,
                command=lambda k=key: self._switch_panel(k),
            )
            btn.pack(padx=8, pady=2)
            self._nav_buttons[key] = btn

        # 分隔线
        ctk.CTkFrame(body, fg_color=C_BORDER, width=1,
                     corner_radius=0).pack(side="left", fill="y")

        # 面板区（随窗口拉伸）
        self._panel_frame = ctk.CTkFrame(body, fg_color=C_BG, corner_radius=0)
        self._panel_frame.pack(side="left", fill="both", expand=True)

        self._panels: dict[str, ctk.CTkFrame] = {}
        self._panel_builders: dict[str, callable] = {
            "meeting": self._build_meeting_panel,
            "history": self._build_history_panel,
            "general": self._build_general_panel,
            "model":   self._build_model_panel,
            "dict":    self._build_dict_panel,
        }
        # 启动时只构建 history 面板，其余懒加载
        self._panels["history"] = self._build_history_panel()

        # 延迟状态缓存：面板未构建时先暂存，构建时再应用
        self._deferred_model_ready: bool | None = None

        self._switch_panel("history")

    def _switch_panel(self, key: str) -> None:
        # 懒加载：首次切换到某面板时才构建
        if key not in self._panels:
            builder = self._panel_builders.get(key)
            if builder:
                self._panels[key] = builder()
        for p in self._panels.values():
            p.pack_forget()
        self._panels[key].pack(fill="both", expand=True)
        self._current_panel = key
        for k, btn in self._nav_buttons.items():
            if k == key:
                btn.configure(fg_color=C_ACCENT, text_color=C_SURFACE,
                               hover_color=C_ACCENT_HOVER)
            else:
                btn.configure(fg_color="transparent", text_color=C_TEXT2,
                               hover_color=C_SURFACE2)

    def _build_meeting_panel(self) -> ctk.CTkFrame:
        self._meeting_panel_view = MeetingPanel(
            self._panel_frame,
            host=self,
            service=self._meeting_service,
            ui_font=F_UI,
            mono_font=F_MONO,
        )
        return self._meeting_panel_view

    # ── 历史记录面板 ─────────────────────────────────────────────────────

    def _build_history_panel(self) -> ctk.CTkFrame:
        outer = ctk.CTkFrame(self._panel_frame, fg_color=C_BG)

        # ── 顶部工具栏 ────────────────────────────────────────────────────
        toolbar = ctk.CTkFrame(outer, fg_color=C_BG)
        toolbar.pack(fill="x", padx=14, pady=(10, 4))
        self._history_count_label = ctk.CTkLabel(
            toolbar, text="", font=ctk.CTkFont(F_UI, 11), text_color=C_TEXT3)
        self._history_count_label.pack(side="left")

        self._today_stats_label = ctk.CTkLabel(
            toolbar, text="", font=ctk.CTkFont(F_UI, 11), text_color=C_TEXT3)
        self._today_stats_label.pack(side="left", padx=(10, 0))
        # 启动时读取已有的今日统计（无记录时也显示占位）
        _st = _stats_today()
        _st_text = (f"· 今日 {_st['sessions']} 次  {_stats_fmt(_st['total_seconds'])}"
                    if _st["sessions"] > 0 else "· 今日暂无录音")
        self._today_stats_label.configure(text=_st_text)
        ctk.CTkButton(toolbar, text=_S.BTN_CLEAR, width=52, height=_CTL_H_SM,
                      font=ctk.CTkFont(F_UI, 11),
                      fg_color=C_SURFACE2, text_color=C_RED,
                      hover_color=C_DELETE_HOVER, corner_radius=5,
                      command=self._clear_history).pack(side="right")

        # ── 搜索栏 ──────────────────────────────────────────────────────
        import tkinter as _tk
        self._history_search_var = _tk.StringVar()
        self._history_search_query = ""
        search_entry = ctk.CTkEntry(
            toolbar, placeholder_text="搜索历史…",
            textvariable=self._history_search_var,
            width=160, height=_CTL_H_SM,
            font=ctk.CTkFont(F_UI, 11),
            fg_color=C_SURFACE2, border_color=C_BORDER,
            text_color=C_TEXT, corner_radius=5,
        )
        search_entry.pack(side="right", padx=(0, 8))
        self._history_search_var.trace_add("write", self._on_history_search)

        panel = ctk.CTkScrollableFrame(outer, fg_color=C_BG,
                                        scrollbar_button_color=C_BORDER)
        panel.pack(fill="both", expand=True)
        self._history_inner = panel
        self._refresh_history()
        return outer

    # ── 历史记录持久化 ────────────────────────────────────────────────────

    @staticmethod
    def _load_history() -> list[dict]:
        """从 data/history.json 加载历史记录，失败时返回空列表。"""
        try:
            return json.loads(_HISTORY_PATH.read_text(encoding="utf-8"))
        except Exception:
            return []

    def _on_history_search(self, *_args) -> None:
        """搜索输入防抖 300ms，避免每次按键都重渲染。"""
        if hasattr(self, "_search_after_id"):
            self.after_cancel(self._search_after_id)
        self._search_after_id = self.after(300, self._apply_history_search)

    def _apply_history_search(self) -> None:
        self._history_search_query = self._history_search_var.get().strip()
        self._refresh_history()

    def _get_filtered_history(self) -> list[tuple[int, dict]]:
        """返回 (原始索引, 条目) 列表，支持全局搜索过滤。"""
        query = self._history_search_query.lower()
        if not query:
            return list(enumerate(self._history))
        result = []
        for i, item in enumerate(self._history):
            if (query in item.get("text", "").lower()
                    or query in item.get("raw", "").lower()
                    or query in item.get("app", "").lower()):
                result.append((i, item))
        return result

    def _save_history(self) -> None:
        """将历史记录（最近 _HISTORY_MAX 条）异步写入磁盘。"""
        snapshot = self._history[:_HISTORY_MAX]
        def _write():
            try:
                _HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
                _HISTORY_PATH.write_text(
                    json.dumps(snapshot, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
            except Exception as e:
                log.warning("历史记录保存失败: %s", e)
        threading.Thread(target=_write, daemon=True).start()

    def latest_transcript(self) -> str:
        """供重贴快捷键读取，避免等待 Tk 完成历史列表的重绘。"""
        return self._latest_text

    def add_history(self, text: str, app: str, timestamp: str,
                    raw: str = "", diag: dict = None) -> None:
        """添加历史记录（可从任意线程调用）。"""
        entry = {
            "time": timestamp, "text": text, "app": app,
            "raw": raw,
            "polished": bool(raw and raw != text),
            "diag": diag or {},
        }
        self._latest_text = text
        def _():
            self._history.insert(0, entry)
            if len(self._history) > _HISTORY_MAX:
                self._history = self._history[:_HISTORY_MAX]
            self._save_history()
            self._refresh_history()
        self.schedule(_)

    def _clear_history(self) -> None:
        if not self._history:
            return
        if messagebox.askyesno("清空历史", _S.MSG_CLEAR_HIST, parent=self):
            self._history.clear()
            self._latest_text = ""
            self._save_history()
            self._refresh_history()

    def _delete_history_item(self, idx: int) -> None:
        if 0 <= idx < len(self._history):
            self._history.pop(idx)
            if idx == 0:
                self._latest_text = self._history[0]["text"] if self._history else ""
            self._save_history()
            self._refresh_history()

    _HISTORY_PAGE_SIZE = 20

    def _refresh_history(self) -> None:
        for w in self._history_inner.winfo_children():
            w.destroy()

        self._filtered_history = self._get_filtered_history()
        self._history_rendered = 0

        if hasattr(self, "_history_count_label"):
            total = len(self._history)
            shown = len(self._filtered_history)
            if self._history_search_query:
                self._history_count_label.configure(
                    text=f"搜索到 {shown} 条（共 {total} 条）")
            else:
                self._history_count_label.configure(
                    text=f"共 {total} 条" if total else "")

        if not self._filtered_history:
            msg = "未找到匹配记录" if self._history_search_query else _S.MSG_EMPTY_HIST
            ctk.CTkLabel(self._history_inner,
                         text=msg,
                         font=ctk.CTkFont(F_UI, 13), text_color=C_TEXT3,
                         ).pack(pady=40)
            return

        self._render_history_page()

    def _render_history_page(self) -> None:
        """渲染下一页历史记录（每页 _HISTORY_PAGE_SIZE 条）。"""
        start = self._history_rendered
        end = min(start + self._HISTORY_PAGE_SIZE, len(self._filtered_history))

        # 移除旧的「加载更多」按钮
        if hasattr(self, "_load_more_btn") and self._load_more_btn:
            try:
                self._load_more_btn.destroy()
            except Exception:
                pass
            self._load_more_btn = None

        for _view_idx in range(start, end):
            _item_idx, item = self._filtered_history[_view_idx]
            card = ctk.CTkFrame(self._history_inner, fg_color=C_SURFACE,
                                 corner_radius=8, border_width=1,
                                 border_color=C_BORDER)
            card.pack(fill="x", padx=12, pady=3)

            inner = ctk.CTkFrame(card, fg_color="transparent")
            inner.pack(fill="x", padx=14, pady=(10, 8))

            # ── 顶部元信息行（时间 · app · 徽标 · 复制按钮右对齐） ──────────
            top = ctk.CTkFrame(inner, fg_color="transparent")
            top.pack(fill="x")

            # 兼容新格式 "2026-04-02 15:40" 和旧格式 "15:40"
            _ts = item.get("time", "")
            _display_time = _ts.split(" ", 1)[-1] if " " in _ts else _ts
            ctk.CTkLabel(top, text=_display_time,
                         font=ctk.CTkFont(F_UI, 11), text_color=C_TEXT3,
                         ).pack(side="left")
            ctk.CTkLabel(top, text=item["app"],
                         font=ctk.CTkFont(F_UI, 10),
                         fg_color=C_SURFACE2, corner_radius=4,
                         text_color=C_TEXT2, padx=6, pady=1,
                         ).pack(side="left", padx=(6, 0))
            def _copy(t=item["text"]):
                import pyperclip; pyperclip.copy(t)

            def _delete(i=_item_idx):
                self._delete_history_item(i)

            ctk.CTkButton(top, text=_S.BTN_DELETE, width=40, height=_CTL_H_SM,
                          font=ctk.CTkFont(F_UI, 10),
                          fg_color=C_SURFACE2, text_color=C_RED,
                          hover_color=C_DELETE_HOVER, corner_radius=4,
                          command=_delete).pack(side="right", padx=(4, 0))
            ctk.CTkButton(top, text=_S.BTN_COPY, width=40, height=_CTL_H_SM,
                          font=ctk.CTkFont(F_UI, 10),
                          fg_color=C_SURFACE2, text_color=C_TEXT2,
                          hover_color=C_ACCENT, corner_radius=4,
                          command=_copy).pack(side="right")

            # ── 主文本 ────────────────────────────────────────────────────
            ctk.CTkLabel(inner, text=item["text"],
                         font=ctk.CTkFont(F_UI, 13),
                         text_color=C_TEXT, anchor="w",
                         wraplength=560, justify="left",
                         ).pack(anchor="w", pady=(6, 0))

            # ── 原始 ASR 文本（始终显示，方便核对识别质量） ────────────
            _raw = item.get("raw", "")
            if _raw:
                ctk.CTkLabel(inner, text=f"原文：{_raw}",
                             font=ctk.CTkFont(F_UI, 11),
                             text_color=C_TEXT3, anchor="w",
                             wraplength=560, justify="left",
                             ).pack(anchor="w", pady=(2, 0))

            # ── 诊断信息行 ────────────────────────────────────────────────
            diag = item.get("diag", {})
            if diag.get("asr_ms"):
                ctk.CTkLabel(inner, text=f"ASR {diag['asr_ms']}ms",
                             font=ctk.CTkFont(F_UI, 10),
                             text_color=C_TEXT3, anchor="w",
                             ).pack(anchor="w", pady=(3, 0))

        self._history_rendered = end

        # 还有未渲染的条目 → 显示「加载更多」
        remaining = len(self._filtered_history) - end
        if remaining > 0:
            self._load_more_btn = ctk.CTkButton(
                self._history_inner,
                text=f"加载更多（剩余 {remaining} 条）",
                width=200, height=32,
                font=ctk.CTkFont(F_UI, 11),
                fg_color=C_SURFACE2, text_color=C_TEXT2,
                hover_color=C_ACCENT, corner_radius=6,
                command=self._render_history_page,
            )
            self._load_more_btn.pack(pady=10)

    # ── 通用设置面板 ──────────────────────────────────────────────────────

    def _build_general_panel(self) -> ctk.CTkScrollableFrame:
        panel = ctk.CTkScrollableFrame(self._panel_frame, fg_color=C_BG)

        self._add_section(panel, _S.SEC_RECORD)

        def shortcut_row(label: str, hint: str, combo: str, repaste: bool = False):
            row = self._add_row(panel, label, hint, sub_wrap=230)
            controls = ctk.CTkFrame(row, fg_color="transparent")
            controls.pack(side="right", padx=12)
            badge = ctk.CTkLabel(
                controls, text=combo.upper() if combo else "已停用",
                font=ctk.CTkFont(F_MONO, 11, "bold"),
                fg_color=C_SURFACE2, corner_radius=5,
                text_color=C_TEXT2, padx=8, pady=3)
            badge.pack(side="left", padx=(0, 8))
            ctk.CTkButton(controls, text=_S.BTN_CHANGE_HK, width=52, height=_CTL_H,
                          font=ctk.CTkFont(F_UI, 11),
                          fg_color=C_SURFACE2, text_color=C_TEXT2,
                          hover_color=C_ACCENT, corner_radius=6,
                          command=lambda: self._change_hotkey(repaste)).pack(side="left")
            return badge

        self._hotkey_label = shortcut_row(
            _S.ROW_HOTKEY, "录音时按 Esc 可取消本次听写", self._config.hotkey)
        self._repaste_label = shortcut_row(
            _S.ROW_REPASTE, "把最近一条历史记录粘贴到光标处",
            self._config.repaste_hotkey, repaste=True)

        r2 = self._add_row(panel, _S.ROW_MODE, _S.SUB_MODE)
        self._mode_menu = ctk.CTkOptionMenu(
            r2, values=["ptt", "toggle", "hybrid"],
            font=ctk.CTkFont(F_UI, 12), height=_CTL_H,
            fg_color=C_SURFACE2, button_color=C_BORDER,
            text_color=C_TEXT, dropdown_fg_color=C_SURFACE,
            command=self._on_mode_change, width=140,
        )
        self._mode_menu.set(self._config.hotkey_mode)
        self._mode_menu.pack(side="right", padx=12)

        r3 = self._add_row(panel, _S.ROW_DEVICE)
        ctk.CTkOptionMenu(r3, values=["系统默认麦克风"],
                          font=ctk.CTkFont(F_UI, 12), height=_CTL_H,
                          fg_color=C_SURFACE2, button_color=C_BORDER,
                          text_color=C_TEXT, dropdown_fg_color=C_SURFACE,
                          width=180).pack(side="right", padx=12)

        # ── 录音悬浮条开关 ────────────────────────────────────────────────
        sw_overlay = self._add_toggle_row(panel, _S.ROW_OVERLAY, _S.SUB_OVERLAY)
        if self._config.overlay_enabled:
            sw_overlay.select()
        else:
            sw_overlay.deselect()

        def _on_overlay_toggle():
            self._config.overlay_enabled = bool(sw_overlay.get())
            save_config(self._config)

        sw_overlay.configure(command=_on_overlay_toggle)

        # ── 说话气泡开关 ──────────────────────────────────────────────────
        sw_bubble = self._add_toggle_row(panel, _S.ROW_BUBBLE, _S.SUB_BUBBLE)
        if self._config.speech_bubble_enabled:
            sw_bubble.select()
        else:
            sw_bubble.deselect()

        def _on_bubble_toggle():
            self._config.speech_bubble_enabled = bool(sw_bubble.get())
            save_config(self._config)

        sw_bubble.configure(command=_on_bubble_toggle)

        # ── 悬浮录音按钮开关 ──────────────────────────────────────────────
        sw_float = self._add_toggle_row(panel, _S.ROW_FLOAT_BTN, _S.SUB_FLOAT_BTN)
        if self._config.float_btn_enabled:
            sw_float.select()
        else:
            sw_float.deselect()

        def _on_float_btn_toggle():
            self._config.float_btn_enabled = bool(sw_float.get())
            save_config(self._config)
            if self._on_float_btn_change:
                self._on_float_btn_change(self._config)

        sw_float.configure(command=_on_float_btn_toggle)

        # ── 按钮素材库 ───────────────────────────────────────────────────
        # 使用独立 card 而非 _add_row，避免与其内部 side="left" 布局冲突
        img_card = ctk.CTkFrame(panel, fg_color=C_SURFACE, corner_radius=7,
                                border_width=1, border_color=C_BORDER)
        img_card.pack(fill="x", padx=12, pady=3)

        # 标题行
        hdr = ctk.CTkFrame(img_card, fg_color="transparent")
        hdr.pack(fill="x", padx=14, pady=(10, 4))

        left_hdr = ctk.CTkFrame(hdr, fg_color="transparent")
        left_hdr.pack(side="left", fill="y")
        ctk.CTkLabel(left_hdr, text=_S.ROW_FLOAT_IMG,
                     font=ctk.CTkFont(F_UI, 13), text_color=C_TEXT,
                     anchor="w").pack(anchor="w")
        ctk.CTkLabel(left_hdr, text=_S.SUB_FLOAT_IMG,
                     font=ctk.CTkFont(F_UI, 11), text_color=C_TEXT3,
                     anchor="w").pack(anchor="w", pady=(2, 0))

        def _active_preset_name() -> str:
            for p in self._config.float_btn_images:
                if isinstance(p, dict) and p.get("idle") == self._config.float_btn_image:
                    return p.get("name", "内置设计")
            return "内置设计" if not self._config.float_btn_image else \
                Path(self._config.float_btn_image).name

        self._float_active_label = ctk.CTkLabel(
            hdr, text=f"当前：{_active_preset_name()}",
            font=ctk.CTkFont(F_UI, 11), text_color=C_TEXT2,
        )
        self._float_active_label.pack(side="right", padx=(8, 0))

        ctk.CTkButton(
            hdr, text=_S.BTN_ADD_IMG, width=60, height=_CTL_H_SM,
            font=ctk.CTkFont(F_UI, 11), fg_color=C_ACCENT,
            text_color="#ffffff", hover_color=C_ACCENT_HOVER, corner_radius=6,
            command=lambda: _add_preset(),
        ).pack(side="right")

        # 素材列表容器
        self._float_img_list = ctk.CTkFrame(img_card, fg_color="transparent")
        self._float_img_list.pack(fill="x", padx=12, pady=(0, 10))

        def _refresh_img_list():
            for w in self._float_img_list.winfo_children():
                w.destroy()
            # 内置设计永远排首位（idle="" 表示内置）
            presets = [{"name": "内置设计", "idle": "", "rec": ""}] + \
                      [p if isinstance(p, dict) else {"name": Path(p).name, "idle": p, "rec": ""}
                       for p in self._config.float_btn_images]
            for preset in presets:
                idle = preset.get("idle", "")
                name = preset.get("name", Path(idle).name if idle else "内置设计")
                rec  = preset.get("rec", "")
                is_active = (idle == self._config.float_btn_image)

                row = ctk.CTkFrame(
                    self._float_img_list,
                    fg_color=C_ACCENT if is_active else C_SURFACE2,
                    corner_radius=6,
                )
                row.pack(fill="x", pady=2)

                # 左侧：名称 + 副标题（空闲图/录音图文件名）
                left = ctk.CTkFrame(row, fg_color="transparent")
                left.pack(side="left", padx=10, pady=6, fill="y")
                ctk.CTkLabel(
                    left, text=name,
                    font=ctk.CTkFont(F_UI, 11),
                    text_color="#ffffff" if is_active else C_TEXT,
                    anchor="w",
                ).pack(anchor="w")
                sub_parts = []
                if idle:
                    sub_parts.append(f"空闲：{Path(idle).name}")
                if rec:
                    sub_parts.append(f"录音：{Path(rec).name}")
                if sub_parts:
                    ctk.CTkLabel(
                        left, text="  ".join(sub_parts),
                        font=ctk.CTkFont(F_UI, 10),
                        text_color="#ffffff" if is_active else C_TEXT3,
                        anchor="w",
                    ).pack(anchor="w")

                # 右侧按钮
                if not is_active:
                    ctk.CTkButton(
                        row, text=_S.BTN_USE_IMG, width=40, height=22,
                        font=ctk.CTkFont(F_UI, 10), fg_color=C_SURFACE,
                        text_color=C_ACCENT, hover_color=C_BORDER,
                        corner_radius=4,
                        command=lambda p=preset: _activate_preset(p),
                    ).pack(side="right", padx=(4, 6), pady=6)
                if idle:  # 内置设计不可删除
                    ctk.CTkButton(
                        row, text=_S.BTN_DEL_IMG, width=36, height=22,
                        font=ctk.CTkFont(F_UI, 10), fg_color="transparent",
                        text_color="#ffffff" if is_active else C_TEXT3,
                        hover_color=C_DELETE_HOVER,
                        corner_radius=4,
                        command=lambda p=preset: _remove_preset(p),
                    ).pack(side="right", padx=(0, 2), pady=6)

        def _activate_preset(preset: dict):
            self._config.float_btn_image     = preset.get("idle", "")
            self._config.float_btn_image_rec  = preset.get("rec", "")
            name = preset.get("name", "内置设计")
            self._float_active_label.configure(text=f"当前：{name}")
            save_config(self._config)
            if self._on_float_btn_change:
                self._on_float_btn_change(self._config)
            _refresh_img_list()

        def _add_preset():
            """弹出添加预设对话框（名称 + 空闲图 + 录音图）。"""
            dlg = ctk.CTkToplevel(self)
            dlg.title("添加素材预设")
            dlg.geometry("400x240")
            dlg.resizable(False, False)
            dlg.grab_set()
            dlg.lift()

            picked = {"idle": "", "rec": ""}

            def _pick(key, lbl):
                p = filedialog.askopenfilename(
                    parent=dlg,
                    title="选择图片",
                    filetypes=[("图片文件", "*.png *.jpg *.jpeg *.gif"),
                               ("所有文件", "*.*")],
                )
                if p:
                    picked[key] = p
                    lbl.configure(text=Path(p).name)

            ctk.CTkLabel(dlg, text="预设名称",
                         font=ctk.CTkFont(F_UI, 12), text_color=C_TEXT).pack(
                anchor="w", padx=20, pady=(18, 2))
            name_entry = ctk.CTkEntry(dlg, width=360, height=_CTL_H,
                                      font=ctk.CTkFont(F_UI, 12),
                                      fg_color=C_SURFACE2, border_color=C_BORDER,
                                      text_color=C_TEXT)
            name_entry.pack(padx=20)

            for key, label_text in [("idle", "空闲图（必选）"), ("rec", "录音图（可选）")]:
                row = ctk.CTkFrame(dlg, fg_color="transparent")
                row.pack(fill="x", padx=20, pady=(8, 0))
                file_lbl = ctk.CTkLabel(row, text="未选择",
                                        font=ctk.CTkFont(F_UI, 11),
                                        text_color=C_TEXT2, fg_color=C_SURFACE2,
                                        corner_radius=4, padx=8, pady=2,
                                        anchor="w")
                file_lbl.pack(side="left", fill="x", expand=True)
                ctk.CTkButton(
                    row, text=label_text, width=110, height=_CTL_H_SM,
                    font=ctk.CTkFont(F_UI, 11), fg_color=C_SURFACE2,
                    text_color=C_TEXT2, hover_color=C_ACCENT, corner_radius=6,
                    command=lambda k=key, l=file_lbl: _pick(k, l),
                ).pack(side="right", padx=(8, 0))

            def _confirm():
                if not picked["idle"]:
                    return
                preset_name = name_entry.get().strip() or Path(picked["idle"]).stem
                new_preset = {"name": preset_name,
                              "idle": picked["idle"],
                              "rec":  picked["rec"]}
                self._config.float_btn_images.append(new_preset)
                dlg.destroy()
                _activate_preset(new_preset)

            ctk.CTkButton(dlg, text="确认添加", command=_confirm,
                          font=ctk.CTkFont(F_UI, 12, "bold"),
                          fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER,
                          height=_CTL_H_DLG, corner_radius=8,
                          ).pack(pady=(14, 0), padx=20, fill="x")

        def _remove_preset(preset: dict):
            idle = preset.get("idle", "")
            self._config.float_btn_images = [
                p for p in self._config.float_btn_images
                if not (isinstance(p, dict) and p.get("idle") == idle)
            ]
            if self._config.float_btn_image == idle:
                _activate_preset({"name": "内置设计", "idle": "", "rec": ""})
            else:
                save_config(self._config)
                _refresh_img_list()

        _refresh_img_list()

        return panel

    def _change_hotkey(self, repaste: bool = False) -> None:
        """弹出对话框，捕获用户按键组合作为新快捷键。"""
        dialog = ctk.CTkToplevel(self)
        dialog.title("修改粘贴快捷键" if repaste else _S.DLG_HOTKEY)
        dialog.geometry("340x210")
        dialog.resizable(False, False)
        dialog.grab_set()
        dialog.lift()

        # 与浏览器内置快捷键冲突的已知组合
        _BROWSER_CONFLICT = {
            "alt+f", "alt+e", "alt+d", "alt+t",
            "alt+left", "alt+right", "alt+home",
        }

        captured: dict = {"combo": ""}
        status_var = tk.StringVar(value="请按下快捷键组合…")

        ctk.CTkLabel(dialog, text="请按下新的快捷键组合",
                     font=ctk.CTkFont(F_UI, 13),
                     text_color=C_TEXT).pack(pady=(20, 10))

        badge = ctk.CTkLabel(dialog, textvariable=status_var,
                              font=ctk.CTkFont(F_MONO, 12, "bold"),
                              fg_color=C_SURFACE2, corner_radius=8,
                              text_color=C_ACCENT, padx=16, pady=8)
        badge.pack(pady=4)

        warn_label = ctk.CTkLabel(dialog,
                                  text="⚠ 与浏览器内置快捷键冲突，建议改用 Ctrl+Shift+组合",
                                  font=ctk.CTkFont(F_UI, 11),
                                  text_color="#ff9500")
        # 默认不占位，只在检测到冲突时 pack
        warn_label.pack_forget()

        # keysym → keyboard 库标准名映射
        _KEYSYM_MAP = {
            "super_l": "windows", "super_r": "windows",
            "win_l":   "windows", "win_r":   "windows",
            "alt_l":   "alt",     "alt_r":   "alt",
            "control_l": "ctrl",  "control_r": "ctrl",
            "shift_l": "shift",   "shift_r":  "shift",
            "return":  "enter",   "escape":   "esc",
            "prior":   "page_up", "next":     "page_down",
        }
        _MODIFIER_SYMS = {"control_l","control_r","shift_l","shift_r",
                          "alt_l","alt_r","meta_l","meta_r"}

        def _on_keypress(e: tk.Event) -> None:
            mods = []
            if e.state & 0x0004: mods.append("ctrl")
            if e.state & 0x0001: mods.append("shift")
            if e.state & 0x20000: mods.append("alt")
            # Windows 键：state bit 0x40000（Tk 部分版本）或 keysym=super_l/r
            if e.state & 0x40000 or e.keysym.lower() in ("super_l", "super_r",
                                                           "win_l", "win_r"):
                if "windows" not in mods:
                    mods.append("windows")

            raw_key = e.keysym.lower()
            if raw_key in _MODIFIER_SYMS:
                return   # 纯修饰键不构成组合，忽略
            key = _KEYSYM_MAP.get(raw_key, raw_key)
            # 已经作为修饰符加入的键不重复加入主键
            if key in mods:
                return
            combo = "+".join(mods + [key])
            status_var.set(combo.upper().replace("+", " + "))
            other = self._config.hotkey if repaste else self._config.repaste_hotkey
            error = shortcut_error(combo, other)
            captured["combo"] = "" if error else combo
            if error:
                warn_label.configure(text=error)
                warn_label.pack(pady=(0, 2))
                return
            warn_label.configure(text="与浏览器快捷键冲突，建议换一组按键")
            if combo in _BROWSER_CONFLICT:
                warn_label.pack(pady=(0, 2))
            else:
                warn_label.pack_forget()

        dialog.bind("<KeyPress>", _on_keypress)
        dialog.focus_force()

        def _save(disable=False) -> None:
            combo = "" if disable else captured["combo"]
            if not combo and not disable:
                return
            if repaste:
                self._config.repaste_hotkey = combo
                self._repaste_label.configure(text=combo.upper() if combo else "已停用")
            else:
                self._config.hotkey = combo
                self._hotkey_label.configure(text=combo.upper())
                self._hotkey_badge.configure(text=combo.upper())
            save_config(self._config)
            if self._on_hotkey_change:
                self._on_hotkey_change(self._config)
            dialog.destroy()

        actions = ctk.CTkFrame(dialog, fg_color="transparent")
        actions.pack(side="bottom", pady=16)
        if repaste:
            ctk.CTkButton(actions, text="停用", command=lambda: _save(disable=True),
                          font=ctk.CTkFont(F_UI, 12), text_color=C_TEXT,
                          fg_color=C_SURFACE2, hover_color=C_BORDER,
                          width=90, height=_CTL_H_DLG).pack(side="left", padx=(0, 10))
        ctk.CTkButton(actions, text=_S.BTN_CONFIRM, command=_save,
                      font=ctk.CTkFont(F_UI, 12, "bold"),
                      fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER,
                      width=110, height=_CTL_H_DLG).pack(side="left")

    # ── 模型面板 ──────────────────────────────────────────────────────────

    # 语言选项与 config.language 值的映射
    _LANG_LABELS  = ["自动识别（中英混合）", "仅中文", "仅英文"]
    _LANG_VALUES  = [None, "zh", "en"]
    # 设备选项与 config.device 值的映射
    _DEV_LABELS   = ["cuda (GPU)", "cpu"]
    _DEV_VALUES   = ["cuda", "cpu"]

    def _build_model_panel(self) -> ctk.CTkScrollableFrame:
        panel = ctk.CTkScrollableFrame(self._panel_frame, fg_color=C_BG)
        self._add_section(panel, _S.SEC_WHISPER)

        models = ["sensevoice-small"]
        r1 = self._add_row(panel, _S.ROW_MODEL, _S.SUB_MODEL, sub_wrap=300)
        self._model_size_menu = ctk.CTkOptionMenu(
            r1, values=models,
            font=ctk.CTkFont(F_UI, 12), height=_CTL_H,
            fg_color=C_SURFACE2, button_color=C_BORDER,
            text_color=C_TEXT, dropdown_fg_color=C_SURFACE,
            command=self._on_model_size_change, width=180,
            dynamic_resizing=False,
        )
        self._model_size_menu.set(self._config.model_size)
        self._model_size_menu.pack(side="right", padx=12)

        r2 = self._add_row(panel, _S.ROW_COMPUTE, _S.SUB_COMPUTE)
        _dev_label = self._DEV_LABELS[self._DEV_VALUES.index(self._config.device)] \
            if self._config.device in self._DEV_VALUES else self._DEV_LABELS[0]
        self._dev_menu = ctk.CTkOptionMenu(
            r2, values=self._DEV_LABELS,
            font=ctk.CTkFont(F_UI, 12), height=_CTL_H,
            fg_color=C_SURFACE2, button_color=C_BORDER,
            text_color=C_TEXT, dropdown_fg_color=C_SURFACE,
            command=self._on_device_change, width=140,
        )
        self._dev_menu.set(_dev_label)
        self._dev_menu.pack(side="right", padx=12)

        r3 = self._add_row(panel, _S.ROW_LANG, _S.SUB_LANG)
        _lang_label = self._LANG_LABELS[self._LANG_VALUES.index(self._config.language)] \
            if self._config.language in self._LANG_VALUES else self._LANG_LABELS[0]
        self._lang_menu = ctk.CTkOptionMenu(
            r3, values=self._LANG_LABELS,
            font=ctk.CTkFont(F_UI, 12), height=_CTL_H,
            fg_color=C_SURFACE2, button_color=C_BORDER,
            text_color=C_TEXT, dropdown_fg_color=C_SURFACE,
            command=self._on_language_change, width=200,
        )
        self._lang_menu.set(_lang_label)
        self._lang_menu.pack(side="right", padx=12)

        r4 = self._add_row(panel, _S.ROW_STATUS)
        self._model_status = ctk.CTkLabel(r4, text=_S.STATUS_LOAD,
                                           font=ctk.CTkFont(F_UI, 12),
                                           text_color=C_TEXT3)
        self._model_status.pack(side="right", padx=12)

        # 应用延迟状态（模型可能在面板构建前就已加载完毕）
        if self._deferred_model_ready is not None:
            self.set_model_status(self._deferred_model_ready)

        return panel

    def _on_model_size_change(self, val: str) -> None:
        self._config.model_size = val
        save_config(self._config)

    def _on_device_change(self, label: str) -> None:
        idx = self._DEV_LABELS.index(label) if label in self._DEV_LABELS else 0
        self._config.device = self._DEV_VALUES[idx]
        save_config(self._config)

    def _on_language_change(self, label: str) -> None:
        idx = self._LANG_LABELS.index(label) if label in self._LANG_LABELS else 0
        self._config.language = self._LANG_VALUES[idx]
        save_config(self._config)

    # ── 词典面板 ─────────────────────────────────────────────────────────

    def _build_dict_panel(self) -> ctk.CTkScrollableFrame:
        panel = ctk.CTkScrollableFrame(self._panel_frame, fg_color=C_BG)

        toolbar = ctk.CTkFrame(panel, fg_color="transparent")
        toolbar.pack(fill="x", padx=14, pady=(12, 6))

        self._dict_count_label = ctk.CTkLabel(
            toolbar, text="", font=ctk.CTkFont(F_UI, 12), text_color=C_TEXT2)
        self._dict_count_label.pack(side="left")

        ctk.CTkButton(toolbar, text=_S.BTN_EXPORT, width=80, height=_CTL_H,
                      font=ctk.CTkFont(F_UI, 11),
                      fg_color=C_SURFACE2, text_color=C_TEXT2,
                      hover_color=C_ACCENT, corner_radius=6,
                      command=self._export_dict).pack(side="right", padx=4)
        ctk.CTkButton(toolbar, text=_S.BTN_ADD_WORD, width=76, height=_CTL_H,
                      font=ctk.CTkFont(F_UI, 11, "bold"),
                      fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER,
                      corner_radius=6,
                      command=self._add_dict_entry).pack(side="right", padx=4)

        self._dict_list_frame = ctk.CTkFrame(panel, fg_color=C_SURFACE,
                                              corner_radius=8, border_width=1,
                                              border_color=C_BORDER)
        self._dict_list_frame.pack(fill="x", padx=12, pady=4)

        self.refresh_dict()
        return panel

    def refresh_dict(self) -> None:
        for w in self._dict_list_frame.winfo_children():
            w.destroy()
        entries = _pp.get_replacements()
        self._dict_count_label.configure(text=f"共 {len(entries)} 条查找替换规则")

        if not entries:
            ctk.CTkLabel(self._dict_list_frame,
                         text=_S.MSG_EMPTY_DICT,
                         font=ctk.CTkFont(F_UI, 12),
                         text_color=C_TEXT3).pack(pady=24)
            return

        header = ctk.CTkFrame(self._dict_list_frame, fg_color=C_SURFACE2,
                               corner_radius=0, height=32)
        header.pack(fill="x")
        header.pack_propagate(False)
        for col, w in [("识别错误", 150), ("", 30), ("正确写法", 160), ("", 80)]:
            ctk.CTkLabel(header, text=col, width=w,
                         font=ctk.CTkFont(F_UI, 10, "bold"),
                         text_color=C_TEXT3).pack(side="left", padx=6, pady=0)

        for entry in entries:
            row = ctk.CTkFrame(self._dict_list_frame, fg_color=C_SURFACE,
                               corner_radius=0, height=40)
            row.pack(fill="x")
            row.pack_propagate(False)

            ctk.CTkLabel(row, text=entry["wrong"], width=150,
                         font=ctk.CTkFont(F_UI, 13),
                         text_color=C_RED).pack(side="left", padx=6)
            ctk.CTkLabel(row, text="→", width=24,
                         font=ctk.CTkFont(F_UI, 12),
                         text_color=C_TEXT3).pack(side="left")
            ctk.CTkLabel(row, text=entry["correct"], width=160,
                         font=ctk.CTkFont(F_UI, 13),
                         text_color=C_GREEN).pack(side="left", padx=6)

            def _del(w=entry["wrong"]):
                _pp.delete_replacement(w)
                if self._postproc:
                    self._postproc.reload()
                self.refresh_dict()

            ctk.CTkButton(row, text=_S.BTN_DELETE, width=52, height=_CTL_H_SM,
                          font=ctk.CTkFont(F_UI, 11),
                          fg_color=C_SURFACE2, text_color=C_TEXT2,
                          hover_color=C_RED, corner_radius=5,
                          command=_del).pack(side="right", padx=10)

    def _export_dict(self) -> None:
        path = filedialog.asksaveasfilename(
            defaultextension=".csv", filetypes=[("CSV", "*.csv")],
            initialfile="voxflow_dictionary.csv",
        )
        if path:
            Path(path).write_text(_pp.export_csv(), encoding="utf-8-sig")
            messagebox.showinfo("导出完成", f"查找替换表已保存到：\n{path}")

    def _add_dict_entry(self) -> None:
        dialog = ctk.CTkToplevel(self)
        dialog.title(_S.DLG_ADD_WORD)
        dialog.geometry("340x240")
        dialog.resizable(False, False)
        dialog.grab_set()
        dialog.lift()

        ctk.CTkLabel(dialog, text=_S.PH_WRONG_WORD,
                     font=ctk.CTkFont(F_UI, 12)).pack(padx=16, pady=(16, 4), anchor="w")
        wrong_e = ctk.CTkEntry(dialog, width=300, height=_CTL_H,
                               font=ctk.CTkFont(F_UI, 12))
        wrong_e.pack(padx=16)
        ctk.CTkLabel(dialog, text=_S.PH_RIGHT_WORD,
                     font=ctk.CTkFont(F_UI, 12)).pack(padx=16, pady=(10, 4), anchor="w")
        right_e = ctk.CTkEntry(dialog, width=300, height=_CTL_H,
                               font=ctk.CTkFont(F_UI, 12))
        right_e.pack(padx=16)

        def _save():
            w = wrong_e.get().strip()
            c = right_e.get().strip()
            if w:
                _pp.add_replacement(w, c)
                if self._postproc:
                    self._postproc.reload()
                self.refresh_dict()
            dialog.destroy()

        ctk.CTkButton(dialog, text=_S.BTN_SAVE, command=_save,
                      font=ctk.CTkFont(F_UI, 12, "bold"),
                      fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER,
                      width=120, height=_CTL_H_DLG).pack(pady=(18, 16))

    # ── 事件处理 ─────────────────────────────────────────────────────────

    def _on_mode_change(self, val: str) -> None:
        self._config.hotkey_mode = val
        save_config(self._config)
        if self._on_hotkey_change:
            self._on_hotkey_change(self._config)

    def set_postproc(self, postproc) -> None:
        """main.py 在 postproc 与 app 均创建完成后调用，注入后处理器引用，
        供查找替换面板增删词条后热重载生效。"""
        self._postproc = postproc

    # ── 状态更新 ─────────────────────────────────────────────────────────

    def set_status(self, text: str, color: str = C_GREEN) -> None:
        def _():
            self._status_label.configure(text=text)
            self._status_dot.configure(text_color=color)
        self.schedule(_)

    def set_model_status(self, ready: bool) -> None:
        def _():
            self._deferred_model_ready = ready
            if hasattr(self, "_model_status"):
                if ready:
                    self._model_status.configure(text=_S.STATUS_OK, text_color=C_GREEN)
                else:
                    self._model_status.configure(text=_S.STATUS_LOAD, text_color=C_TEXT3)
        self.schedule(_)

    def set_recording(self, state: bool) -> None:
        """同步录音按钮状态（可从任意线程调用）。"""
        def _():
            if state:
                self._rec_btn.configure(
                    text=_S.BTN_STOP_REC,
                    fg_color=C_RED,
                    hover_color="#cc1a10",
                )
            else:
                self._rec_btn.configure(
                    text=_S.BTN_RECORD,
                    fg_color=C_ACCENT,
                    hover_color=C_ACCENT_HOVER,
                )
        self.schedule(_)

    def register_own_hwnd(self, hwnd: int) -> None:
        """注册需要排除的自身窗口句柄（如悬浮按钮），避免轮询时误记为外部应用。"""
        if not hasattr(self, "_own_hwnds"):
            self._own_hwnds: set = set()
        self._own_hwnds.add(hwnd)

    def _poll_foreground_window(self) -> None:
        """每 300ms 记录最近一次聚焦的外部窗口，供按钮录音时确定粘贴目标。"""
        try:
            import win32gui
            hwnd = win32gui.GetForegroundWindow()
            own = getattr(self, "_own_hwnds", set()) | {self.winfo_id()}
            if hwnd and hwnd not in own:
                self.last_external_hwnd = hwnd
        except Exception:
            pass
        self.after(300, self._poll_foreground_window)

    def navigate_to(self, key: str) -> None:
        """切换到指定面板并同步导航按钮高亮（可从任意线程调用）。"""
        def _():
            self._switch_panel(key)
            for k, btn in self._nav_buttons.items():
                btn.configure(
                    fg_color=C_ACCENT if k == key else "transparent",
                    text_color=C_SURFACE if k == key else C_TEXT2,
                )
            self._current_panel = key
        self.schedule(_)

    def _toggle_recording(self) -> None:
        if self._on_record_toggle:
            self._on_record_toggle()

    # ── 辅助构建方法 ─────────────────────────────────────────────────────

    @staticmethod
    def _add_section(parent, title: str) -> None:
        ctk.CTkLabel(parent, text=title.upper(),
                     font=ctk.CTkFont(F_UI, 10, "bold"),
                     text_color=C_TEXT3).pack(anchor="w", padx=16, pady=(14, 4))

    @staticmethod
    def _add_row(parent, label: str, sub: str = "", sub_wrap: int = 520) -> ctk.CTkFrame:
        """
        构建一行设置项。
        - 无副标题：固定 50px 高度，右侧控件通过 pady 垂直居中
        - 有副标题：高度自适应内容，避免文字被裁剪
        """
        row = ctk.CTkFrame(parent, fg_color=C_SURFACE, corner_radius=7,
                           border_width=1, border_color=C_BORDER)
        row.pack(fill="x", padx=12, pady=3)
        if not sub:
            row.configure(height=50)
            row.pack_propagate(False)

        left = ctk.CTkFrame(row, fg_color="transparent")
        left.pack(side="left", padx=14, pady=10, fill="y", anchor="w")
        ctk.CTkLabel(left, text=label,
                     font=ctk.CTkFont(F_UI, 13),
                     text_color=C_TEXT).pack(anchor="w")
        if sub:
            ctk.CTkLabel(left, text=sub,
                         font=ctk.CTkFont(F_UI, 11),
                         text_color=C_TEXT2,
                         wraplength=sub_wrap, justify="left").pack(anchor="w", pady=(3, 0))
        return row

    @staticmethod
    def _add_toggle_row(parent, label: str, sub: str = "") -> ctk.CTkSwitch:
        row = ctk.CTkFrame(parent, fg_color=C_SURFACE, corner_radius=7,
                           border_width=1, border_color=C_BORDER)
        row.pack(fill="x", padx=12, pady=3)
        if not sub:
            row.configure(height=50)
            row.pack_propagate(False)

        left = ctk.CTkFrame(row, fg_color="transparent")
        left.pack(side="left", padx=14, pady=10, fill="y", anchor="w")
        ctk.CTkLabel(left, text=label,
                     font=ctk.CTkFont(F_UI, 13),
                     text_color=C_TEXT).pack(anchor="w")
        if sub:
            ctk.CTkLabel(left, text=sub,
                         font=ctk.CTkFont(F_UI, 11),
                         text_color=C_TEXT3,
                         wraplength=520, justify="left").pack(anchor="w", pady=(3, 0))
        sw = ctk.CTkSwitch(row, text="", width=44, onvalue=True, offvalue=False)
        sw.pack(side="right", padx=14, pady=10)
        sw.select()
        return sw

    def update_today_stats(self, sessions: int, total_seconds: float) -> None:
        """每次录音成功后由主线程调用，刷新今日统计标签。"""
        if not hasattr(self, "_today_stats_label"):
            return
        self._today_stats_label.configure(
            text=f"· 今日 {sessions} 次  {_stats_fmt(total_seconds)}"
        )

    def _on_close(self) -> None:
        self.withdraw()

    _SHOW_SIGNAL = Path(__file__).parent.parent.parent / "data" / ".show_signal"

    def _bind_show_message(self) -> None:
        """每 300ms 轮询信号文件，第二个实例写入该文件时执行 deiconify + lift。"""
        if self._SHOW_SIGNAL.exists():
            try:
                self._SHOW_SIGNAL.unlink()
            except OSError:
                pass
            self.deiconify()
            self.lift()
            self.focus_force()
        self.after(300, self._bind_show_message)
