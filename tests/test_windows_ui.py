import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image

from voxflow.output import context
from voxflow.ui.float_btn import FloatingButton, _load_frames
from voxflow.ui.meeting_panel import MeetingPanel


class WindowTests(unittest.TestCase):
    def test_hotkey_and_button_keep_same_focused_child(self):
        with (
            patch.object(context.win32gui, "GetForegroundWindow", return_value=42),
            patch.object(context.win32process, "GetWindowThreadProcessId", return_value=(7, 8)),
            patch.object(context.psutil, "Process") as process,
            patch.object(context, "get_gui_thread_info", return_value=SimpleNamespace(hwndFocus=81)),
        ):
            process.return_value.name.return_value = "Editor.EXE"
            expected = context.AppContext("editor", hwnd=42, focused_child_hwnd=81)
            self.assertEqual(expected, context.get_active_context())
            self.assertEqual(expected, context.get_context_for_hwnd(42))

    def test_no_foreground_target_never_reuses_previous_window(self):
        with patch.object(context.win32gui, "GetForegroundWindow", return_value=0):
            self.assertEqual(context.AppContext("unknown"), context.get_active_context())

    def test_meeting_picker_uses_the_service_formats(self):
        panel = Mock()
        panel._service.supported_extensions = {".test1", ".test2"}
        with patch("voxflow.ui.meeting_panel.filedialog.askopenfilename", return_value="") as choose:
            MeetingPanel._choose_file(panel)
            self.assertEqual("*.test1 *.test2", choose.call_args.kwargs["filetypes"][0][1])
            panel._start.assert_not_called()


class FloatingButtonTests(unittest.TestCase):
    def test_custom_images_keep_frame_durations(self):
        with tempfile.TemporaryDirectory() as folder, patch("PIL.ImageTk.PhotoImage"):
            path = Path(folder)
            first = Image.new("RGB", (4, 4), "red")
            second = Image.new("RGB", (4, 4), "blue")
            first.save(path / "idle.png")
            first.save(path / "active.gif", save_all=True, append_images=[second], duration=[40, 70])
            self.assertEqual(1, len(_load_frames(path / "idle.png", self.fail)))
            frames = _load_frames(path / "active.gif", self.fail)
            self.assertEqual([40, 70], [delay for _, delay in frames])
            self.assertEqual([("default", 0)], _load_frames("", lambda: "default"))

    def test_toggle_and_hide_cancel_previous_animation(self):
        button = FloatingButton(on_click=Mock())
        button._root = Mock()
        button._canvas = Mock()
        button._root.after.side_effect = ["idle", "recording"]
        with patch("voxflow.ui.float_btn._load_frames", side_effect=[
            [("first", 120), ("second", 120)], [("red", 40), ("pink", 70)],
        ]):
            button.show(x=200, y=100)
        button._root.after.assert_called_once_with(120, button._draw_frame, 1)
        button.set_recording(True)
        button._root.after_cancel.assert_called_once_with("idle")
        button._root.after.assert_called_with(40, button._draw_frame, 1)
        button._canvas.create_image.assert_called_with(0, 0, anchor="nw", image="red")
        button.hide()
        button._root.after_cancel.assert_called_with("recording")
        button.set_recording(False)
        self.assertEqual(2, button._root.after.call_count)
