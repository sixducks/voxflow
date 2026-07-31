from __future__ import annotations

import shutil
import tempfile
import threading
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np

from voxflow.meeting.service import (
    MeetingService,
    MeetingStore,
    format_time,
    normalize_segments,
    render_srt,
    render_text,
    speaker_name,
    speaker_sort_key,
)


class _FakeMeetingModel:
    def generate(self, **_kwargs):
        return [{
            "text": "大家好开始开会",
            "sentence_info": [
                {"start": 0, "end": 1200, "spk": 0, "text": "大家好。"},
                {"start": 1300, "end": 2600, "spk": 1, "text": "开始开会。"},
            ],
        }]


def _write_silence(path: Path, seconds: float = 3.0) -> None:
    samples = np.zeros(int(16_000 * seconds), dtype=np.int16)
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16_000)
        wav.writeframes(samples.tobytes())


class MeetingFormattingTests(unittest.TestCase):
    def test_normalizes_speaker_segments_and_fallback(self):
        segments = normalize_segments({
            "sentence_info": [
                {"start": 900, "end": 1500, "spk": "SPEAKER_01", "sentence": "第二句"},
                {"start": 0, "end": 800, "spk": "SPEAKER_00", "text": "第一句"},
                {"start": 1500, "end": 1700, "spk": "SPEAKER_02", "text": "。"},
            ],
        }, 2000)
        self.assertEqual(["第一句", "第二句"], [item["text"] for item in segments])
        self.assertEqual("SPEAKER_00", segments[0]["speaker"])

        fallback = normalize_segments({"text": "只有一位说话人"}, 2500)
        self.assertEqual(1, len(fallback))
        self.assertEqual(2500, fallback[0]["end_ms"])

    def test_formats_text_and_srt_after_rename(self):
        record = {
            "title": "周会",
            "speakers": {"0": "张三", "1": "李四"},
            "segments": [
                {"start_ms": 1000, "end_ms": 2200, "speaker": "0", "text": "大家好。"},
                {"start_ms": 2300, "end_ms": 4000, "speaker": "1", "text": "开始吧。"},
            ],
        }
        text = render_text(record)
        srt = render_srt(record)
        self.assertIn("[00:01] 张三", text)
        self.assertIn("00:00:01,000 --> 00:00:02,200", srt)
        self.assertIn("李四：开始吧。", srt)

    def test_handles_non_numeric_speaker_labels(self):
        record = {"speakers": {}, "segments": []}
        self.assertEqual("说话人 3", speaker_name(record, "SPEAKER_02"))
        self.assertLess(speaker_sort_key("SPEAKER_02"), speaker_sort_key("SPEAKER_10"))
        self.assertEqual("01:01:01", format_time(3_661_000))


class MeetingStoreTests(unittest.TestCase):
    def test_persists_renames_and_deletes_only_meeting_folder(self):
        with tempfile.TemporaryDirectory() as temp:
            store = MeetingStore(Path(temp))
            source = Path(temp) / "weekly.wav"
            _write_silence(source)
            record = store.create(source, None)
            service = MeetingService(
                SimpleNamespace(model_size="sensevoice-small", device="cpu", language=None),
                store,
            )
            updated = service.rename_speaker(record["id"], "0", "王老师")
            self.assertEqual("王老师", updated["speakers"]["0"])
            self.assertTrue(source.exists())
            service.delete(record["id"])
            self.assertTrue(source.exists())
            self.assertIsNone(store.load(record["id"]))

    def test_marks_interrupted_work_as_failed_on_startup(self):
        with tempfile.TemporaryDirectory() as temp:
            store = MeetingStore(Path(temp))
            source = Path(temp) / "weekly.wav"
            _write_silence(source)
            record = store.create(source, None)
            record["status"] = "processing"
            store.save(record)
            MeetingService(
                SimpleNamespace(model_size="sensevoice-small", device="cpu", language=None),
                store,
            )
            recovered = store.load(record["id"])
            self.assertEqual("failed", recovered["status"])
            self.assertIn("重新处理", recovered["error"])


class MeetingPipelineTests(unittest.TestCase):
    def test_releases_loaded_meeting_model(self):
        with tempfile.TemporaryDirectory() as temp:
            service = MeetingService(
                SimpleNamespace(model_size="sensevoice-small", device="cpu", language=None),
                MeetingStore(Path(temp)),
            )
            service._model = object()
            service._release_model()
            self.assertIsNone(service._model)

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg is not installed")
    def test_ffmpeg_creates_16k_mono_pcm(self):
        with tempfile.TemporaryDirectory() as temp:
            temp_path = Path(temp)
            source = temp_path / "source.wav"
            target = temp_path / "converted.wav"
            _write_silence(source, seconds=0.5)
            MeetingService._convert_to_wav(source, target)
            with wave.open(str(target), "rb") as wav:
                self.assertEqual(1, wav.getnchannels())
                self.assertEqual(16_000, wav.getframerate())
                self.assertEqual(2, wav.getsampwidth())

    def test_runs_local_pipeline_and_saves_speaker_segments(self):
        with tempfile.TemporaryDirectory() as temp:
            temp_path = Path(temp)
            source = temp_path / "meeting.wav"
            _write_silence(source)
            store = MeetingStore(temp_path / "records")
            service = MeetingService(
                SimpleNamespace(model_size="sensevoice-small", device="cpu", language=None),
                store,
            )
            completed = threading.Event()
            holder = {}

            def _copy_audio(src: Path, target: Path) -> None:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, target)

            def _done(result: dict) -> None:
                holder["result"] = result
                holder["busy_at_done"] = service.is_running
                completed.set()

            with (
                mock.patch.object(service, "_get_model", return_value=_FakeMeetingModel()),
                mock.patch.object(service, "_convert_to_wav", side_effect=_copy_audio),
            ):
                record = service.start(
                    str(source),
                    expected_speakers=2,
                    on_done=_done,
                    on_error=lambda result: (holder.setdefault("error", result), completed.set()),
                )
                self.assertTrue(completed.wait(3), "meeting worker did not finish")

            self.assertNotIn("error", holder)
            saved = store.load(record["id"])
            self.assertEqual("completed", saved["status"])
            self.assertEqual(2, len(saved["speakers"]))
            self.assertEqual(2, len(saved["segments"]))
            self.assertTrue(store.audio_path(record["id"]).exists())
            self.assertFalse(holder["busy_at_done"])


if __name__ == "__main__":
    unittest.main()
