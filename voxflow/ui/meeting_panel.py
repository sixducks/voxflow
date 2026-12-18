from __future__ import annotations

import logging
import threading
from tkinter import filedialog, messagebox

import customtkinter as ctk

from ..meeting.service import (
    MeetingBusyError,
    format_time,
    render_text,
    speaker_name,
    speaker_sort_key,
)

log = logging.getLogger(__name__)

# Keep this feature aligned with the incumbent palette in ui/app.py.
_BG = "#f5f5f7"
_SURFACE = "#ffffff"
_SURFACE2 = "#f2f2f7"
_BORDER = "#d1d1d6"
_TEXT = "#1c1c1e"
_TEXT2 = "#6c6c70"
_TEXT3 = "#6c6c70"
_ACCENT = "#007aff"
_ACCENT_HOVER = "#0062cc"
_GREEN = "#34c759"
_RED = "#ff3b30"
_DELETE_HOVER = "#ffe5e5"


class MeetingPanel(ctk.CTkFrame):
    """File-to-transcript workflow embedded in the existing VoxFlow window."""

    _SPEAKER_OPTIONS = ["自动判断", "2 人", "3 人", "4 人", "5 人", "6 人"]

    def __init__(self, master, *, host, service, ui_font: str, mono_font: str) -> None:
        super().__init__(master, fg_color=_BG)
        self._host = host
        self._service = service
        self._ui_font = ui_font
        self._mono_font = mono_font
        self._current_id: str | None = None
        self._record: dict | None = None
        self._choice_to_id: dict[str, str] = {}
        self._speaker_entries: dict[str, object] = {}

        self._build_toolbar()
        self._body = ctk.CTkScrollableFrame(
            self, fg_color=_BG, scrollbar_button_color=_BORDER,
        )
        self._body.pack(fill="both", expand=True, pady=(0, 4))

        records = self._records()
        if records:
            self._current_id = records[0]["id"]
        self.refresh()

    def _build_toolbar(self) -> None:
        toolbar = ctk.CTkFrame(self, fg_color=_BG)
        toolbar.pack(fill="x", padx=14, pady=(10, 4))

        self._file_btn = ctk.CTkButton(
            toolbar, text="选择会议文件", width=112, height=30,
            font=ctk.CTkFont(self._ui_font, 12, "bold"),
            fg_color=_ACCENT, hover_color=_ACCENT_HOVER,
            command=self._choose_file,
        )
        self._file_btn.pack(side="left")

        ctk.CTkLabel(
            toolbar, text="人数", font=ctk.CTkFont(self._ui_font, 11),
            text_color=_TEXT3,
        ).pack(side="left", padx=(12, 4))
        self._speaker_menu = ctk.CTkOptionMenu(
            toolbar, values=self._SPEAKER_OPTIONS,
            width=96, height=30,
            font=ctk.CTkFont(self._ui_font, 11),
            fg_color=_SURFACE2, button_color=_BORDER,
            text_color=_TEXT, dropdown_fg_color=_SURFACE,
        )
        self._speaker_menu.set("自动判断")
        self._speaker_menu.pack(side="left")

        self._history_menu = ctk.CTkOptionMenu(
            toolbar, values=["暂无会议"],
            width=180, height=30,
            font=ctk.CTkFont(self._ui_font, 11),
            fg_color=_SURFACE2, button_color=_BORDER,
            text_color=_TEXT2, dropdown_fg_color=_SURFACE,
            command=self._select_record,
        )
        self._history_menu.pack(side="right")

    def _records(self) -> list[dict]:
        return self._service.list_records() if self._service else []

    def _expected_speakers(self) -> int | None:
        label = self._speaker_menu.get()
        return int(label.split()[0]) if label != "自动判断" else None

    def _choose_file(self) -> None:
        if not self._service:
            messagebox.showerror("会议转写", "会议转写服务未初始化。", parent=self._host)
            return
        try:
            self._flush_speaker_names()
        except Exception:
            return
        path = filedialog.askopenfilename(
            parent=self._host,
            title="选择会议录音或视频",
            filetypes=[
                ("会议媒体", " ".join(f"*{ext}" for ext in sorted(self._service.supported_extensions))),
                ("所有文件", "*.*"),
            ],
        )
        if path:
            self._start(path)

    def _callbacks(self) -> dict:
        return {
            "on_progress": lambda meeting_id, progress, detail: self._host.schedule(
                self._progress_changed, meeting_id, progress, detail,
            ),
            "on_done": lambda record: self._host.schedule(self._finished, record),
            "on_error": lambda record: self._host.schedule(self._failed, record),
        }

    def _start(self, path: str) -> None:
        try:
            record = self._service.start(
                path,
                expected_speakers=self._expected_speakers(),
                **self._callbacks(),
            )
            self._current_id = record["id"]
            self._record = record
            self.refresh()
        except (MeetingBusyError, ValueError, FileNotFoundError) as exc:
            messagebox.showwarning("无法开始处理", str(exc), parent=self._host)
        except Exception as exc:
            log.exception("启动会议转写失败")
            messagebox.showerror("无法开始处理", str(exc), parent=self._host)

    def _retry(self) -> None:
        if not self._current_id:
            return
        try:
            self._record = self._service.retry(
                self._current_id, **self._callbacks(),
            )
            self.refresh()
        except (MeetingBusyError, ValueError, FileNotFoundError) as exc:
            messagebox.showwarning("无法重新处理", str(exc), parent=self._host)
        except Exception as exc:
            log.exception("重新处理会议失败")
            messagebox.showerror("无法重新处理", str(exc), parent=self._host)

    def _progress_changed(self, meeting_id: str, _progress: int, _detail: str) -> None:
        if meeting_id == self._current_id:
            self._record = self._service.get_record(meeting_id)
            self.refresh()

    def _finished(self, record: dict) -> None:
        if self._current_id == record["id"]:
            self._record = record
        self._host.set_status("会议转写完成", _GREEN)
        self.refresh()

    def _failed(self, record: dict) -> None:
        if self._current_id == record["id"]:
            self._record = record
        self._host.set_status("会议转写失败", _RED)
        self.refresh()

    def _select_record(self, label: str) -> None:
        meeting_id = self._choice_to_id.get(label)
        if meeting_id:
            try:
                self._flush_speaker_names()
            except Exception:
                self.refresh()
                return
            self._current_id = meeting_id
            self._record = self._service.get_record(meeting_id)
            self.refresh()

    def _delete(self) -> None:
        record = self._record
        if not record:
            return
        if not messagebox.askyesno(
            "删除会议",
            f"确定删除“{record.get('title', '会议')}”的转写和本地音频副本？\n"
            "原始文件不会被删除。",
            parent=self._host,
        ):
            return
        try:
            self._service.stop_playback()
            self._service.delete(record["id"])
            records = self._records()
            self._current_id = records[0]["id"] if records else None
            self._record = records[0] if records else None
            self.refresh()
        except Exception as exc:
            log.exception("删除会议失败")
            messagebox.showerror("删除失败", str(exc), parent=self._host)

    def _rename_speaker(self, meeting_id: str, speaker: str, entry) -> None:
        if not meeting_id:
            return
        try:
            updated = self._service.rename_speaker(meeting_id, speaker, entry.get())
            saved_name = speaker_name(updated, speaker)
            if entry.get() != saved_name:
                entry.delete(0, "end")
                entry.insert(0, saved_name)
            if self._current_id == meeting_id:
                self._record = updated
                self._fill_transcript()
        except Exception as exc:
            log.exception("说话人改名失败")
            messagebox.showerror("保存姓名失败", str(exc), parent=self._host)

    def _flush_speaker_names(self) -> None:
        meeting_id = self._current_id
        if not meeting_id or not self._speaker_entries:
            return
        try:
            updated = None
            for speaker, entry in list(self._speaker_entries.items()):
                if entry.winfo_exists():
                    updated = self._service.rename_speaker(
                        meeting_id, speaker, entry.get(),
                    )
            if updated is not None and self._current_id == meeting_id:
                self._record = updated
                self._fill_transcript()
        except Exception as exc:
            log.exception("自动保存说话人姓名失败")
            messagebox.showerror("保存姓名失败", str(exc), parent=self._host)
            raise

    def _play_speaker(self, speaker: str) -> None:
        meeting_id = self._current_id
        if not meeting_id:
            return

        def _play():
            try:
                self._service.play_speaker(meeting_id, speaker)
            except Exception as exc:
                self._host.schedule(self._show_playback_error, str(exc))

        threading.Thread(target=_play, daemon=True, name="meeting-preview").start()

    def _show_playback_error(self, message: str) -> None:
        messagebox.showerror("无法试听", message, parent=self._host)

    def _copy(self) -> None:
        if not self._record:
            return
        try:
            self._flush_speaker_names()
        except Exception:
            return
        import pyperclip

        pyperclip.copy(render_text(self._record))
        self._host.set_status("✓ 姓名已保存，逐字稿已复制", _GREEN)

    def _export(self) -> None:
        record = self._record
        if not record:
            return
        try:
            self._flush_speaker_names()
        except Exception:
            return
        record = self._record
        path = filedialog.asksaveasfilename(
            parent=self._host,
            title="导出会议逐字稿",
            initialfile=f"{record.get('title', '会议转写')}.txt",
            defaultextension=".txt",
            filetypes=[("文本文件", "*.txt"), ("字幕文件", "*.srt")],
        )
        if not path:
            return
        try:
            self._service.export(record["id"], path)
            messagebox.showinfo("导出完成", f"已保存到：\n{path}", parent=self._host)
        except Exception as exc:
            log.exception("导出会议失败")
            messagebox.showerror("导出失败", str(exc), parent=self._host)

    def _refresh_history_menu(self, records: list[dict]) -> None:
        self._choice_to_id = {}
        values = []
        current_label = None
        for record in records:
            date = str(record.get("created_at", ""))[:10]
            title = str(record.get("title", "未命名会议"))
            if len(title) > 18:
                title = title[:17] + "…"
            label = f"{date} · {title}"
            if label in self._choice_to_id:
                label += f" · {record['id'][-4:]}"
            self._choice_to_id[label] = record["id"]
            values.append(label)
            if record["id"] == self._current_id:
                current_label = label
        if not values:
            values = ["暂无会议"]
        self._history_menu.configure(values=values)
        self._history_menu.set(current_label or values[0])

    def refresh(self) -> None:
        self._speaker_entries = {}
        for widget in self._body.winfo_children():
            widget.destroy()

        records = self._records()
        self._refresh_history_menu(records)
        self._record = (
            self._service.get_record(self._current_id)
            if self._service and self._current_id
            else None
        )
        busy = bool(self._service and self._service.is_running)
        self._file_btn.configure(state="disabled" if busy else "normal")

        if not self._record:
            self._render_empty()
        elif self._record.get("status") in {"queued", "processing"}:
            self._render_processing()
        elif self._record.get("status") == "failed":
            self._render_failed()
        else:
            self._render_completed()

    def _render_empty(self) -> None:
        wrap = ctk.CTkFrame(self._body, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=28, pady=(42, 28))
        ctk.CTkLabel(
            wrap, text="把会议录音变成可认领的逐字稿",
            font=ctk.CTkFont(self._ui_font, 20, "bold"),
            text_color=_TEXT,
        ).pack(anchor="w")
        ctk.CTkLabel(
            wrap,
            text="选择 MP4、M4A、MP3 或 WAV。VoxFlow 会在本机转写、区分说话人，"
                 "完成后你可以试听片段并填写真实姓名。",
            font=ctk.CTkFont(self._ui_font, 12),
            text_color=_TEXT2, justify="left", wraplength=480,
        ).pack(anchor="w", pady=(10, 20))
        ctk.CTkButton(
            wrap, text="选择第一个会议文件", width=150, height=34,
            font=ctk.CTkFont(self._ui_font, 12, "bold"),
            fg_color=_ACCENT, hover_color=_ACCENT_HOVER,
            command=self._choose_file,
        ).pack(anchor="w")
        ctk.CTkLabel(
            wrap,
            text="音频和结果只保存在本机；首次使用可能需要联网下载会议模型。",
            font=ctk.CTkFont(self._ui_font, 10), text_color=_TEXT3,
        ).pack(anchor="w", pady=(14, 0))

    def _title_block(self) -> None:
        record = self._record or {}
        ctk.CTkLabel(
            self._body, text=record.get("title", "会议转写"),
            font=ctk.CTkFont(self._ui_font, 18, "bold"),
            text_color=_TEXT, anchor="w",
        ).pack(fill="x", padx=16, pady=(12, 2))
        meta = record.get("source_name", "")
        if record.get("duration_ms"):
            meta += f"  ·  {format_time(record['duration_ms'])}"
        ctk.CTkLabel(
            self._body, text=meta,
            font=ctk.CTkFont(self._ui_font, 10),
            text_color=_TEXT3, anchor="w",
        ).pack(fill="x", padx=16)

    def _render_processing(self) -> None:
        record = self._record or {}
        self._title_block()
        card = ctk.CTkFrame(self._body, fg_color=_SURFACE, corner_radius=8)
        card.pack(fill="x", padx=14, pady=14)
        ctk.CTkLabel(
            card, text=record.get("stage", "处理中"),
            font=ctk.CTkFont(self._ui_font, 13, "bold"), text_color=_TEXT,
        ).pack(anchor="w", padx=14, pady=(14, 3))
        detail = (
            "第一次会下载并加载 Paraformer、VAD、标点和 CAM++ 会议模型；"
            "同一阶段停留较久是正常现象。"
            if record.get("progress", 0) <= 18
            else "正在本机分析长音频，请保持 VoxFlow 运行。"
        )
        ctk.CTkLabel(
            card, text=detail,
            font=ctk.CTkFont(self._ui_font, 11),
            text_color=_TEXT2, wraplength=480, justify="left",
        ).pack(anchor="w", padx=14, pady=(0, 10))
        progress = ctk.CTkProgressBar(
            card, height=8, progress_color=_ACCENT, fg_color=_SURFACE2,
        )
        progress.pack(fill="x", padx=14, pady=(0, 6))
        progress.set(max(0, min(1, record.get("progress", 0) / 100)))
        ctk.CTkLabel(
            card, text=f"{record.get('progress', 0)}%",
            font=ctk.CTkFont(self._mono_font, 10), text_color=_TEXT3,
        ).pack(anchor="e", padx=14, pady=(0, 12))

    def _render_failed(self) -> None:
        record = self._record or {}
        self._title_block()
        card = ctk.CTkFrame(self._body, fg_color=_SURFACE, corner_radius=8)
        card.pack(fill="x", padx=14, pady=14)
        ctk.CTkLabel(
            card, text="这次没有处理完成",
            font=ctk.CTkFont(self._ui_font, 14, "bold"), text_color=_RED,
        ).pack(anchor="w", padx=14, pady=(14, 4))
        ctk.CTkLabel(
            card, text=record.get("error", "处理失败，请重试。"),
            font=ctk.CTkFont(self._ui_font, 11), text_color=_TEXT2,
            wraplength=480, justify="left",
        ).pack(anchor="w", padx=14)
        actions = ctk.CTkFrame(card, fg_color="transparent")
        actions.pack(fill="x", padx=14, pady=14)
        ctk.CTkButton(
            actions, text="重新处理", width=88, height=30,
            font=ctk.CTkFont(self._ui_font, 11, "bold"),
            fg_color=_ACCENT, hover_color=_ACCENT_HOVER,
            command=self._retry,
        ).pack(side="left")
        ctk.CTkButton(
            actions, text="重新选择文件", width=104, height=30,
            font=ctk.CTkFont(self._ui_font, 11),
            fg_color=_SURFACE2, text_color=_TEXT2,
            hover_color=_BORDER, command=self._choose_file,
        ).pack(side="left", padx=8)

    def _render_completed(self) -> None:
        record = self._record or {}
        self._title_block()
        speakers = record.get("speakers", {})

        heading = ctk.CTkFrame(self._body, fg_color="transparent")
        heading.pack(fill="x", padx=16, pady=(14, 5))
        ctk.CTkLabel(
            heading, text=f"检测到 {len(speakers)} 位说话人",
            font=ctk.CTkFont(self._ui_font, 13, "bold"), text_color=_TEXT,
        ).pack(side="left")
        ctk.CTkLabel(
            heading, text="先试听，再填写姓名 · 姓名会自动保存",
            font=ctk.CTkFont(self._ui_font, 10), text_color=_TEXT3,
        ).pack(side="left", padx=8)

        speaker_box = ctk.CTkFrame(self._body, fg_color=_SURFACE, corner_radius=8)
        speaker_box.pack(fill="x", padx=14)
        meeting_id = record["id"]
        for index, speaker in enumerate(sorted(speakers, key=speaker_sort_key)):
            row = ctk.CTkFrame(speaker_box, fg_color="transparent", height=42)
            row.pack(fill="x", padx=10)
            row.pack_propagate(False)
            ctk.CTkLabel(
                row, text=f"S{index + 1}", width=30,
                font=ctk.CTkFont(self._mono_font, 10, "bold"),
                text_color=_ACCENT,
            ).pack(side="left")
            entry = ctk.CTkEntry(
                row, height=26,
                font=ctk.CTkFont(self._ui_font, 11),
                fg_color=_SURFACE2, border_color=_BORDER, text_color=_TEXT,
            )
            entry.insert(0, speaker_name(record, speaker))
            entry.pack(side="left", fill="x", expand=True, padx=(4, 8))
            self._speaker_entries[speaker] = entry
            entry.bind(
                "<Return>",
                lambda _event, mid=meeting_id, s=speaker, e=entry:
                    self._rename_speaker(mid, s, e),
            )
            entry.bind(
                "<FocusOut>",
                lambda _event, mid=meeting_id, s=speaker, e=entry:
                    self._rename_speaker(mid, s, e),
            )
            ctk.CTkButton(
                row, text="试听", width=52, height=26,
                font=ctk.CTkFont(self._ui_font, 10),
                fg_color=_SURFACE2, text_color=_TEXT2,
                hover_color=_BORDER,
                command=lambda s=speaker: self._play_speaker(s),
            ).pack(side="right")

        transcript_header = ctk.CTkFrame(self._body, fg_color="transparent")
        transcript_header.pack(fill="x", padx=16, pady=(14, 5))
        ctk.CTkLabel(
            transcript_header,
            text=f"逐字稿 · {len(record.get('segments', []))} 段",
            font=ctk.CTkFont(self._ui_font, 13, "bold"), text_color=_TEXT,
        ).pack(side="left")
        ctk.CTkButton(
            transcript_header, text="导出", width=52, height=26,
            font=ctk.CTkFont(self._ui_font, 10),
            fg_color=_ACCENT, hover_color=_ACCENT_HOVER,
            command=self._export,
        ).pack(side="right")
        ctk.CTkButton(
            transcript_header, text="复制全文", width=66, height=26,
            font=ctk.CTkFont(self._ui_font, 10),
            fg_color=_SURFACE2, text_color=_TEXT2,
            hover_color=_BORDER, command=self._copy,
        ).pack(side="right", padx=6)

        self._transcript = ctk.CTkTextbox(
            self._body, height=230,
            font=ctk.CTkFont(self._ui_font, 12),
            fg_color=_SURFACE, border_width=0,
            text_color=_TEXT, wrap="word",
        )
        self._transcript.pack(fill="both", expand=True, padx=14, pady=(0, 8))
        self._fill_transcript()

        footer = ctk.CTkFrame(self._body, fg_color="transparent")
        footer.pack(fill="x", padx=16, pady=(0, 12))
        ctk.CTkButton(
            footer, text="删除这次会议", width=92, height=26,
            font=ctk.CTkFont(self._ui_font, 10),
            fg_color=_SURFACE2, text_color=_RED,
            hover_color=_DELETE_HOVER, command=self._delete,
        ).pack(side="right")

    def _fill_transcript(self) -> None:
        if not hasattr(self, "_transcript") or not self._record:
            return
        self._transcript.configure(state="normal")
        self._transcript.delete("1.0", "end")
        self._transcript.insert("1.0", render_text(self._record, include_title=False))
        self._transcript.configure(state="disabled")
