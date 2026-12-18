import unittest
from unittest.mock import Mock, patch

import win32clipboard

from voxflow.config import VoxFlowConfig
from voxflow.output.clipboard import TemporaryClipboard
from voxflow.output.context import AppContext
from voxflow.output.typer import TextTyper


class _Clipboard:
    CF_UNICODETEXT = win32clipboard.CF_UNICODETEXT
    CF_DIB = win32clipboard.CF_DIB
    CF_HDROP = win32clipboard.CF_HDROP

    def __init__(self):
        self.sequence = 1
        self.data = {self.CF_UNICODETEXT: "原内容"}
        self.opened = False
        self.owner = None
        self.wrote_text = False

    def OpenClipboard(self, hwnd):
        assert hwnd and not self.opened
        self.opened = True
        self.hwnd = hwnd

    def CloseClipboard(self):
        self.opened = False
        if self.wrote_text:
            # Windows 关闭剪贴板时还会为 Unicode 文本生成兼容格式。
            self.sequence += 3
            self.wrote_text = False

    def GetClipboardOwner(self):
        return self.owner

    def GetClipboardSequenceNumber(self):
        return self.sequence

    def CountClipboardFormats(self):
        return len(self.data)

    def IsClipboardFormatAvailable(self, fmt):
        return fmt in self.data

    def GetClipboardData(self, fmt):
        return self.data[fmt]

    GetClipboardDataHandle = GetClipboardData
    GetGlobalMemory = staticmethod(lambda data: data)

    def EmptyClipboard(self):
        assert self.opened
        self.owner = self.hwnd
        self.data.clear()
        self.sequence += 1

    def SetClipboardData(self, fmt, data):
        assert self.opened
        self.data[fmt] = data
        self.sequence += 1

    def SetClipboardText(self, text, fmt):
        self.SetClipboardData(fmt, text)
        self.wrote_text = True


