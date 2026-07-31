"""Render deterministic meeting-panel screenshots for visual QA."""

from __future__ import annotations

import argparse
import sys
import tempfile
import time
import wave
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PIL import ImageGrab

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from voxflow.config import VoxFlowConfig
from voxflow.meeting.service import MeetingService, MeetingStore
from voxflow.ui.app import VoxFlowApp


def _write_preview_audio(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    samples = np.zeros(16_000 * 12, dtype=np.int16)
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16_000)
        wav.writeframes(samples.tobytes())


def _capture(app: VoxFlowApp, path: Path) -> None:
    app.update_idletasks()
    for _ in range(8):
        app.update()
        time.sleep(0.05)
    x = app.winfo_rootx()
    y = app.winfo_rooty()
    width = app.winfo_width()
    height = app.winfo_height()
    ImageGrab.grab((x, y, x + width, y + height)).save(path)
    app.destroy()


def _build_app(service: MeetingService, geometry: str = "860x640+80+80") -> VoxFlowApp:
    app = VoxFlowApp(VoxFlowConfig(device="cpu"), meeting_service=service)
    app.geometry(geometry)
    app._switch_panel("meeting")
    return app


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as temp:
        store = MeetingStore(Path(temp) / "empty")
        service = MeetingService(
            SimpleNamespace(model_size="sensevoice-small", device="cpu", language=None),
            store,
        )
        _capture(_build_app(service), args.output_dir / "meeting-empty.png")

        completed_store = MeetingStore(Path(temp) / "completed")
        source = Path(temp) / "产品周会.mp4"
        source.touch()
        record = completed_store.create(source, 3)
        record.update({
            "status": "completed",
            "progress": 100,
            "stage": "处理完成",
            "duration_ms": 3_245_000,
            "speakers": {"0": "说话人 1", "1": "说话人 2", "2": "说话人 3"},
            "segments": [
                {
                    "start_ms": 12_000,
                    "end_ms": 18_000,
                    "speaker": "0",
                    "text": "我们先确认一下这周的版本范围。",
                },
                {
                    "start_ms": 18_500,
                    "end_ms": 25_000,
                    "speaker": "1",
                    "text": "前端部分已经完成，接口还差两个。",
                },
                {
                    "start_ms": 26_000,
                    "end_ms": 32_000,
                    "speaker": "2",
                    "text": "上线前我会再跑一轮验收。",
                },
            ],
        })
        completed_store.save(record)
        _write_preview_audio(completed_store.audio_path(record["id"]))
        completed_service = MeetingService(
            SimpleNamespace(model_size="sensevoice-small", device="cpu", language=None),
            completed_store,
        )
        _capture(
            _build_app(completed_service, "740x476+80+80"),
            args.output_dir / "meeting-completed-default.png",
        )


if __name__ == "__main__":
    main()
