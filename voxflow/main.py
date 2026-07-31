from __future__ import annotations

import datetime
import logging
import queue
import threading
import time
from typing import Optional

from .audio.capture import AudioCapture
from .asr import create_asr_engine
from .config import load_config, save_config
from .hotkey.listener import HotkeyListener, RECORD_START, RECORD_STOP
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
from .stats import add_session as _stats_add, today as _stats_today, fmt_duration as _stats_fmt

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)


def main() -> None:
    config = load_config()

    event_q: queue.Queue[str] = queue.Queue()
    _ctx_holder: list     = [None]   # 录音开始时快照的 AppContext
    _ui_triggered: list   = [False]  # True = 由 UI 按钮触发，输出策略不同
    _float_triggered: list = [False] # True = 由悬浮按钮触发，需用预先记录的 hwnd

    # ── 组件初始化 ────────────────────────────────────────────────────────
    capture  = AudioCapture(config)
    asr      = create_asr_engine(config)
    postproc = TextPostProcessor(config)
    fallback = FallbackCard()
    typer    = TextTyper(config, fallback_callback=fallback.show)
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
        on_click=lambda: _toggle_recording_from_float_btn(),
        on_position_change=_on_float_btn_moved,
        on_built=lambda hwnd: app.register_own_hwnd(hwnd),
    )

    # hotkey 将在下方创建，用 holder 实现回调的延迟绑定
    _hotkey_holder: list = [None]

    # ── UI 主窗口（CustomTkinter 必须在主线程运行） ───────────────────────
    def _toggle_recording_from_ui():
        if capture.is_recording:
            event_q.put(RECORD_STOP)
        else:
            _ui_triggered[0] = True
            # 点击按钮时 VoxFlow 已成为前台窗口，提前用轮询记录的外部窗口构建 context
            ext = app.last_external_hwnd
            _ctx_holder[0] = get_context_for_hwnd(ext) if ext else None
            event_q.put(RECORD_START)

    def _toggle_recording_from_float_btn():
        """悬浮按钮触发：点击会激活 Tk 父窗口，需用轮询记录的 last_external_hwnd，
        与 UI 按钮使用同一机制；但不设 _ui_triggered，输出仍走 typer.output。"""
        if capture.is_recording:
            event_q.put(RECORD_STOP)
        else:
            _float_triggered[0] = True
            ext = app.last_external_hwnd
            _ctx_holder[0] = get_context_for_hwnd(ext) if ext else None
            event_q.put(RECORD_START)

    def _on_float_btn_change(cfg):
        if cfg.float_btn_enabled:
            app.schedule(float_btn.show, cfg.float_btn_x, cfg.float_btn_y,
                         cfg.float_btn_image, cfg.float_btn_image_rec)
        else:
            app.schedule(float_btn.hide)

    app = VoxFlowApp(
        config,
        on_hotkey_change=lambda cfg: _hotkey_holder[0].update_hotkey(
            cfg.hotkey, cfg.hotkey_mode
        ),
        on_record_toggle=_toggle_recording_from_ui,
        on_float_btn_change=_on_float_btn_change,
        meeting_service=meetings,
    )
    fallback.set_tk_root(app)
    app.set_postproc(postproc)

    # 模型就绪后更新 UI
    def _wait_ready():
        asr.ready.wait()
        app.set_model_status(ready=asr.is_ready)
        app.set_status("就绪" if asr.is_ready else "模型加载失败", )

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
    hotkey = HotkeyListener(config, event_q)
    _hotkey_holder[0] = hotkey   # 填入 holder，激活 on_hotkey_change 回调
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
        while True:
            try:
                event = event_q.get(timeout=0.5)
            except queue.Empty:
                continue

            try:
                if event == RECORD_START:
                    # 麦克风未就绪时尝试重新打开（用户开放权限后无需重启）
                    if not capture.is_open:
                        try:
                            capture.open()
                        except Exception as exc:
                            log.error("麦克风重新打开失败: %s", exc)
                            app.set_status("麦克风不可用，请检查 Windows 麦克风权限", "#ff3b30")
                            continue

                    if not _ui_triggered[0] and not _float_triggered[0]:
                        _ctx_holder[0] = get_active_context()  # 热键触发：实时抓取
                    # UI/悬浮按钮触发：context 已在触发回调中用 last_external_hwnd 预先设置
                    capture.start_recording()
                    app.set_status("录音中…", "#ff3b30")
                    if _ui_triggered[0]:          # 只有主窗口按钮触发时才切换按钮外观
                        app.set_recording(True)
                    tray.set_state("recording", "VoxFlow — 录音中")
                    # UI 按钮触发时不弹悬浮条（焦点在 VoxFlow 自身）；overlay_enabled 关闭时同样跳过
                    if not _ui_triggered[0] and config.overlay_enabled:
                        app_name = _ctx_holder[0].app_name if _ctx_holder[0] else ""
                        app.schedule(overlay.show, app_name, capture.get_level)
                    app.schedule(float_btn.set_recording, True)
                    app.schedule(bubble.dismiss)

                elif event == RECORD_STOP:
                    audio   = capture.stop_recording()
                    from_ui = _ui_triggered[0]
                    _ui_triggered[0] = False    # 重置
                    _float_triggered[0] = False  # 重置
                    if from_ui:
                        app.set_recording(False)
                    app.schedule(overlay.hide)
                    app.schedule(float_btn.set_recording, False)
                    ctx = _ctx_holder[0]

                    if audio is None or len(audio) < config.sample_rate * 0.3:
                        # 太短，跳过
                        app.set_status("就绪")
                        tray.set_state("idle", "VoxFlow — 就绪")
                        continue

                    app.set_status("转录中…", "#ff9500")
                    tray.set_state("processing", "VoxFlow — 处理中")

                    # 在后台线程处理，不阻塞下一次录音
                    threading.Thread(
                        target=_process,
                        args=(audio, ctx),
                        kwargs={"from_ui": from_ui},
                        daemon=True,
                    ).start()

            except Exception:
                log.exception("事件处理异常")

    def _process(audio, ctx, from_ui: bool = False):
        # 块 A：ASR + 文本后处理（失败则无法继续，直接返回）
        try:
            # 模型尚未加载完成时，首次转录会阻塞等待加载（SenseVoice 冷启动约 8s）。
            # 用专门提示区分"一次性加载"与"逐句转录慢"，避免把启动加载误当成转录慢。
            if not asr.is_ready:
                app.set_status("模型首次加载中，请稍候…", "#ff9500")
            t0 = time.perf_counter()
            raw = asr.transcribe(audio)
            asr_ms = int((time.perf_counter() - t0) * 1000)
            log.info("[process] ASR: %r  (%.1fs)", (raw or "")[:60], len(audio) / config.sample_rate)
            if not raw:
                app.set_status("就绪")
                tray.set_state("idle")
                return

            polished = postproc.process(raw, ctx)
            log.info("[process] 后处理: %r", polished[:60])

        except Exception:
            log.exception("_process ASR/后处理异常")
            app.set_status("处理失败，请重试", "#ff3b30")
            tray.set_state("idle", "VoxFlow — 就绪")
            return

        # 块 B：文字输出（失败不影响历史记录）
        try:
            log.info("[process] 输出 from_ui=%s hwnd=%s", from_ui, ctx.hwnd if ctx else None)
            if from_ui:
                # UI 触发：VoxFlow 主窗口可能仍是前台，始终用剪贴板避免粘到错误位置
                import pyperclip
                pyperclip.copy(polished)
                app.set_status("✓ 已复制到剪贴板", "#34c759")
            else:
                # 热键触发 → 还原焦点后注入
                typer.output(polished, ctx=ctx)
            log.info("[process] 输出完成")
            if from_ui:
                app.navigate_to("history")
        except Exception:
            log.exception("_process 文字输出异常")
            try:
                fallback.show(polished)
            except Exception:
                pass

        # 块 C：历史记录（ASR 成功后必然执行，不受输出失败影响）
        log.info("[process] 写入历史")
        ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
        app_name = ctx.app_name if ctx else "unknown"
        diag = {"asr_ms": asr_ms}
        app.add_history(polished, app_name, ts, raw, diag)

        # 块 D：今日说话统计
        st = _stats_add(len(audio) / config.sample_rate)
        app.schedule(app.update_today_stats, st["sessions"], st["total_seconds"])

        # 块 E：说话气泡
        if config.speech_bubble_enabled:
            _bx = float_btn._last_x if float_btn._last_x is not None else -1
            _by = float_btn._last_y if float_btn._last_y is not None else -1
            app.schedule(bubble.show, polished, _bx, _by)

        app.set_status("就绪")
        tray.set_state("idle", "VoxFlow — 就绪")

    threading.Thread(target=_event_loop, daemon=True, name="event-loop").start()

    # ── Tk 主循环（阻塞直到退出） ─────────────────────────────────────────
    log.info("VoxFlow 启动完成，快捷键：%s [%s]", config.hotkey, config.hotkey_mode)
    app.mainloop()
