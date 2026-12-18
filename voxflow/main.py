from __future__ import annotations

import datetime
import logging
import queue
import threading
import time

from .audio.capture import AudioCapture
from .asr import create_asr_engine
from .asr.common import transcribe_recording
from .config import load_config, save_config
from .hotkey.listener import HotkeyListener, InputEvent
from .meeting import MeetingService
from .output.context import get_active_context, get_context_for_hwnd
from .output.typer import TextTyper
from .text.postprocess import TextPostProcessor
from .tray.icon import TrayIcon
from .ui.app import VoxFlowApp
from .ui.fallback_card import FallbackCard
from .ui.float_btn import FloatingButton
from .ui.overlay import RecordingOverlay
from .ui.speech_bubble import SpeechBubble
from .stats import add_session as _stats_add

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)


def main() -> None:
    config = load_config()

    event_q: queue.Queue[InputEvent] = queue.Queue()
    output_q = queue.Queue()  # 长短句按停录顺序输出，不阻塞下一次录音

    # ── 组件初始化 ────────────────────────────────────────────────────────
    capture  = AudioCapture(config)
    asr      = create_asr_engine(config)
    postproc = TextPostProcessor()
    fallback = FallbackCard()
    overlay  = RecordingOverlay()
    bubble   = SpeechBubble()
    meetings = MeetingService(config)

    def _on_float_btn_moved(x: int, y: int) -> None:
        config.float_btn_x = x
        config.float_btn_y = y
        if hasattr(_on_float_btn_moved, "_timer") and _on_float_btn_moved._timer:
            _on_float_btn_moved._timer.cancel()
        t = threading.Timer(1.0, lambda: save_config(config))
        _on_float_btn_moved._timer = t
        t.start()

    float_btn = FloatingButton(
        on_click=lambda: event_q.put(InputEvent("toggle", "float", app.last_external_hwnd)),
        on_position_change=_on_float_btn_moved,
        on_built=lambda hwnd: app.register_own_hwnd(hwnd),
    )

    def _on_float_btn_change(cfg):
        if cfg.float_btn_enabled:
            app.schedule(float_btn.show, cfg.float_btn_x, cfg.float_btn_y,
                         cfg.float_btn_image, cfg.float_btn_image_rec)
        else:
            app.schedule(float_btn.hide)

    app = VoxFlowApp(
        config,
        on_hotkey_change=lambda cfg: hotkey.update_hotkey(cfg.hotkey, cfg.hotkey_mode),
        on_record_toggle=lambda: event_q.put(InputEvent("toggle", "ui", app.last_external_hwnd)),
        on_float_btn_change=_on_float_btn_change,
        meeting_service=meetings,
    )
    fallback.set_tk_root(app)
    typer = TextTyper(config, fallback_callback=fallback.show, clipboard_hwnd=app.winfo_id())
    app.set_postproc(postproc)

    def _show_model_status():
        if capture.is_recording:
            return
        if not asr.ready.is_set():
            app.set_status("正在加载听写模型…", "#6c6c70")
        elif asr.is_ready:
            app.set_status("就绪")
        else:
            app.set_status("模型加载失败，请重启重试", "#ff3b30")

    def _wait_ready():
        asr.ready.wait()
        app.set_model_status(ready=asr.is_ready)
        _show_model_status()

    _show_model_status()
    threading.Thread(target=_wait_ready, daemon=True).start()

    # ── 托盘图标 ─────────────────────────────────────────────────────────
    def _show_window():
        app.schedule(app.deiconify)
        app.schedule(app.lift)

    def _quit():
        capture.close()
        meetings.stop_playback()
        hotkey.stop()
        tray.stop()
        app.schedule(app.destroy)
        # 兜底：schedule 失败时（Tk 已销毁等情况）强制退出
        import threading, os
        def _force_exit():
            import time; time.sleep(2)
            os._exit(0)
        threading.Thread(target=_force_exit, daemon=True).start()

    tray = TrayIcon(on_show_window=_show_window, on_quit=_quit)
    tray.start()

    # ── 快捷键监听 ───────────────────────────────────────────────────────
    hotkey = HotkeyListener(config, event_q, on_error=lambda msg: app.set_status(msg, "#ff9500"))
    hotkey.start()

    # ── 悬浮录音按钮（按配置决定是否显示）──────────────────────────────────
    if config.float_btn_enabled:
        app.after(500, lambda: float_btn.show(
            config.float_btn_x, config.float_btn_y,
            config.float_btn_image, config.float_btn_image_rec
        ))

    # ── 音频流 ───────────────────────────────────────────────────────────
    try:
        capture.open()
    except Exception as exc:
        log.error("麦克风打开失败: %s", exc)
        app.set_status("麦克风不可用", "#ff9500")
        # 在 UI 线程弹出提示（延迟 500ms 等窗口渲染完成）
        def _mic_error():
            from tkinter import messagebox
            messagebox.showwarning(
                "麦克风权限",
                "无法打开麦克风，请检查：\n\n"
                "Windows 设置 → 隐私和安全性 → 麦克风\n"
                "→ 开启「允许桌面应用访问麦克风」\n\n"
                "修改后重新启动 VoxFlow。",
            )
        app.after(500, _mic_error)

    # ── 事件处理循环（后台线程） ─────────────────────────────────────────
    def _event_loop():
        started_by = None
        ctx = None
        while True:
            event = event_q.get()
            try:
                if event.action == "repaste":
                    if not capture.is_recording:
                        output_q.put((_repaste, (get_active_context(),)))
                    continue

                if event.action == "toggle" and not capture.is_recording:
                    if not capture.is_open:
                        try:
                            capture.open()
                        except Exception as exc:
                            log.error("麦克风重新打开失败: %s", exc)
                            app.set_status("麦克风不可用，请检查 Windows 麦克风权限", "#ff3b30")
                            continue
                    # 以开始录音时的入口和目标决定输出，停止按钮不改变它们。
                    if event.source == "hotkey":
                        ctx = get_active_context()
                    else:
                        ctx = get_context_for_hwnd(event.hwnd) if event.hwnd else None
                    started_by = event
                    capture.start_recording()
                    hotkey.set_recording(True)
                    app.set_status("录音中，按 Esc 取消", "#ff3b30")
                    app.set_recording(True)
                    tray.set_state("recording", "VoxFlow — 录音中，按 Esc 取消")
                    if event.source != "ui" and config.overlay_enabled:
                        app.schedule(overlay.show, ctx.app_name if ctx else "", capture.get_level)
                    app.schedule(float_btn.set_recording, True)
                    app.schedule(bubble.dismiss)
                    continue

                if not capture.is_recording or started_by is None:
                    continue
                if event.action == "release" and event.press_id != started_by.press_id:
                    continue  # 这次按下的录音已被取消或由其他按钮结束

                from_ui = started_by.source == "ui"
                started_by = None
                hotkey.set_recording(False)
                if event.action == "cancel":
                    capture.cancel_recording()
                    audio = None
                else:
                    audio = capture.stop_recording()
                app.set_recording(False)
                app.schedule(overlay.hide)
                app.schedule(float_btn.set_recording, False)
                if audio is None or len(audio) < config.sample_rate * 0.3:
                    app.set_status("已取消录音" if event.action == "cancel" else "就绪")
                    tray.set_state("idle", "VoxFlow — 就绪")
                    continue

                app.set_status("转录中…", "#ff9500")
                tray.set_state("processing", "VoxFlow — 处理中")
                output_q.put((_process, (audio, ctx, from_ui)))
                del audio
            except Exception:
                log.exception("事件处理异常")

    def _output_loop():
        while True:
            func, args = output_q.get()
            try:
                func(*args)
            except Exception:
                log.exception("听写输出异常")
                if not capture.is_recording:
                    app.set_status("处理失败，请重试", "#ff3b30")
                    tray.set_state("idle", "VoxFlow — 就绪")
            finally:
                output_q.task_done()
                del args  # 等待下一句时释放长录音

    def _repaste(ctx):
        text = app.latest_transcript()
        if not text:
            app.set_status("暂无可粘贴的听写记录")
            if config.speech_bubble_enabled:
                app.schedule(bubble.show, "暂无可粘贴的听写记录")
            return
        try:
            typer.repaste(text, ctx)
        except Exception:
            log.exception("重新粘贴失败")
            fallback.show(text)

    def _process(audio, ctx, from_ui: bool = False):
        # 块 A：ASR + 文本后处理（失败则无法继续，直接返回）
        try:
            # 模型尚未加载完成时，首次转录会阻塞等待加载（SenseVoice 冷启动约 8s）。
            # 用专门提示区分"一次性加载"与"逐句转录慢"，避免把启动加载误当成转录慢。
            if not asr.is_ready:
                app.set_status("模型首次加载中，请稍候…", "#ff9500")
            t0 = time.perf_counter()
            raw = transcribe_recording(asr, audio, config.sample_rate)
            asr_ms = int((time.perf_counter() - t0) * 1000)
            log.info("听写 %.1fs，识别耗时 %dms", len(audio) / config.sample_rate, asr_ms)
            if not raw:
                if not capture.is_recording:
                    _show_model_status()
                    tray.set_state("idle")
                return

            text = postproc.process(raw, ctx)

        except Exception:
            log.exception("_process ASR/后处理异常")
            if not capture.is_recording:
                app.set_status("处理失败，请重试", "#ff3b30")
                tray.set_state("idle", "VoxFlow — 就绪")
            return

        # 块 B：文字输出（失败不影响历史记录）
        try:
            log.info("[process] 输出 from_ui=%s hwnd=%s", from_ui, ctx.hwnd if ctx else None)
            if from_ui:
                # UI 触发：VoxFlow 主窗口可能仍是前台，始终用剪贴板避免粘到错误位置
                import pyperclip
                pyperclip.copy(text)
                app.set_status("✓ 已复制到剪贴板", "#34c759")
            else:
                # 热键触发 → 还原焦点后注入
                typer.output(text, ctx=ctx)
            log.info("[process] 输出完成")
            if from_ui:
                app.navigate_to("history")
        except Exception:
            log.exception("_process 文字输出异常")
            try:
                fallback.show(text)
            except Exception:
                pass

        # 块 C：历史记录（ASR 成功后必然执行，不受输出失败影响）
        log.info("[process] 写入历史")
        ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
        app_name = ctx.app_name if ctx else "unknown"
        diag = {"asr_ms": asr_ms}
        app.add_history(text, app_name, ts, raw, diag)

        # 块 D：今日说话统计
        st = _stats_add(len(audio) / config.sample_rate)
        app.schedule(app.update_today_stats, st["sessions"], st["total_seconds"])

        # 上一条转写结束时，保留新一轮录音的界面状态。
        if capture.is_recording:
            return
        if config.speech_bubble_enabled:
            _bx = float_btn._last_x if float_btn._last_x is not None else -1
            _by = float_btn._last_y if float_btn._last_y is not None else -1
            app.schedule(bubble.show, text, _bx, _by)

        app.set_status("就绪")
        tray.set_state("idle", "VoxFlow — 就绪")

    threading.Thread(target=_output_loop, daemon=True, name="dictation-output").start()
    threading.Thread(target=_event_loop, daemon=True, name="event-loop").start()

    # ── Tk 主循环（阻塞直到退出） ─────────────────────────────────────────
    log.info("VoxFlow 启动完成，快捷键：%s [%s]", config.hotkey, config.hotkey_mode)
    app.mainloop()
