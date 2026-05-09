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
from ..llm import dictionary
from ..stats import today as _stats_today, fmt_duration as _stats_fmt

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
C_BADGE_LLM_BG  = "#d1f5e0"  # "润色"徽章背景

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
    NAV_DICT      = "替换词典"
    NAV_GENERAL   = "基础设置"
    NAV_MODEL     = "语音模型"
    NAV_LLM       = "LLM润色"
    NAV_GUIDE     = "使用指南"
    # 节标题
    SEC_RECORD    = "录音"
    SEC_ADVANCED  = "高级"
    SEC_WHISPER   = "Whisper 模型"
    SEC_API       = "API 配置"
    SEC_POLISH    = "润色设置"
    SEC_SCENES    = "场景提示词"
    # 行标签
    ROW_HOTKEY    = "录音快捷键"
    ROW_MODE      = "触发模式"
    ROW_DEVICE    = "输入设备"
    ROW_MODEL     = "模型大小"
    ROW_COMPUTE   = "计算设备"
    ROW_LANG      = "识别语言"
    ROW_STATUS    = "模型状态"
    ROW_POLISH_ON  = "启用润色"
    ROW_DICT_AUTO  = "词典自动学习"
    ROW_CONFIDENCE = "跳过润色"
    ROW_PROFILE    = "当前配置"
    ROW_URL       = "API URL"
    ROW_LLM_MODEL = "模型名称"
    ROW_KEY       = "API Key"
    # 行副标题
    SUB_MODE      = "PTT = 按住录音  ·  Toggle = 单击切换  ·  Hybrid = 短按切换/长按按住"
    SUB_MODEL     = "修改后重启生效 · large-v3-turbo 速度与准确率最佳平衡"
    SUB_COMPUTE   = "修改后重启生效"
    SUB_LANG      = "修改后重启生效 · 自动识别支持中英文混合"
    SUB_URL       = "兼容任意 OpenAI 协议端点"
    SUB_POLISH_ON  = "需填入 API Key 后生效"
    SUB_DICT_AUTO  = "对比 ASR 与润色结果，自动更新词典"
    SUB_CONFIDENCE = "ASR 置信度足够高时跳过 LLM，降低延迟"
    SUB_MUTE       = "录音能量过低时自动跳过转录"
    ROW_OVERLAY    = "录音悬浮条"
    SUB_OVERLAY    = "录音时显示波形、计时与目标应用名；使用自定义图标时可关闭"
    ROW_BUBBLE     = "说话气泡"
    SUB_BUBBLE     = "转录完成后在悬浮按钮旁短暂显示识别到的文字"
    ROW_FLOAT_BTN  = "悬浮录音按钮"
    SUB_FLOAT_BTN  = "显示悬浮按钮，鼠标单击开始/停止录音"
    ROW_FLOAT_IMG  = "按钮素材库"
    SUB_FLOAT_IMG  = "保存多套图片随时切换，支持 PNG / JPG / GIF 动图"
    BTN_BROWSE     = "选择图片"
    BTN_ADD_IMG    = "＋ 添加"
    BTN_CLEAR_IMG  = "清除"
    BTN_USE_IMG    = "使用"
    BTN_DEL_IMG    = "删除"
    # 按钮
    BTN_RECORD    = "开始录音"
    BTN_STOP_REC  = "停止录音"
    BTN_CLEAR     = "清空"
    BTN_DELETE    = "删除"
    BTN_COPY      = "复制"
    BTN_EDIT      = "编辑"
    BTN_SAVE      = "保存"
    BTN_CANCEL    = "取消"
    BTN_TEST      = "测试"
    BTN_SAVE_CFG  = "保存配置"
    BTN_ADD_RULE  = "＋ 新增规则"
    BTN_RELOAD    = "重新加载"
    BTN_ADD_WORD  = "＋ 添加"
    BTN_EXPORT    = "导出 CSV"
    BTN_CHANGE_HK = "修改"
    BTN_CONFIRM   = "确认"
    # 状态 / 徽章
    STATUS_READY  = "就绪"
    STATUS_LOAD   = "● 加载中…"
    STATUS_OK     = "● 就绪"
    BADGE_LLM     = "润色"
    BADGE_DEFAULT = "默认兜底"
    BADGE_REPORT  = "日报"
    BADGE_MUTE    = "静音误触保护"
    # 对话框标题
    DLG_HOTKEY    = "修改快捷键"
    DLG_ADD_WORD  = "添加词条"
    DLG_SAVE_CFG  = "保存配置"
    DLG_EDIT_RULE = "编辑规则"
    DLG_NEW_RULE  = "新增规则"
    # 消息 / 提示
    MSG_EMPTY_HIST    = "暂无记录"
    MSG_EMPTY_DICT    = "暂无词条，使用润色功能后自动积累"
    MSG_EMPTY_RULES   = "暂无规则，请检查 prompts/app_prompts.yaml"
    MSG_NO_KEY        = "请先填写 API Key"
    MSG_API_OK        = "✓  API 连接正常"
    MSG_CLEAR_HIST    = "确定清空所有历史记录？此操作不可撤销。"
    MSG_NO_KEYWORDS   = "请填写至少一个应用关键词。"
    # 占位符 / 提示文字
    PH_ADD_TAG    = "添加…"
    PH_API_KEY    = "gsk_xxxx…"
    PH_WRONG_WORD = "识别错误词："
    PH_RIGHT_WORD = "正确写法："
    PH_CFG_NAME   = "配置名称："
    HINT_TEMPLATE = "在提示词末尾用 {text} 标记待处理文本的位置"


# ── 导航项 ────────────────────────────────────────────────────────────────────
_NAV_ITEMS = [
    ("general", _S.NAV_GENERAL),
    ("model",   _S.NAV_MODEL),
    ("llm",     _S.NAV_LLM),
    ("dict",    _S.NAV_DICT),
    ("history", _S.NAV_HISTORY),
    ("guide",   _S.NAV_GUIDE),
]


class _TagsWidget(ctk.CTkFrame):
    """
    应用关键词标签输入组件。
    将逗号分隔字符串渲染为可删除的 pill 标签，末尾提供快速添加输入框。
    get() 返回逗号分隔字符串，与 polisher 后端格式兼容。
    """

    def __init__(self, parent, initial: str = "", disabled: bool = False, **kw):
        super().__init__(parent, fg_color="transparent", **kw)
        self._tags: list[str] = [t.strip() for t in initial.split(",") if t.strip()]
        self._disabled = disabled
        self._render()

    def _render(self) -> None:
        for w in self.winfo_children():
            w.destroy()
        for i, tag in enumerate(self._tags):
            pill = ctk.CTkFrame(self, fg_color=C_SURFACE2, corner_radius=10)
            pill.pack(side="left", padx=(0, 4), pady=0)
            ctk.CTkLabel(pill, text=tag,
                         font=ctk.CTkFont(F_UI, 11), text_color=C_TEXT2,
                         ).pack(side="left", padx=(8, 2 if not self._disabled else 8),
                                pady=3)
            if not self._disabled:
                ctk.CTkButton(
                    pill, text="×", width=14, height=14,
                    font=ctk.CTkFont(F_UI, 10, "bold"),
                    fg_color="transparent", text_color=C_TEXT3,
                    hover_color=C_BORDER, corner_radius=7,
                    command=lambda idx=i: self._remove(idx),
                ).pack(side="left", padx=(0, 6), pady=3)
        if not self._disabled:
            self._add_entry = ctk.CTkEntry(
                self, width=72, height=24,
                font=ctk.CTkFont(F_UI, 11),
                placeholder_text=_S.PH_ADD_TAG,
                fg_color=C_SURFACE2, border_color=C_BORDER, text_color=C_TEXT,
            )
            self._add_entry.pack(side="left", padx=2, pady=0)
            self._add_entry.bind("<Return>",    self._on_add)
            self._add_entry.bind("<FocusOut>",  self._on_add)

    def _remove(self, idx: int) -> None:
        self._tags.pop(idx)
        self._render()

    def _on_add(self, _event=None) -> None:
        if not hasattr(self, "_add_entry"):
            return
        val = self._add_entry.get().strip().strip(",")
        if val and val not in self._tags:
            self._tags.append(val)
            self._render()

    def get(self) -> str:
        return ", ".join(self._tags)

    def set(self, value: str) -> None:
        self._tags = [t.strip() for t in value.split(",") if t.strip()]
        self._render()


