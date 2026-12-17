from __future__ import annotations

import queue
import unittest
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

import numpy as np

import voxflow.main as main
from voxflow.asr.common import split_recording, transcribe_recording
from voxflow.audio.capture import AudioCapture
from voxflow.config import VoxFlowConfig
from voxflow.hotkey.listener import HotkeyListener, InputEvent, shortcut_error
from voxflow.output.context import AppContext
from voxflow.ui.app import VoxFlowApp


class AudioTests(unittest.TestCase):
    def test_eighty_seconds_survive_capture_and_segmentation(self):
        capture = AudioCapture(VoxFlowConfig())
        samples = np.arange(80 * 16000, dtype=np.float32) / (80 * 16000)
        capture.start_recording()
        for i in range(0, len(samples), 512):
            if i == 512:
                capture.start_recording()  # 重复开始也不能抹去第一帧
            capture._callback(samples[i:i+512, None], 512, None, None)
        parts = list(split_recording(capture.stop_recording(), 16000))
        self.assertGreater(len(parts), 2)
        self.assertTrue(all(0 < len(p) <= 30 * 16000 for p in parts))
        np.testing.assert_array_equal(np.concatenate(parts), samples)

    def test_cut_at_pause_and_keep_short_tail(self):
        samples = np.ones(30 * 16000 + 1, dtype=np.float32)
        samples[26 * 16000:27 * 16000] = 0
        first, last = split_recording(samples, 16000)
        self.assertTrue(26 < len(first) / 16000 < 27)
        self.assertGreater(len(last), 2 * 16000)
        np.testing.assert_array_equal(np.concatenate([first, last]), samples)

    def test_short_audio_is_not_split(self):
        samples = np.zeros(30 * 16000, dtype=np.float32)
        engine = Mock()
        engine.transcribe.return_value = "短句。"
        self.assertEqual("短句。", transcribe_recording(engine, samples, 16000))
        engine.transcribe.assert_called_once()
        np.testing.assert_array_equal(engine.transcribe.call_args.args[0], samples)

    def test_skip_silence_and_join_english_words(self):
        engine = Mock()
        engine.transcribe.side_effect = ["Hello", "", "world"]
        samples = np.zeros(65 * 16000, dtype=np.float32)
        self.assertEqual("Hello world", transcribe_recording(engine, samples, 16000))


class HotkeyTests(unittest.TestCase):
    def test_shortcuts_cannot_intercept_own_paste_or_cancel(self):
        self.assertTrue(shortcut_error("control+v"))
        self.assertTrue(shortcut_error("escape"))
        self.assertTrue(shortcut_error("shift+ctrl+f8", "ctrl+shift+f8"))
        self.assertFalse(shortcut_error("ctrl+shift+f8", "ctrl+caps_lock"))

    def test_hold_and_hybrid_release_only_their_own_press(self):
        events = queue.Queue()
        listener = HotkeyListener(VoxFlowConfig(), events)
        listener._running = True
        with patch("voxflow.hotkey.listener.ctypes.windll.user32.GetAsyncKeyState", return_value=0), \
                patch("voxflow.hotkey.listener.time.monotonic_ns", return_value=1_000_000_000):
            listener._poll_release(119, 900_000_000, "hybrid")
            self.assertTrue(events.empty())
            listener._poll_release(119, 100_000_000, "hybrid")
            listener._poll_release(119, 950_000_000, "ptt")
            self.assertEqual(InputEvent("release", press_id=100_000_000), events.get_nowait())
            self.assertEqual(InputEvent("release", press_id=950_000_000), events.get_nowait())

    def test_deleted_history_cannot_be_repasted(self):
        app = SimpleNamespace(
            _history=[{"text": "新"}, {"text": "旧"}], _latest_text="新",
            _save_history=Mock(), _refresh_history=Mock(),
        )
        VoxFlowApp._delete_history_item(app, 0)
        self.assertEqual("旧", VoxFlowApp.latest_transcript(app))
        with patch("voxflow.ui.app.messagebox.askyesno", return_value=True):
            VoxFlowApp._clear_history(app)
        self.assertEqual("", VoxFlowApp.latest_transcript(app))


class _TestQueue(queue.Queue):
    """单步执行正式事件循环，队列用完就把控制权交还给测试。"""
    def get(self, *args, **kwargs):
        return super().get(block=False)


class DictationFlowTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        cfg = VoxFlowConfig(float_btn_enabled=True)
        self.input = _TestQueue()
        self.output = _TestQueue()
        self.capture = AudioCapture(cfg)
        self.capture._stream = Mock()
        self.capture.open = Mock()
        self.engine = Mock(is_ready=True)
        self.engine.transcribe.return_value = "这是一句听写。"
        self.ui, self.typer, self.hotkey = Mock(), Mock(), Mock()
        self.ui.last_external_hwnd = 72
        self.ui.latest_transcript.return_value = "上一句"
        self.ctx = AppContext("gamebuddy", "", True, hwnd=84)
        self.ext = AppContext("editor", "", True, hwnd=72)
        self.stats = Mock(return_value={"sessions": 1, "total_seconds": 1})
        self.loops = {}

        def thread(*, target, name=None, **kwargs):
            self.loops[name] = target
            return Mock()

        self.mock_app = Mock(return_value=self.ui)
        self.mock_float = Mock()
        processor = Mock()
        processor.process.side_effect = lambda text, ctx: text
        stack.enter_context(patch.multiple(
            main, load_config=lambda: cfg, AudioCapture=lambda cfg: self.capture,
            create_asr_engine=lambda cfg: self.engine, TextTyper=Mock(return_value=self.typer),
            TextPostProcessor=Mock(return_value=processor),
            HotkeyListener=Mock(return_value=self.hotkey), FloatingButton=self.mock_float,
            VoxFlowApp=self.mock_app, MeetingService=Mock(), TrayIcon=Mock(),
            FallbackCard=Mock(), RecordingOverlay=Mock(), SpeechBubble=Mock(),
            get_active_context=Mock(return_value=self.ctx),
            get_context_for_hwnd=Mock(return_value=self.ext), _stats_add=self.stats,
            threading=SimpleNamespace(Thread=thread),
            queue=SimpleNamespace(Queue=Mock(side_effect=[self.input, self.output])),
        ))
        main.main()
        self.click = self.mock_float.call_args.kwargs["on_click"]
        self.button = self.mock_app.call_args.kwargs["on_record_toggle"]

    def step(self, *events):
        for event in events:
            self.input.put(event)
        with self.assertRaises(queue.Empty):
            self.loops["event-loop"]()

    def drain(self):
        with self.assertRaises(queue.Empty):
            self.loops["dictation-output"]()

    def record(self, seconds=1):
        samples = np.full((16000 * seconds, 1), 0.1, dtype=np.float32)
        self.capture._callback(samples, len(samples), None, None)

    def test_float_then_hotkey_single_history_and_output(self):
        self.click()
        self.engine.transcribe.side_effect = ["第一段", "第二段", "第三段"]
        self.input.put(InputEvent("toggle", press_id=1))
        self.run_recording(seconds=65)
        self.drain()
        self.typer.output.assert_called_once_with("第一段第二段第三段", ctx=self.ext)
        self.ui.add_history.assert_called_once()
        self.stats.assert_called_once_with(65.0)
        self.assertEqual([call(True), call(False)], self.hotkey.set_recording.call_args_list)
        self.assertFalse(self.capture.is_recording)

    def run_recording(self, seconds=1):
        # 在第一个事件处理后模拟 sounddevice 回调。
        self.ui.set_recording.side_effect = lambda active: self.record(seconds) if active else None
        self.step()

    def test_hotkey_then_float_and_next_hotkey(self):
        self.input.put(InputEvent("toggle", press_id=1))
        self.click()
        self.input.put(InputEvent("toggle", press_id=2))
        self.input.put(InputEvent("toggle", press_id=3))
        self.run_recording()
        self.drain()
        self.assertEqual(2, self.typer.output.call_count)
        self.assertEqual(self.ctx, self.typer.output.call_args.kwargs["ctx"])

    def test_cancel_and_late_key_release_do_not_affect_next_session(self):
        self.input.put(InputEvent("toggle", press_id=1))
        self.input.put(InputEvent("cancel"))
        self.click()
        self.input.put(InputEvent("release", press_id=1))
        self.input.put(InputEvent("cancel"))
        self.run_recording()
        self.assertFalse(self.capture.is_recording)
        self.assertIsNone(self.capture.stop_recording())
        self.assertTrue(self.output.empty())
        self.engine.transcribe.assert_not_called()
        self.typer.output.assert_not_called()
        self.ui.add_history.assert_not_called()
        self.stats.assert_not_called()

    def test_main_window_keeps_copy_only_policy(self):
        self.button()
        self.click()
        self.run_recording()
        with patch("pyperclip.copy") as copy:
            self.drain()
            copy.assert_called_once_with("这是一句听写。")
        self.typer.output.assert_not_called()

    def test_repasting_does_not_create_new_history(self):
        self.step(InputEvent("repaste"))
        self.drain()
        self.typer.repaste.assert_called_once_with("上一句", self.ctx)
        self.ui.latest_transcript.return_value = ""
        self.step(InputEvent("repaste"))
        self.drain()
        self.typer.repaste.assert_called_once()
        self.stats.assert_not_called()
        self.ui.add_history.assert_not_called()
