"""Run one real local FunASR + CAM++ meeting transcription UAT."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import threading
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from voxflow.config import VoxFlowConfig
from voxflow.meeting.service import MeetingService, MeetingStore


def _read_pcm(path: Path) -> tuple[bytes, int]:
    with wave.open(str(path), "rb") as wav:
        return wav.readframes(wav.getnframes()), wav.getframerate()


def _build_two_speaker_mp4(cache_root: Path, output: Path) -> None:
    speaker1_a = cache_root / "examples" / "speaker1_a_cn_16k.wav"
    speaker1_b = cache_root / "examples" / "speaker1_b_cn_16k.wav"
    speaker2_a = cache_root / "examples" / "speaker2_a_cn_16k.wav"
    if not all(path.is_file() for path in (speaker1_a, speaker1_b, speaker2_a)):
        raise FileNotFoundError("CAM++ 双人示例音频不存在")

    combined = output.with_name("two-speakers.wav")
    speaker1_a_pcm, sample_rate = _read_pcm(speaker1_a)
    speaker1_b_pcm, speaker1_b_rate = _read_pcm(speaker1_b)
    speaker2_a_pcm, speaker2_rate = _read_pcm(speaker2_a)
    if speaker1_b_rate != sample_rate or speaker2_rate != sample_rate:
        raise RuntimeError("示例音频采样率不一致")
    silence = b"\0\0" * int(sample_rate * 0.6)
    with wave.open(str(combined), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(
            speaker1_a_pcm + silence
            + speaker2_a_pcm + silence
            + speaker1_b_pcm + silence
            + speaker2_a_pcm
        )

    command = [
        MeetingService._find_ffmpeg(),
        "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(combined),
        "-c:a", "aac", "-b:a", "128k",
        str(output),
    ]
    completed = subprocess.run(command, capture_output=True, text=True)
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.strip() or "无法生成 UAT MP4")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument(
        "--cache-root",
        type=Path,
        default=(
            Path.home()
            / ".cache"
            / "modelscope"
            / "hub"
            / "models"
            / "iic"
            / "speech_campplus_sv_zh-cn_16k-common"
        ),
    )
    parser.add_argument("--device", choices=["cuda", "cpu"], default="cuda")
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    media_path = args.output_dir / "two-speaker-meeting.mp4"
    _build_two_speaker_mp4(args.cache_root, media_path)
    print(f"UAT media: {media_path}", flush=True)

    with tempfile.TemporaryDirectory() as temp:
        store = MeetingStore(Path(temp) / "meetings")
        service = MeetingService(
            VoxFlowConfig(device=args.device, language=None),
            store,
        )
        finished = threading.Event()
        holder = {}

        def _progress(_meeting_id: str, progress: int, detail: str) -> None:
            print(f"[{progress:3d}%] {detail}", flush=True)

        def _done(record: dict) -> None:
            holder["record"] = record
            finished.set()

        def _error(record: dict) -> None:
            holder["error"] = record
            finished.set()

        service.start(
            str(media_path),
            expected_speakers=2,
            on_progress=_progress,
            on_done=_done,
            on_error=_error,
        )
        if not finished.wait(900):
            raise TimeoutError("真实模型 UAT 15 分钟内未完成")
        if "error" in holder:
            raise RuntimeError(holder["error"].get("error", "真实模型 UAT 失败"))
        record = holder["record"]
        result_path = args.output_dir / "real-meeting-result.json"
        result_path.write_text(
            json.dumps(record, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(
            f"UAT complete: {len(record['speakers'])} speakers, "
            f"{len(record['segments'])} segments",
            flush=True,
        )
        print(f"Result: {result_path}", flush=True)


if __name__ == "__main__":
    main()