class VoxFlowApp(ctk.CTk):
    """主窗口：历史记录 + 设置面板。"""

    def __init__(self, config: VoxFlowConfig,
                 on_hotkey_change=None,
                 on_llm_change=None,
                 on_prompt_change=None,
                 on_record_toggle=None,
                 on_float_btn_change=None) -> None:
        super().__init__()

        global F_UI, F_MONO
        F_UI, F_MONO = _detect_fonts()

        self._config              = config
        self._on_hotkey_change    = on_hotkey_change
        self._on_llm_change       = on_llm_change
        self._on_prompt_change    = on_prompt_change
        self._on_record_toggle    = on_record_toggle
        self._on_float_btn_change = on_float_btn_change
        self._polisher              = None
        self._history: list[dict]   = self._load_history()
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
            if key == "dict":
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
            "history": self._build_history_panel,
            "general": self._build_general_panel,
            "model":   self._build_model_panel,
            "llm":     self._build_llm_panel,
            "dict":    self._build_dict_panel,
            "guide":   self._build_guide_panel,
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

        # ── 日报按钮 ──────────────────────────────────────────────────
        ctk.CTkButton(toolbar, text="日报", width=52, height=_CTL_H_SM,
                      font=ctk.CTkFont(F_UI, 11),
                      fg_color=C_SURFACE2, text_color=C_TEXT2,
                      hover_color=C_ACCENT, corner_radius=5,
                      command=self._open_report_dialog).pack(side="right", padx=(0, 4))

        # ── 批量挖掘按钮 ──────────────────────────────────────────────
        ctk.CTkButton(toolbar, text="批量挖掘", width=72, height=_CTL_H_SM,
                      font=ctk.CTkFont(F_UI, 11),
                      fg_color=C_SURFACE2, text_color=C_ACCENT,
                      hover_color=C_ACCENT, corner_radius=5,
                      command=self._batch_mine_dict).pack(side="right", padx=(0, 4))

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

    def add_history(self, text: str, app: str, timestamp: str,
                    raw: str = "", diag: dict = None) -> None:
        """添加历史记录（可从任意线程调用）。"""
        entry = {
            "time": timestamp, "text": text, "app": app,
            "raw": raw,
            "polished": bool(raw and raw != text),
            "diag": diag or {},
        }
        def _():
            self._history.insert(0, entry)
            if len(self._history) > _HISTORY_MAX:
                self._history = self._history[:_HISTORY_MAX]
            self._save_history()
            self._refresh_history()
        self.schedule(_)

    # ── 日报功能 ─────────────────────────────────────────────────────

    _REPORTS_DIR = Path(__file__).parent.parent.parent / "data" / "reports"

    def _get_history_dates(self) -> list[str]:
        """返回历史记录中出现过的日期列表（降序）。"""
        dates = set()
        for item in self._history:
            ts = item.get("time", "")
            if " " in ts:
                dates.add(ts.split(" ", 1)[0])
        return sorted(dates, reverse=True)

    def _get_history_for_date(self, date_str: str) -> list[dict]:
        """返回指定日期的历史条目。"""
        return [item for item in self._history
                if item.get("time", "").startswith(date_str)]

    def _load_report(self, date_str: str) -> str | None:
        """从 data/reports/ 加载已缓存的日报。"""
        path = self._REPORTS_DIR / f"{date_str}.md"
        if path.exists():
            try:
                return path.read_text(encoding="utf-8")
            except Exception:
                pass
        return None

    def _save_report(self, date_str: str, content: str) -> None:
        """保存日报到 data/reports/。"""
        self._REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        (self._REPORTS_DIR / f"{date_str}.md").write_text(content, encoding="utf-8")

    def _open_report_dialog(self) -> None:
        """打开日报生成对话框。"""
        import datetime as _dt

        dates = self._get_history_dates()
        if not dates:
            messagebox.showinfo("日报", "暂无带日期的历史记录。\n请先录音几条后再试。")
            return

        dialog = ctk.CTkToplevel(self)
        dialog.title("📋 日报")
        dialog.geometry("620x520")
        dialog.resizable(True, True)
        dialog.grab_set()
        dialog.lift()

        # 状态
        current_date = [dates[0]]
        date_idx = [0]

        # ── 日期导航 ─────────────────────────────────────────────────
        nav_row = ctk.CTkFrame(dialog, fg_color="transparent")
        nav_row.pack(fill="x", padx=16, pady=(12, 0))

        date_label = ctk.CTkLabel(nav_row, text=current_date[0],
                                   font=ctk.CTkFont(F_UI, 14, "bold"),
                                   text_color=C_TEXT)
        date_label.pack(side="left", padx=(0, 8))

        info_label = ctk.CTkLabel(nav_row, text="",
                                   font=ctk.CTkFont(F_UI, 11),
                                   text_color=C_TEXT3)
        info_label.pack(side="left")

        def _switch_date(delta: int):
            new_idx = date_idx[0] + delta
            if 0 <= new_idx < len(dates):
                date_idx[0] = new_idx
                current_date[0] = dates[new_idx]
                _update_view()

        ctk.CTkButton(nav_row, text="▶", width=32, height=28,
                      font=ctk.CTkFont(F_UI, 12),
                      fg_color=C_SURFACE2, text_color=C_TEXT2,
                      hover_color=C_BORDER, corner_radius=4,
                      command=lambda: _switch_date(1)).pack(side="right", padx=2)
        ctk.CTkButton(nav_row, text="◀", width=32, height=28,
                      font=ctk.CTkFont(F_UI, 12),
                      fg_color=C_SURFACE2, text_color=C_TEXT2,
                      hover_color=C_BORDER, corner_radius=4,
                      command=lambda: _switch_date(-1)).pack(side="right", padx=2)

        # ── 内容区 ───────────────────────────────────────────────────
        txt = ctk.CTkTextbox(dialog, font=ctk.CTkFont(F_MONO, 12),
                              fg_color=C_SURFACE2, border_color=C_BORDER,
                              border_width=1, state="disabled")
        txt.pack(fill="both", expand=True, padx=16, pady=(8, 4))

        # ── 底部按钮 ─────────────────────────────────────────────────
        btn_row = ctk.CTkFrame(dialog, fg_color="transparent")
        btn_row.pack(pady=10)

        def _md_to_plain(md: str) -> str:
            """将 Markdown 轻量转为可读纯文本（保留结构，去除语法符号）。"""
            import re
            s = md
            # 标题：# Title → [Title] 或大写化
            s = re.sub(r'^#{1,2}\s+(.+)$', r'【\1】', s, flags=re.MULTILINE)
            s = re.sub(r'^#{3,6}\s+(.+)$', r'▸ \1', s, flags=re.MULTILINE)
            # 加粗/斜体
            s = re.sub(r'\*\*\*(.+?)\*\*\*', r'\1', s)
            s = re.sub(r'\*\*(.+?)\*\*', r'\1', s)
            s = re.sub(r'\*(.+?)\*', r'\1', s)
            s = re.sub(r'__(.+?)__', r'\1', s)
            s = re.sub(r'_(.+?)_', r'\1', s)
            # 行内代码
            s = re.sub(r'`(.+?)`', r'\1', s)
            # 水平分割线
            s = re.sub(r'^[-*_]{3,}\s*$', '─' * 20, s, flags=re.MULTILINE)
            return s

        def _set_txt(content: str):
            txt.configure(state="normal")
            txt.delete("1.0", "end")
            txt.insert("end", _md_to_plain(content))
            txt.configure(state="disabled")

        def _generate(regenerate: bool = False):
            d = current_date[0]
            items = self._get_history_for_date(d)
            if not items:
                _set_txt("当日无语音记录")
                return

            # 拼接输入
            lines = []
            for item in items:
                ts = item.get("time", "").split(" ", 1)[-1] if " " in item.get("time", "") else item.get("time", "")
                app = item.get("app", "")
                text_content = item.get("text", "")
                lines.append(f"[{ts} · {app}] {text_content}")
            input_text = "\n".join(lines)

            # 估算 token（中文字数 × 0.7）
            est_tokens = int(len(input_text) * 0.7)
            max_ctx = self._config.llm_max_context_tokens
            limit = int(max_ctx * 0.6)

            if est_tokens > limit:
                # 分段摘要
                _set_txt("生成中（分段摘要模式）…")
                def _run_chunked():
                    if not self._polisher:
                        self.schedule(_set_txt, "❌ LLM 未初始化")
                        return
                    # 按行切段，每段不超过 limit tokens
                    chunks = []
                    current_chunk = []
                    current_tokens = 0
                    for line in lines:
                        line_tokens = int(len(line) * 0.7)
                        if current_tokens + line_tokens > limit and current_chunk:
                            chunks.append("\n".join(current_chunk))
                            current_chunk = []
                            current_tokens = 0
                        current_chunk.append(line)
                        current_tokens += line_tokens
                    if current_chunk:
                        chunks.append("\n".join(current_chunk))

                    # 第一轮：各段摘要
                    summaries = []
                    for i, chunk in enumerate(chunks):
                        self.schedule(_set_txt,
                                      f"生成中… 段 {i+1}/{len(chunks)}")
                        s = self._polisher.summarize(chunk)
                        summaries.append(s)

                    # 第二轮：合并摘要
                    self.schedule(_set_txt, "合并摘要…")
                    merged_input = "\n\n---\n\n".join(summaries)
                    final = self._polisher.summarize(merged_input)

                    self.schedule(_set_txt, final)
                    self._save_report(d, final)
                    self.schedule(info_label.configure,
                                  text=f"今日共 {len(items)} 条 · 已生成")

                threading.Thread(target=_run_chunked, daemon=True).start()
            else:
                # 单次摘要
                _set_txt("生成中…")
                def _run():
                    if not self._polisher:
                        self.schedule(_set_txt, "❌ LLM 未初始化")
                        return
                    result = self._polisher.summarize(input_text)
                    self.schedule(_set_txt, result)
                    self._save_report(d, result)
                    self.schedule(info_label.configure,
                                  text=f"今日共 {len(items)} 条 · 已生成")

                threading.Thread(target=_run, daemon=True).start()

        def _update_view():
            d = current_date[0]
            date_label.configure(text=d)
            items = self._get_history_for_date(d)

            # 尝试加载已缓存的日报
            cached = self._load_report(d)
            if cached:
                _set_txt(cached)
                info_label.configure(text=f"今日共 {len(items)} 条 · 已生成")
            else:
                _set_txt("点击「生成日报」开始")
                info_label.configure(
                    text=f"今日共 {len(items)} 条 · 未生成" if items
                    else "当日无语音记录")

        def _copy():
            content = txt.get("1.0", "end").strip()
            if content:
                import pyperclip
                pyperclip.copy(content)

        def _save_md():
            content = txt.get("1.0", "end").strip()
            if not content:
                return
            from tkinter import filedialog
            path = filedialog.asksaveasfilename(
                defaultextension=".md",
                filetypes=[("Markdown", "*.md"), ("文本文件", "*.txt")],
                initialfile=f"日报-{current_date[0]}.md",
            )
            if path:
                Path(path).write_text(content, encoding="utf-8")

        def _save_txt():
            content = txt.get("1.0", "end").strip()
            if not content:
                return
            # 简单去 Markdown 标记
            import re
            plain = re.sub(r'^#{1,6}\s+', '', content, flags=re.MULTILINE)
            plain = re.sub(r'\*\*(.+?)\*\*', r'\1', plain)
            plain = re.sub(r'\*(.+?)\*', r'\1', plain)
            from tkinter import filedialog
            path = filedialog.asksaveasfilename(
                defaultextension=".txt",
                filetypes=[("文本文件", "*.txt")],
                initialfile=f"日报-{current_date[0]}.txt",
            )
            if path:
                Path(path).write_text(plain, encoding="utf-8")

        ctk.CTkButton(btn_row, text="生成日报", command=_generate,
                      font=ctk.CTkFont(F_UI, 12, "bold"),
                      fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER,
                      width=90, height=_CTL_H_DLG).pack(side="left", padx=4)
        ctk.CTkButton(btn_row, text="重新生成",
                      command=lambda: _generate(regenerate=True),
                      font=ctk.CTkFont(F_UI, 11),
                      fg_color=C_SURFACE2, text_color=C_TEXT2,
                      hover_color=C_BORDER,
                      width=80, height=_CTL_H_DLG).pack(side="left", padx=4)
        ctk.CTkButton(btn_row, text="复制", command=_copy,
                      font=ctk.CTkFont(F_UI, 11),
                      fg_color=C_SURFACE2, text_color=C_TEXT2,
                      hover_color=C_BORDER,
                      width=52, height=_CTL_H_DLG).pack(side="left", padx=4)
        ctk.CTkButton(btn_row, text=".md", command=_save_md,
                      font=ctk.CTkFont(F_UI, 11),
                      fg_color=C_SURFACE2, text_color=C_TEXT2,
                      hover_color=C_BORDER,
                      width=40, height=_CTL_H_DLG).pack(side="left", padx=2)
        ctk.CTkButton(btn_row, text=".txt", command=_save_txt,
                      font=ctk.CTkFont(F_UI, 11),
                      fg_color=C_SURFACE2, text_color=C_TEXT2,
                      hover_color=C_BORDER,
                      width=40, height=_CTL_H_DLG).pack(side="left", padx=2)

        _update_view()

    def _batch_mine_dict(self) -> None:
        """后台增量挖掘词典候选，完成后弹出审核对话框。"""
        from ..llm.dictionary import batch_mine, get_mine_watermark, set_mine_watermark

        watermark = get_mine_watermark()
        remaining = len(self._history) - watermark
        if remaining <= 0:
            messagebox.showinfo("批量挖掘", "没有新的历史记录需要挖掘。")
            return

        # 快照：传副本给后台线程，避免主线程并发修改导致异常
        history_snapshot = list(self._history)
        self.set_status(f"挖掘中… 0/{remaining}", C_TEXT3)

        def _run():
            try:
                result = batch_mine(
                    history_snapshot,
                    from_index=watermark,
                    progress_cb=lambda cur, tot: self.schedule(
                        self.set_status, f"挖掘中… {cur}/{tot}", C_TEXT3),
                )
                self.schedule(self._show_mine_review, result)
            except Exception:
                log.exception("批量挖掘后台线程异常")
                self.schedule(self.set_status, "挖掘失败，请查看日志", "#ff3b30")

        threading.Thread(target=_run, daemon=True).start()

    def _show_mine_review(self, result: dict) -> None:
        """弹出挖掘结果审核对话框。"""
        from ..llm.dictionary import add_entry, set_mine_watermark

        pairs = result["pairs"]  # [(wrong, correct, sim, count), ...]
        analyzed = result["analyzed"]
        log.info("批量挖掘完成：分析 %d 条，发现 %d 个候选词对", analyzed, len(pairs))

        if not pairs:
            self.set_status("就绪")
            messagebox.showinfo("批量挖掘",
                                f"分析了 {analyzed} 条记录，未发现新的同音错字。")
            set_mine_watermark(result["new_watermark"])
            return

        self.set_status("就绪")

        dialog = ctk.CTkToplevel(self)
        dialog.title("批量挖掘 — 审核候选词")
        dialog.geometry("520x420")
        dialog.resizable(True, True)
        dialog.grab_set()
        dialog.lift()

        ctk.CTkLabel(dialog,
                     text=f"分析 {analyzed} 条记录，发现 {len(pairs)} 个候选词对",
                     font=ctk.CTkFont(F_UI, 12), text_color=C_TEXT2,
                     ).pack(anchor="w", padx=16, pady=(12, 4))

        # ── 候选列表（带勾选框）───────────────────────────────────────
        list_frame = ctk.CTkScrollableFrame(dialog, fg_color=C_BG)
        list_frame.pack(fill="both", expand=True, padx=12, pady=4)

        # 表头
        header = ctk.CTkFrame(list_frame, fg_color=C_SURFACE2, corner_radius=0, height=28)
        header.pack(fill="x")
        header.pack_propagate(False)
        for col, w in [("", 30), ("识别错误", 120), ("→", 24), ("正确写法", 120),
                       ("相似度", 60), ("次数", 40)]:
            ctk.CTkLabel(header, text=col, width=w,
                         font=ctk.CTkFont(F_UI, 10, "bold"),
                         text_color=C_TEXT3).pack(side="left", padx=4)

        check_vars: list[tuple] = []  # [(BooleanVar, wrong, correct), ...]
        import tkinter as _tk

        for wrong, correct, sim, count in pairs:
            row = ctk.CTkFrame(list_frame, fg_color=C_SURFACE, corner_radius=0, height=32)
            row.pack(fill="x")
            row.pack_propagate(False)

            var = _tk.BooleanVar(value=(sim >= 0.8))  # 高相似度默认勾选
            check_vars.append((var, wrong, correct))

            cb = ctk.CTkCheckBox(row, text="", variable=var, width=24, height=20,
                                 checkbox_width=16, checkbox_height=16)
            cb.pack(side="left", padx=(8, 0))
            ctk.CTkLabel(row, text=wrong, width=120,
                         font=ctk.CTkFont(F_UI, 12),
                         text_color=C_RED).pack(side="left", padx=4)
            ctk.CTkLabel(row, text="→", width=24,
                         font=ctk.CTkFont(F_UI, 11),
                         text_color=C_TEXT3).pack(side="left")
            ctk.CTkLabel(row, text=correct, width=120,
                         font=ctk.CTkFont(F_UI, 12),
                         text_color=C_GREEN).pack(side="left", padx=4)
            ctk.CTkLabel(row, text=f"{sim:.0%}", width=60,
                         font=ctk.CTkFont(F_UI, 11),
                         text_color=C_TEXT2).pack(side="left", padx=4)
            ctk.CTkLabel(row, text=str(count), width=40,
                         font=ctk.CTkFont(F_UI, 11),
                         text_color=C_TEXT2).pack(side="left", padx=4)

        # ── 底部按钮 ───────────────────────────────────────────────────
        btn_row = ctk.CTkFrame(dialog, fg_color="transparent")
        btn_row.pack(pady=10)

        def _confirm():
            added = 0
            for var, wrong, correct in check_vars:
                if var.get():
                    add_entry(wrong, correct)
                    added += 1
            set_mine_watermark(result["new_watermark"])
            dialog.destroy()
            if "dict" in self._panels:
                self.refresh_dict()
            self.set_status(f"已添加 {added} 条词典条目", C_GREEN)

        def _skip():
            set_mine_watermark(result["new_watermark"])
            dialog.destroy()
            self.set_status("就绪")

        ctk.CTkButton(btn_row, text=f"确认入库", command=_confirm,
                      font=ctk.CTkFont(F_UI, 12, "bold"),
                      fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER,
                      width=110, height=_CTL_H_DLG).pack(side="left", padx=6)
        ctk.CTkButton(btn_row, text="跳过本次", command=_skip,
                      font=ctk.CTkFont(F_UI, 12),
                      fg_color=C_SURFACE2, text_color=C_TEXT2,
                      hover_color=C_BORDER,
                      width=80, height=_CTL_H_DLG).pack(side="left", padx=6)

    def _clear_history(self) -> None:
        if not self._history:
            return
        if messagebox.askyesno("清空历史", _S.MSG_CLEAR_HIST, parent=self):
            self._history.clear()
            self._save_history()
            self._refresh_history()

    def _delete_history_item(self, idx: int) -> None:
        if 0 <= idx < len(self._history):
            self._history.pop(idx)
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
            if item.get("polished"):
                ctk.CTkLabel(top, text=_S.BADGE_LLM,
                             font=ctk.CTkFont(F_UI, 10),
                             fg_color=C_BADGE_LLM_BG, corner_radius=4,
                             text_color=C_GREEN, padx=6, pady=1,
                             ).pack(side="left", padx=(4, 0))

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
            diag_parts = []
            if diag.get("asr_ms"):
                diag_parts.append(f"ASR {diag['asr_ms']}ms")
            if diag.get("skipped"):
                skip_reason = diag.get("skip_reason", "")
                diag_parts.append(f"跳过·{skip_reason}" if skip_reason else "润色跳过")
            elif diag.get("llm_ms"):
                reason = diag.get("guard_reason", "")
                diag_parts.append(f"LLM {diag['llm_ms']}ms · {'⚠ ' + reason if reason else '✓'}")
            elif diag.get("guard_reason"):
                diag_parts.append(f"⚠ {diag['guard_reason']}")
            if diag_parts:
                ctk.CTkLabel(inner, text="  ".join(diag_parts),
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

        # 快捷键行：显示当前值 + 修改按钮
        r1 = self._add_row(panel, _S.ROW_HOTKEY)
        kf = ctk.CTkFrame(r1, fg_color="transparent")
        kf.pack(side="right", padx=12)
        self._hotkey_label = ctk.CTkLabel(
            kf, text=self._config.hotkey.upper(),
            font=ctk.CTkFont(F_MONO, 11, "bold"),
            fg_color=C_SURFACE2, corner_radius=5,
            text_color=C_TEXT2, padx=8, pady=3)
        self._hotkey_label.pack(side="left", padx=(0, 8))
        ctk.CTkButton(kf, text=_S.BTN_CHANGE_HK, width=52, height=_CTL_H,
                      font=ctk.CTkFont(F_UI, 11),
                      fg_color=C_SURFACE2, text_color=C_TEXT2,
                      hover_color=C_ACCENT, corner_radius=6,
                      command=self._change_hotkey).pack(side="left")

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

        self._add_section(panel, _S.SEC_ADVANCED)
        self._add_toggle_row(panel, _S.BADGE_MUTE, _S.SUB_MUTE)

        return panel

    def _change_hotkey(self) -> None:
        """弹出对话框，捕获用户按键组合作为新快捷键。"""
        dialog = ctk.CTkToplevel(self)
        dialog.title(_S.DLG_HOTKEY)
        dialog.geometry("340x180")
        dialog.resizable(False, False)
        dialog.grab_set()
        dialog.lift()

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

        # keysym → keyboard 库标准名映射
        _KEYSYM_MAP = {
            "super_l": "windows", "super_r": "windows",
            "win_l":   "windows", "win_r":   "windows",
            "alt_l":   "alt",     "alt_r":   "alt",
            "control_l": "ctrl",  "control_r": "ctrl",
            "shift_l": "shift",   "shift_r":  "shift",
            "return":  "enter",   "escape":   "esc",
            "prior":   "page up", "next":     "page down",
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
            captured["combo"] = combo
            status_var.set(combo.upper().replace("+", " + "))

        dialog.bind("<KeyPress>", _on_keypress)
        dialog.focus_force()

        def _save() -> None:
            if captured["combo"]:
                self._config.hotkey = captured["combo"]
                self._hotkey_label.configure(text=captured["combo"].upper())
                self._hotkey_badge.configure(text=captured["combo"].upper())
                save_config(self._config)
                if self._on_hotkey_change:
                    self._on_hotkey_change(self._config)
            dialog.destroy()

        ctk.CTkButton(dialog, text=_S.BTN_CONFIRM, command=_save,
                      font=ctk.CTkFont(F_UI, 12, "bold"),
                      fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER,
                      width=110, height=_CTL_H_DLG).pack(pady=14)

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

        models = ["tiny", "base", "small", "medium", "large-v3-turbo", "large-v3"]
        r1 = self._add_row(panel, _S.ROW_MODEL, _S.SUB_MODEL)
        self._model_size_menu = ctk.CTkOptionMenu(
            r1, values=models,
            font=ctk.CTkFont(F_UI, 12), height=_CTL_H,
            fg_color=C_SURFACE2, button_color=C_BORDER,
            text_color=C_TEXT, dropdown_fg_color=C_SURFACE,
            command=self._on_model_size_change, width=180,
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

    # ── LLM 润色面板 ─────────────────────────────────────────────────────

    def _build_llm_panel(self) -> ctk.CTkScrollableFrame:
        panel = ctk.CTkScrollableFrame(self._panel_frame, fg_color=C_BG)

        self._add_section(panel, _S.SEC_API)

        # ── 当前配置：下拉切换 + 删除 ──────────────────────────────────────
        rp = self._add_row(panel, _S.ROW_PROFILE)
        pf = ctk.CTkFrame(rp, fg_color="transparent")
        pf.pack(side="right", padx=12)
        profile_names = [p["name"] for p in self._config.llm_profiles] or ["（无配置）"]
        active = self._config.llm_active_profile or profile_names[0]
        self._profile_menu = ctk.CTkOptionMenu(
            pf, values=profile_names,
            font=ctk.CTkFont(F_UI, 12), height=_CTL_H,
            fg_color=C_SURFACE2, button_color=C_BORDER,
            text_color=C_TEXT, dropdown_fg_color=C_SURFACE, width=180,
            command=self._on_profile_select,
        )
        self._profile_menu.set(active)
        self._profile_menu.pack(side="left", padx=(0, 6))
        ctk.CTkButton(pf, text=_S.BTN_DELETE, width=52, height=_CTL_H,
                      font=ctk.CTkFont(F_UI, 11),
                      fg_color=C_SURFACE2, text_color=C_RED,
                      hover_color=C_DELETE_HOVER, corner_radius=6,
                      command=self._delete_profile).pack(side="left")

        # ── API URL ──────────────────────────────────────────────────────
        r4 = self._add_row(panel, _S.ROW_URL, _S.SUB_URL)
        self._url_entry = ctk.CTkEntry(r4, width=270,
                                        font=ctk.CTkFont(F_UI, 12), height=_CTL_H,
                                        fg_color=C_SURFACE2, border_color=C_BORDER,
                                        text_color=C_TEXT)
        self._url_entry.insert(0, self._config.llm_base_url)
        self._url_entry.pack(side="right", padx=12)

        # ── 模型名称 ─────────────────────────────────────────────────────
        r6 = self._add_row(panel, _S.ROW_LLM_MODEL)
        self._model_entry = ctk.CTkEntry(r6, width=270,
                                          font=ctk.CTkFont(F_UI, 12), height=_CTL_H,
                                          fg_color=C_SURFACE2, border_color=C_BORDER,
                                          text_color=C_TEXT)
        self._model_entry.insert(0, self._config.llm_model)
        self._model_entry.pack(side="right", padx=12)

        # ── API Key + 测试 ───────────────────────────────────────────────
        r5 = self._add_row(panel, _S.ROW_KEY)
        kf = ctk.CTkFrame(r5, fg_color="transparent")
        kf.pack(side="right", padx=12)
        self._key_entry = ctk.CTkEntry(kf, width=200, show="•",
                                        font=ctk.CTkFont(F_MONO, 12), height=_CTL_H,
                                        fg_color=C_SURFACE2, border_color=C_BORDER,
                                        text_color=C_TEXT,
                                        placeholder_text=_S.PH_API_KEY)
        if self._config.llm_api_key:
            self._key_entry.insert(0, self._config.llm_api_key)
        self._key_entry.pack(side="left", padx=(0, 6))
        ctk.CTkButton(kf, text=_S.BTN_TEST, width=52, height=_CTL_H,
                      font=ctk.CTkFont(F_UI, 11),
                      fg_color=C_SURFACE2, text_color=C_TEXT2,
                      hover_color=C_GREEN, corner_radius=6,
                      command=self._test_api).pack(side="left")

        # ── 保存按钮（命名后覆盖或新建档案） ──────────────────────────────
        save_row = ctk.CTkFrame(panel, fg_color="transparent")
        save_row.pack(fill="x", padx=12, pady=(4, 0))
        ctk.CTkButton(save_row, text=_S.BTN_SAVE_CFG, width=100, height=_CTL_H,
                      font=ctk.CTkFont(F_UI, 12, "bold"),
                      fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER, corner_radius=6,
                      command=self._save_profile_with_name).pack(side="right", padx=12)

        # ── 润色设置 ──────────────────────────────────────────────────────
        self._add_section(panel, _S.SEC_POLISH)

        r1 = self._add_row(panel, _S.ROW_POLISH_ON, _S.SUB_POLISH_ON)
        self._llm_toggle = ctk.CTkSwitch(r1, text="", width=44,
                                          onvalue=True, offvalue=False,
                                          command=self._on_llm_toggle)
        self._llm_toggle.pack(side="right", padx=14)
        if self._config.llm_enabled:
            self._llm_toggle.select()

        r2 = self._add_row(panel, _S.ROW_DICT_AUTO, _S.SUB_DICT_AUTO)
        sw = ctk.CTkSwitch(r2, text="", width=44, onvalue=True, offvalue=False)
        sw.pack(side="right", padx=14)
        if self._config.dictionary_learning:
            sw.select()

        # 跳过润色档位：label → threshold 映射
        _SKIP_OPTIONS = [
            ("始终润色",       0.0),   # 禁用分流
            ("保守（高置信跳过）", -0.15),
            ("均衡（推荐）",   -0.25),
            ("宽松（大多跳过）", -0.45),
        ]
        _skip_labels  = [o[0] for o in _SKIP_OPTIONS]
        _skip_threshs = {o[0]: o[1] for o in _SKIP_OPTIONS}

        def _thresh_to_label(v: float) -> str:
            """将存储的 threshold 值反查最近档位标签。"""
            return min(_SKIP_OPTIONS, key=lambda o: abs(o[1] - v))[0]

        r_conf = self._add_row(panel, _S.ROW_CONFIDENCE, _S.SUB_CONFIDENCE)
        _skip_menu = ctk.CTkOptionMenu(
            r_conf, values=_skip_labels,
            font=ctk.CTkFont(F_UI, 12), height=_CTL_H,
            fg_color=C_SURFACE2, button_color=C_BORDER,
            text_color=C_TEXT, dropdown_fg_color=C_SURFACE, width=160,
            command=lambda lbl: (
                setattr(self._config, "asr_confidence_threshold", _skip_threshs[lbl]),
                save_config(self._config),
            ),
        )
        _skip_menu.set(_thresh_to_label(self._config.asr_confidence_threshold))
        _skip_menu.pack(side="right", padx=12)

        # ── 场景提示词 ────────────────────────────────────────────────────
        self._add_section(panel, _S.SEC_SCENES)

        self._prompt_rules_frame = ctk.CTkFrame(panel, fg_color="transparent")
        self._prompt_rules_frame.pack(fill="x", padx=12, pady=(0, 4))

        reload_row = ctk.CTkFrame(panel, fg_color="transparent")
        reload_row.pack(fill="x", padx=12, pady=(0, 8))
        ctk.CTkButton(
            reload_row, text=_S.BTN_ADD_RULE, width=110, height=_CTL_H,
            font=ctk.CTkFont(F_UI, 11),
            fg_color=C_ACCENT, text_color=C_SURFACE,
            hover_color=C_ACCENT_HOVER, corner_radius=6,
            command=self._add_prompt_rule,
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            reload_row, text=_S.BTN_RELOAD, width=100, height=_CTL_H,
            font=ctk.CTkFont(F_UI, 11),
            fg_color=C_SURFACE2, text_color=C_TEXT2,
            hover_color=C_ACCENT, corner_radius=6,
            command=self._reload_prompt_rules,
        ).pack(side="left")

        self._refresh_prompt_rules()

        return panel

    def _test_api(self) -> None:
        """后台测试 API 连通性，结果弹窗显示。"""
        api_key  = self._key_entry.get().strip()
        base_url = self._url_entry.get().strip()
        model    = self._model_entry.get().strip()
        if not api_key:
            messagebox.showwarning("未填写 Key", _S.MSG_NO_KEY)
            return

        def _do():
            try:
                from openai import OpenAI
                client = OpenAI(api_key=api_key, base_url=base_url, timeout=10.0)
                # 用最小请求验证连通性
                client.chat.completions.create(
                    model=model,
                    messages=[{"role": "user", "content": "hi"}],
                    max_tokens=1,
                )
                self.after(0, lambda: messagebox.showinfo("测试成功", _S.MSG_API_OK))
            except Exception as e:
                err = str(e)[:200]
                self.after(0, lambda: messagebox.showerror("测试失败", f"连接失败：\n{err}"))

        threading.Thread(target=_do, daemon=True).start()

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
        entries = dictionary.get_all_entries()
        self._dict_count_label.configure(text=f"共 {len(entries)} 条词语替换规则")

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
                dictionary.delete_entry(w)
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
            Path(path).write_text(dictionary.export_csv(), encoding="utf-8-sig")
            messagebox.showinfo("导出完成", f"词典已保存到：\n{path}")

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
            if w and c:
                dictionary.add_entry(w, c)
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

    def _on_llm_toggle(self) -> None:
        self._config.llm_enabled = self._llm_toggle.get()
        save_config(self._config)

    def _on_profile_select(self, name: str) -> None:
        """下拉选择配置档案时，将该档案的字段填入编辑框。"""
        profile = next((p for p in self._config.llm_profiles if p["name"] == name), None)
        if not profile:
            return
        self._url_entry.delete(0, "end");   self._url_entry.insert(0, profile.get("base_url", ""))
        self._key_entry.delete(0, "end");   self._key_entry.insert(0, profile.get("api_key", ""))
        self._model_entry.delete(0, "end"); self._model_entry.insert(0, profile.get("model", ""))
        # 切换激活档案并立即重载客户端
        self._config.llm_active_profile = name
        self._config.llm_base_url = profile.get("base_url", "")
        self._config.llm_api_key  = profile.get("api_key", "")
        self._config.llm_model    = profile.get("model", "")
        save_config(self._config)
        if self._on_llm_change:
            self._on_llm_change(self._config)

    def _save_profile_with_name(self) -> None:
        """弹出命名对话框，覆盖同名配置或新建档案。"""
        current_name = self._profile_menu.get()
        if current_name == "（无配置）":
            current_name = ""

        dialog = ctk.CTkToplevel(self)
        dialog.title(_S.DLG_SAVE_CFG)
        dialog.geometry("320x130")
        dialog.resizable(False, False)
        dialog.grab_set(); dialog.lift()
        ctk.CTkLabel(dialog, text=_S.PH_CFG_NAME,
                     font=ctk.CTkFont(F_UI, 12)).pack(anchor="w", padx=16, pady=(16, 4))
        name_e = ctk.CTkEntry(dialog, width=280, height=_CTL_H,
                               font=ctk.CTkFont(F_UI, 12))
        name_e.pack(padx=16)
        name_e.insert(0, current_name)
        name_e.select_range(0, "end")
        name_e.focus()

        def _do_save():
            name = name_e.get().strip()
            if not name:
                return
            profile = {
                "name":     name,
                "base_url": self._url_entry.get().strip(),
                "api_key":  self._key_entry.get().strip(),
                "model":    self._model_entry.get().strip(),
            }
            # 同名覆盖，否则追加
            existing = next((i for i, p in enumerate(self._config.llm_profiles)
                             if p["name"] == name), None)
            if existing is not None:
                self._config.llm_profiles[existing] = profile
            else:
                self._config.llm_profiles.append(profile)
            self._config.llm_active_profile = name
            self._config.llm_base_url = profile["base_url"]
            self._config.llm_api_key  = profile["api_key"]
            self._config.llm_model    = profile["model"]
            save_config(self._config)
            if self._on_llm_change:
                self._on_llm_change(self._config)
            # 更新下拉菜单
            names = [p["name"] for p in self._config.llm_profiles]
            self._profile_menu.configure(values=names)
            self._profile_menu.set(name)
            dialog.destroy()

        ctk.CTkButton(dialog, text=_S.BTN_SAVE, command=_do_save,
                      font=ctk.CTkFont(F_UI, 12, "bold"),
                      fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER,
                      width=120, height=_CTL_H_DLG).pack(pady=12)
        self.wait_window(dialog)

    def _delete_profile(self) -> None:
        """删除当前激活的配置档案。"""
        name = self._profile_menu.get()
        if not name or name == "（无配置）":
            return
        if not messagebox.askyesno("确认删除", f'确定删除配置「{name}」？', parent=self):
            return
        self._config.llm_profiles = [p for p in self._config.llm_profiles if p["name"] != name]
        # 激活第一个剩余配置
        if self._config.llm_profiles:
            first = self._config.llm_profiles[0]
            self._config.llm_active_profile = first["name"]
            self._config.llm_base_url = first["base_url"]
            self._config.llm_api_key  = first["api_key"]
            self._config.llm_model    = first["model"]
            names = [p["name"] for p in self._config.llm_profiles]
            self._profile_menu.configure(values=names)
            self._profile_menu.set(first["name"])
            self._url_entry.delete(0, "end");   self._url_entry.insert(0, first["base_url"])
            self._key_entry.delete(0, "end");   self._key_entry.insert(0, first["api_key"])
            self._model_entry.delete(0, "end"); self._model_entry.insert(0, first["model"])
        else:
            self._config.llm_active_profile = ""
            self._profile_menu.configure(values=["（无配置）"])
            self._profile_menu.set("（无配置）")
        save_config(self._config)
        if self._on_llm_change:
            self._on_llm_change(self._config)

    # ── 使用指南面板 ──────────────────────────────────────────────────────

    def _build_guide_panel(self) -> ctk.CTkScrollableFrame:
        """解释所有隐性设置、阈值、分流规则和词典工作原理。"""
        panel = ctk.CTkScrollableFrame(self._panel_frame, fg_color=C_BG)

        def _card(text: str) -> None:
            card = ctk.CTkFrame(panel, fg_color=C_SURFACE, corner_radius=7,
                                border_width=1, border_color=C_BORDER)
            card.pack(fill="x", padx=12, pady=3)
            ctk.CTkLabel(card, text=text, justify="left", anchor="w",
                         font=ctk.CTkFont(F_UI, 12), text_color=C_TEXT,
                         wraplength=510).pack(anchor="w", padx=14, pady=10)

        def _mono_card(text: str) -> None:
            card = ctk.CTkFrame(panel, fg_color=C_SURFACE2, corner_radius=7,
                                border_width=1, border_color=C_BORDER)
            card.pack(fill="x", padx=12, pady=3)
            ctk.CTkLabel(card, text=text, justify="left", anchor="w",
                         font=ctk.CTkFont(F_MONO, 11), text_color=C_TEXT2,
                         wraplength=0).pack(anchor="w", padx=14, pady=10)

        def _kv_rows(rows: list[tuple[str, str]]) -> None:
            card = ctk.CTkFrame(panel, fg_color=C_SURFACE, corner_radius=7,
                                border_width=1, border_color=C_BORDER)
            card.pack(fill="x", padx=12, pady=3)
            for i, (key, val) in enumerate(rows):
                r = ctk.CTkFrame(card, fg_color=C_SURFACE if i % 2 == 0 else C_BG,
                                 corner_radius=4)
                r.pack(fill="x", padx=4, pady=1)
                ctk.CTkLabel(r, text=key, justify="left", anchor="w",
                             font=ctk.CTkFont(F_UI, 12), text_color=C_TEXT,
                             width=160).pack(side="left", padx=(10, 4), pady=6)
                ctk.CTkLabel(r, text=val, justify="left", anchor="w",
                             font=ctk.CTkFont(F_UI, 12), text_color=C_TEXT2,
                             wraplength=320).pack(side="left", padx=(4, 10), pady=6)

        # ── 快速上手 ──────────────────────────────────────────────────────
        self._add_section(panel, "快速上手")
        _card(
            "完整流程：\n"
            "录音  →  Whisper ASR 转录  →  分流判断  →  LLM 润色  →  注入光标位置\n\n"
            "分流判断通过（ASR 置信度高且无词典错误词）时直接输出，不调用 LLM，"
            "延迟通常低于 100 ms。历史记录面板每条结果均携带诊断字段，"
            "可用于排查识别质量或润色问题。"
        )

        # ── 录音 ──────────────────────────────────────────────────────────
        self._add_section(panel, "录音")
        _kv_rows([
            ("最长单次录音",      "60 秒，超出自动截断（环形缓冲区）"),
            ("最短有效录音",      "0.3 秒，低于此长度静默丢弃，不触发 ASR"),
            ("静音误触保护 RMS",  "默认 0.01，能量低于此值时跳过转录（可在设置中开关）"),
            ("触发模式 PTT",      "按住录音，松手即停，适合短句"),
            ("触发模式 Toggle",   "单击开始 / 再次单击停止，适合长段口述"),
            ("触发模式 Hybrid",   "短按（< 500 ms）= Toggle，长按（≥ 500 ms）= PTT"),
        ])

        # ── ASR 识别 ──────────────────────────────────────────────────────
        self._add_section(panel, "ASR 识别")
        _kv_rows([
            ("启动预热",        "启动时自动转录 0.5 秒静音，消除首次 CUDA kernel 编译延迟"),
            ("语言设置",        "None = 自动识别，支持中英文混合；修改后需重启生效"),
            ("标点规范化",      "ASR 输出阶段自动将 ,?!:;() 转为 ，？！：；（），小数点保留"),
            ("模型 tiny",       "极快 / ~1 GB 显存，准确率一般，适合低配设备"),
            ("模型 large-v3-turbo", "快 / ~3 GB 显存，速度与准确率最佳平衡 ★ 推荐"),
            ("模型 large-v3",   "较慢 / ~6 GB 显存，最高准确率，显存充裕时选用"),
        ])

        # ── LLM 润色 & 分流 ───────────────────────────────────────────────
        self._add_section(panel, "LLM 润色 & 分流")
        _card("分流判断按以下顺序执行，命中即停止：")
        _mono_card(
            "  1. LLM 未启用 / 无 API Key           →  直接输出\n"
            "  2. 文本长度 < 8 字                   →  直接输出\n"
            "  3. 词典命中已知错误词                →  强制进 LLM（忽略置信度）\n"
            "  4. avg_logprob < 阈值（默认 −0.25）  →  进 LLM\n"
            "  5. avg_logprob ≥ 阈值                →  直接输出（跳过 LLM）"
        )
        _card("avg_logprob 是 Whisper 对自身识别结果的置信度，越接近 0 越确定：")
        _mono_card(
            "  > −0.15          极高置信（安静环境、发音清晰）\n"
            "  −0.15 ~ −0.25   正常置信  ← 推荐阈值区间\n"
            "  −0.25 ~ −0.45   中等置信（有噪音或口音）\n"
            "  < −0.45          低置信（嘈杂或含糊，建议进 LLM）"
        )
        _kv_rows([
            ("分流阈值",    "默认 −0.25，在「LLM润色 → 润色设置 → 分流灵敏度」滑块调整"),
            ("最小文本长度", "8 字，低于此长度不调用 LLM"),
            ("LLM 超时",   "默认 10 秒，超时后自动回退原文；可在 API 配置中修改"),
        ])

        # ── Guard 防护规则 ────────────────────────────────────────────────
        self._add_section(panel, "Guard 防护规则")
        _card(
            "LLM 输出经过质量检测，不通过则自动回退原文。"
            "历史记录中的 guard_reason 字段记录具体原因："
        )
        _kv_rows([
            ("答题格式",   "输出以「好的/当然/Sure/Of course」等开头，模型把 Prompt 当成了问题"),
            ("过度扩写",   "输出长度超过原文 1.35 倍，模型自行补充了大量无关内容"),
            ("覆盖率低",   "原文字符在输出中出现率低于 60%，输出内容与原文严重偏离"),
            ("空输出",     "LLM 返回 content = null（GLM 等模型偶发），直接回退"),
            ("请求失败",   "网络超时 / 鉴权失败 / 服务端错误，回退并在日志记录原因"),
        ])

        # ── 替换词典 ──────────────────────────────────────────────────────
        self._add_section(panel, "替换词典")
        _card("自动学习流程：")
        _mono_card(
            "  ① 每次润色成功（LLM 结果 ≠ ASR 原文）后触发 diff 分析\n"
            "  ② 词级 difflib 提取替换片段 → (错误词, 正确词) 候选对\n"
            "  ③ 写入候选池 candidates，计数 +1\n"
            "  ④ 同一错误词出现 ≥ 2 次 → 升级为正式词条（持久化到 dictionary.json）\n\n"
            "  正式词条的两个作用：\n"
            "    · ASR 侧  — 注入 initial_prompt，引导 Whisper 优先识别正确词形\n"
            "    · 分流侧  — 命中错误词时强制进 LLM，不受置信度阈值影响"
        )
        _kv_rows([
            ("升级阈值",     "2 次，可在 config.yaml 中修改 dictionary_min_freq"),
            ("候选过滤条件", "词长 2–8 字；长度比 0.5–2.0x；排除纯标点/数字；仅保留同音错字（拼音相似度 ≥ 0.6）"),
            ("最大词条长度", "8 字，超长片段不记录，防止误学整句"),
            ("注入上限",     "取前 50 条词条注入 ASR initial_prompt，格式：「以下是常见词汇：词1、词2…」"),
            ("历史上限",     "最近 2000 条历史记录，超出后滚动丢弃最旧条目"),
        ])

        # ── 批量挖掘 ──────────────────────────────────────────────────────
        self._add_section(panel, "批量挖掘")
        _card(
            "批量挖掘对历史记录做全量 diff 分析，找出自动学习遗漏的高频同音错误，"
            "适合定期清理词典盲区。入口：词典面板工具栏 → 「批量挖掘」按钮。"
        )
        _mono_card(
            "  1. 从上次水印位置开始增量扫描历史（不重复分析已处理条目）\n"
            "  2. 按 (错误词, 正确词) 聚合，统计出现次数和最大拼音相似度\n"
            "  3. 弹出复核弹窗：相似度 ≥ 0.8 的候选默认勾选\n"
            "  4. 用户确认后批量写入词典，同时更新水印"
        )
        _kv_rows([
            ("增量机制",   "水印记录最后处理到的历史位置，重复点击只分析新增记录，速度恒定"),
            ("默认勾选",   "拼音相似度 ≥ 0.8 的候选自动打钩，低于此值需手动确认"),
            ("与自动学习的关系", "自动学习只从「当次 LLM 润色对」里学；批量挖掘从所有历史 raw/polished 对里学，捕获更多遗漏词"),
        ])

        # ── 日报 ──────────────────────────────────────────────────────────
        self._add_section(panel, "日报")
        _card(
            "日报对指定日期的所有录音文字做 AI 汇总，按主题归类输出 Markdown 格式摘要。"
            "入口：历史记录面板工具栏 → 「日报」按钮。"
        )
        _kv_rows([
            ("日期导航",   "弹窗内左右箭头在有记录的日期之间切换，空白日期自动跳过"),
            ("缓存机制",   "生成结果保存至 data/reports/YYYY-MM-DD.md，重复打开同一天直接读缓存"),
            ("长文分块",   "当日记录 token 数超过上下文窗口 60% 时自动分块：先各块独立摘要，再合并生成最终报告"),
            ("自定义提示词", "在 LLM润色 → 场景提示词 中添加 apps 字段为 _report 的规则即可覆盖默认日报 Prompt"),
            ("导出",       "支持另存为 .md 或 .txt 文件"),
            ("依赖条件",   "需启用 LLM 并配置有效 API Key，否则生成按钮置灰"),
        ])

        # ── 诊断代码速查 ──────────────────────────────────────────────────
        self._add_section(panel, "诊断代码速查")
        _card("历史记录每条结果均携带诊断字段（点击条目展开查看）：")
        _kv_rows([
            ("asr_ms",          "Whisper 转录耗时（毫秒）"),
            ("llm_ms = 0",      "本次未调用 LLM"),
            ("llm_ms > 0",      "LLM API 往返耗时（毫秒），含网络延迟"),
            ("skipped = True",  "未调用 LLM，skip_reason 说明原因"),
            ("skip_reason: 高置信度",   "ASR 置信度超阈值，分流跳过"),
            ("skip_reason: 文本过短",   "文本 < 8 字，不值得润色"),
            ("skip_reason: 配置未启用", "LLM 功能关闭或未配置 API Key"),
            ("guard_reason 为空",       "润色通过，使用 LLM 结果"),
            ("guard_reason 非空",       "LLM 结果被 Guard 拒绝，已回退原文"),
        ])

        # ── 悬浮录音按钮 ──────────────────────────────────────────────────
        self._add_section(panel, "悬浮录音按钮")
        _card(
            "悬浮按钮是快捷键的鼠标替代方案，两者可同时使用、互不干扰。\n\n"
            "启用方式：基础设置 → 录音 → 悬浮录音按钮 开关打开后，按钮会出现在屏幕右侧。\n"
            "录音控制：单击开始录音，再次单击停止。录音时按钮变红，同时显示波形悬浮条。\n"
            "移动位置：按住按钮拖拽到屏幕任意位置，重启后自动恢复上次位置。"
        )
        _kv_rows([
            ("焦点保护",   "采用 WS_EX_NOACTIVATE，点击悬浮按钮不会抢走目标应用的输入焦点，"
                           "录音结束后文字仍注入到点击前聚焦的窗口"),
            ("输出方式",   "与快捷键触发相同，使用 typer 还原焦点后注入（非剪贴板模式）"),
            ("应用识别",   "点击瞬间记录前台窗口，即使点击后 VoxFlow 成为前台也能正确识别目标"),
        ])
        _card("素材库：可保存多套图片随时切换。")
        _kv_rows([
            ("添加图片",   "点击「＋ 添加」选择 PNG / JPG / GIF 文件，添加后自动激活"),
            ("切换素材",   "列表中点击「使用」立即切换，高亮条目为当前激活素材"),
            ("删除素材",   "点击「删除」从列表中移除；若该素材正在使用，自动回退内置设计"),
            ("内置设计",   "无自定义图片时使用代码绘制的白色圆形麦克风图标，不依赖外部文件"),
            ("GIF 动图",   "空闲时循环播放帧动画；录音时暂停动画，圆形外圈变红色脉冲环"),
            ("图片裁剪",   "任意尺寸图片自动裁成圆形并缩放至 52×52px 显示，无需提前处理"),
        ])

        ctk.CTkFrame(panel, fg_color="transparent", height=16).pack()
        return panel

    def set_polisher(self, polisher) -> None:
        """main.py 在 polisher 和 app 均创建完成后调用，将 polisher 注入 UI。"""
        self._polisher = polisher
        # 此时 _build_llm_panel 已执行但 polisher 尚未注入，需刷新一次规则列表
        if hasattr(self, "_prompt_rules_frame"):
            self._refresh_prompt_rules()

    def _refresh_prompt_rules(self) -> None:
        """重建场景提示词列表控件。"""
        for w in self._prompt_rules_frame.winfo_children():
            w.destroy()
        rules = self._polisher.rules if self._polisher else []
        if not rules:
            ctk.CTkLabel(
                self._prompt_rules_frame,
                text=_S.MSG_EMPTY_RULES,
                font=ctk.CTkFont(F_UI, 12), text_color=C_TEXT3,
            ).pack(anchor="w", padx=4, pady=8)
            return
        for idx, rule in enumerate(rules):
            name     = rule.get("name", "")
            apps_str = rule.get("apps", "")
            is_default = apps_str.strip().lower() == "default"
            is_system  = apps_str.strip().startswith("_")   # 内部系统规则（如 _report）
            preview  = name or apps_str[:40]

            card = ctk.CTkFrame(
                self._prompt_rules_frame,
                fg_color=C_SURFACE, corner_radius=7,
                border_width=1, border_color=C_BORDER,
            )
            card.pack(fill="x", pady=2)

            # btn_frame 必须在 left 之前 pack，否则 expand=True 的 left 会占满所有空间
            btn_frame = ctk.CTkFrame(card, fg_color="transparent")
            btn_frame.pack(side="right", padx=10, pady=8)

            left = ctk.CTkFrame(card, fg_color="transparent")
            left.pack(side="left", padx=12, pady=8, fill="both", expand=True)
            ctk.CTkLabel(left, text=preview,
                         font=ctk.CTkFont(F_UI, 13),
                         text_color=C_TEXT, anchor="w").pack(anchor="w")
            # 关键词标签展示（只读）——用 Frame 包裹保证垂直居中
            tag_row = ctk.CTkFrame(left, fg_color="transparent")
            tag_row.pack(anchor="w", pady=(4, 0))
            if is_default:
                ctk.CTkLabel(tag_row, text=_S.BADGE_DEFAULT,
                             font=ctk.CTkFont(F_UI, 10),
                             fg_color=C_SURFACE2, corner_radius=6,
                             text_color=C_TEXT3, padx=6, pady=2,
                             ).pack(side="left")
            elif is_system:
                ctk.CTkLabel(tag_row, text=_S.BADGE_REPORT,
                             font=ctk.CTkFont(F_UI, 10),
                             fg_color=C_SURFACE2, corner_radius=6,
                             text_color=C_TEXT3, padx=6, pady=2,
                             ).pack(side="left")
            else:
                _TagsWidget(tag_row, initial=apps_str, disabled=True).pack(side="left")
            ctk.CTkButton(
                btn_frame, text=_S.BTN_EDIT, width=52, height=_CTL_H_SM,
                font=ctk.CTkFont(F_UI, 11),
                fg_color=C_SURFACE2, text_color=C_TEXT2,
                hover_color=C_ACCENT, corner_radius=5,
                command=lambda r=rule, i=idx: self._edit_prompt_rule(r, i),
            ).pack(side="left", padx=(0, 4))
            if not is_default and not is_system:
                ctk.CTkButton(
                    btn_frame, text=_S.BTN_DELETE, width=52, height=_CTL_H_SM,
                    font=ctk.CTkFont(F_UI, 11),
                    fg_color=C_SURFACE2, text_color=C_RED,
                    hover_color=C_DELETE_HOVER, corner_radius=5,
                    command=lambda i=idx: self._delete_prompt_rule(i),
                ).pack(side="left")

    def _rule_dialog(self, title: str, rule: dict) -> "dict | None":
        """
        通用规则编辑对话框。返回已填写字段的字典，用户取消则返回 None。
        由于 Tkinter 没有阻塞式自定义对话框，这里用 grab_set + wait_window 实现同步等待。
        """
        result: list[dict | None] = [None]

        dialog = ctk.CTkToplevel(self)
        dialog.title(title)
        dialog.geometry("540x460")
        dialog.resizable(True, True)
        dialog.grab_set()
        dialog.lift()

        is_default = rule.get("apps", "").strip().lower() == "default"
        is_system  = rule.get("apps", "").strip().startswith("_")

        # ── 字段行辅助 ────────────────────────────────────────────────────
        def _field_row(parent, label_text):
            row = ctk.CTkFrame(parent, fg_color="transparent")
            row.pack(fill="x", padx=16, pady=(6, 0))
            ctk.CTkLabel(row, text=label_text, width=72,
                         font=ctk.CTkFont(F_UI, 12), text_color=C_TEXT2,
                         anchor="w").pack(side="left")
            entry = ctk.CTkEntry(row, height=_CTL_H,
                                 font=ctk.CTkFont(F_UI, 12),
                                 fg_color=C_SURFACE2, border_color=C_BORDER,
                                 text_color=C_TEXT)
            entry.pack(side="left", fill="x", expand=True)
            return entry

        name_entry = _field_row(dialog, "名称")
        name_entry.insert(0, rule.get("name", ""))

        if is_default or is_system:
            apps_tags = None   # 默认兜底规则和系统规则无需应用关键词
        else:
            apps_row = ctk.CTkFrame(dialog, fg_color="transparent")
            apps_row.pack(fill="x", padx=16, pady=(6, 0))
            ctk.CTkLabel(apps_row, text="应用关键词", width=72,
                         font=ctk.CTkFont(F_UI, 12), text_color=C_TEXT2,
                         anchor="w").pack(side="left")
            apps_tags = _TagsWidget(
                apps_row,
                initial=rule.get("apps", ""),
                disabled=False,
            )
            apps_tags.pack(side="left", fill="x", expand=True, padx=(8, 0))

        ctk.CTkLabel(dialog, text="提示词",
                     font=ctk.CTkFont(F_UI, 12), text_color=C_TEXT2,
                     anchor="w").pack(anchor="w", padx=16, pady=(10, 2))
        txt = ctk.CTkTextbox(dialog, font=ctk.CTkFont(F_MONO, 12),
                              fg_color=C_SURFACE2, border_color=C_BORDER,
                              border_width=1)
        txt.pack(fill="both", expand=True, padx=16, pady=(0, 4))
        txt.insert("end", rule.get("prompt", ""))

        ctk.CTkLabel(dialog,
                     text=_S.HINT_TEMPLATE,
                     font=ctk.CTkFont(F_UI, 10), text_color=C_TEXT3,
                     ).pack(anchor="w", padx=16)

        btn_row = ctk.CTkFrame(dialog, fg_color="transparent")
        btn_row.pack(pady=10)

        def _save() -> None:
            result[0] = {
                "name":   name_entry.get().strip(),
                "icon":   rule.get("icon", ""),   # 保留原有图标字段，不在 UI 中暴露
                "apps":   rule.get("apps", "") if (is_default or is_system) else apps_tags.get(),
                "prompt": txt.get("1.0", "end").rstrip("\n"),
            }
            dialog.destroy()

        ctk.CTkButton(btn_row, text=_S.BTN_SAVE, command=_save,
                      font=ctk.CTkFont(F_UI, 12, "bold"),
                      fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER,
                      width=110, height=_CTL_H_DLG).pack(side="left", padx=6)
        ctk.CTkButton(btn_row, text=_S.BTN_CANCEL, command=dialog.destroy,
                      font=ctk.CTkFont(F_UI, 12),
                      fg_color=C_SURFACE2, text_color=C_TEXT2,
                      hover_color=C_BORDER,
                      width=80, height=_CTL_H_DLG).pack(side="left", padx=6)

        self.wait_window(dialog)
        return result[0]

    def _edit_prompt_rule(self, rule: dict, idx: int) -> None:
        """弹出对话框，编辑单条规则的所有字段（名称、图标、关键词、提示词）。"""
        data = self._rule_dialog(f"{_S.DLG_EDIT_RULE} — {rule.get('name', '')}", rule)
        if data and self._polisher:
            self._polisher.update_rule(idx, **data)
            self._refresh_prompt_rules()

    def _add_prompt_rule(self) -> None:
        """弹出对话框，新增一条规则（插入在 default 之前）。"""
        data = self._rule_dialog(_S.DLG_NEW_RULE, {
            "name": "", "icon": "", "apps": "", "prompt": "{text}",
        })
        if data and self._polisher:
            if not data["apps"]:
                from tkinter import messagebox
                messagebox.showwarning("缺少关键词", _S.MSG_NO_KEYWORDS, parent=self)
                return
            self._polisher.add_rule(**data)
            self._refresh_prompt_rules()

    def _delete_prompt_rule(self, idx: int) -> None:
        """确认后删除指定规则。"""
        from tkinter import messagebox
        rules = self._polisher.rules if self._polisher else []
        name = rules[idx].get("name", f"规则 {idx}") if idx < len(rules) else f"规则 {idx}"
        if messagebox.askyesno("确认删除", f'确定删除规则「{name}」？\n此操作不可撤销。', parent=self):
            if self._polisher:
                self._polisher.delete_rule(idx)
            self._refresh_prompt_rules()

    def _reload_prompt_rules(self) -> None:
        """从 app_prompts.yaml 重新加载规则并刷新列表。"""
        if self._on_prompt_change:
            self._on_prompt_change()
        self._refresh_prompt_rules()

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
    def _add_row(parent, label: str, sub: str = "") -> ctk.CTkFrame:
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
                         text_color=C_TEXT3,
                         wraplength=520, justify="left").pack(anchor="w", pady=(3, 0))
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