class ClipboardTests(unittest.TestCase):
    def setUp(self):
        self.fake = _Clipboard()
        for target in ("voxflow.output.clipboard.clipboard", "voxflow.output.typer.win32clipboard"):
            mocked = patch(target, self.fake)
            mocked.start()
            self.addCleanup(mocked.stop)
        self.clip = TemporaryClipboard(10)

    def test_dictation_uses_sequence_after_windows_finishes_writing(self):
        typer = TextTyper(VoxFlowConfig(), clipboard_hwnd=10)
        typer._fallback = Mock()
        with (
            patch("voxflow.output.typer._try_restore_focus"),
            patch("voxflow.output.typer.win32gui.IsWindow", return_value=True),
            patch("voxflow.output.typer.win32gui.GetForegroundWindow", return_value=42),
            patch("voxflow.output.typer.threading.Timer") as timer,
            patch("voxflow.output.typer.keyboard.send") as send,
        ):
            typer.output("这是一句听写", AppContext("gamebuddy", hwnd=42))
            send.assert_called_once_with("ctrl+v")
            typer._fallback.assert_not_called()
            self.assertEqual("这是一句听写", self.fake.data[self.fake.CF_UNICODETEXT])
            typer._clipboard.restore(*timer.call_args.kwargs["args"])
        self.assertEqual("原内容", self.fake.data[self.fake.CF_UNICODETEXT])

    def test_new_owner_immediately_after_close_prevents_paste_and_restore(self):
        close = self.fake.CloseClipboard

        def close_then_copy():
            close()
            self.fake.owner = 99
            self.fake.sequence += 1
            self.fake.data = {self.fake.CF_UNICODETEXT: "新内容"}

        typer = TextTyper(VoxFlowConfig(), clipboard_hwnd=10)
        typer._fallback = Mock()
        with (
            patch.object(self.fake, "CloseClipboard", side_effect=close_then_copy),
            patch("voxflow.output.typer.win32gui.GetForegroundWindow", return_value=42),
            patch("voxflow.output.typer.threading.Timer") as timer,
            patch("voxflow.output.typer.keyboard.send") as send,
        ):
            typer._paste("听写", 42)
            send.assert_not_called()
            typer._fallback.assert_called_once_with("听写")
            timer.assert_not_called()
        self.assertEqual("新内容", self.fake.data[self.fake.CF_UNICODETEXT])

    def test_restore_after_quick_consecutive_pastes(self):
        first = self.clip.put("第一句")
        second = self.clip.put("第二句")
        self.clip.restore(first)
        self.assertEqual("第二句", self.fake.data[self.fake.CF_UNICODETEXT])
        self.clip.restore(second)
        self.assertEqual("原内容", self.fake.data[self.fake.CF_UNICODETEXT])

    def test_user_copy_wins_even_if_text_matches(self):
        for replacement in ("用户新复制的内容", "刚说的话"):
            seq = self.clip.put("刚说的话")
            self.fake.data = {self.fake.CF_UNICODETEXT: replacement}
            self.fake.sequence += 1
            self.clip.restore(seq)
            self.assertEqual(replacement, self.fake.data[self.fake.CF_UNICODETEXT])

    def test_empty_files_and_screenshots(self):
        for snapshot in ({}, {self.fake.CF_HDROP: b"files"}, {self.fake.CF_DIB: b"pixels"}):
            self.fake.data = snapshot.copy()
            seq = self.clip.put("听写")
            self.clip.restore(seq)
            self.assertEqual(snapshot, self.fake.data)

    def test_closed_target_does_not_receive_keys_or_modify_clipboard(self):
        typer = TextTyper(VoxFlowConfig(), clipboard_hwnd=10)
        typer._fallback = Mock()
        with patch("voxflow.output.typer.win32gui.IsWindow", return_value=False), \
                patch("voxflow.output.typer.keyboard.send") as send:
            typer.output("听写", AppContext("editor", hwnd=42))
            send.assert_not_called()
        typer._fallback.assert_called_once_with("听写")
        self.assertEqual(1, self.fake.sequence)

    def test_do_not_send_unrelated_clipboard_contents(self):
        typer = TextTyper(VoxFlowConfig(), clipboard_hwnd=10)
        typer._fallback = Mock()

        def user_copies(_delay):
            self.fake.sequence += 1
            self.fake.data = {self.fake.CF_UNICODETEXT: "新内容"}

        with patch("voxflow.output.typer.time.sleep", side_effect=user_copies), \
                patch("voxflow.output.typer.threading.Timer") as timer, \
                patch("voxflow.output.typer.keyboard.send") as send:
            typer._paste("听写", 42)
            send.assert_not_called()
            timer.assert_called_once()
            typer._clipboard.restore(*timer.call_args.kwargs["args"])
        self.assertEqual("新内容", self.fake.data[self.fake.CF_UNICODETEXT])

    def test_repasting_waits_for_release_and_restores_clipboard(self):
        typer = TextTyper(VoxFlowConfig(), clipboard_hwnd=10)
        with patch("voxflow.output.typer.ctypes.windll.user32.GetAsyncKeyState",
                   side_effect=[0x8000, 0, 0, 0, 0, 0]), \
                patch("voxflow.output.typer.win32gui.IsWindow", return_value=True), \
                patch("voxflow.output.typer.win32gui.GetForegroundWindow", return_value=42), \
                patch("voxflow.output.typer.time.sleep") as sleep, \
                patch("voxflow.output.typer.threading.Timer") as timer, \
                patch("voxflow.output.typer.keyboard.send") as send:
            typer.repaste("最近一句", AppContext("editor", hwnd=42))
            sleep.assert_any_call(0.01)
            send.assert_called_once_with("ctrl+v")
            self.assertEqual("最近一句", self.fake.data[self.fake.CF_UNICODETEXT])
            typer._clipboard.restore(*timer.call_args.kwargs["args"])
        self.assertEqual("原内容", self.fake.data[self.fake.CF_UNICODETEXT])
