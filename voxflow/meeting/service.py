from __future__ import annotations

import datetime as _dt
import json
import logging
import os
import re
import shutil
import subprocess
import threading
import uuid
import wave
from pathlib import Path
from typing import Callable, Optional

import numpy as np

from ..config import ROOT

log = logging.getLogger(__name__)

ProgressCallback = Callable[[str, int, str], None]
DoneCallback = Callable[[dict], None]
ErrorCallback = Callable[[dict], None]

_MEETINGS_ROOT = ROOT / "data" / "meetings"
_SUPPORTED_EXTENSIONS = {
    ".mp4", ".m4a", ".mp3", ".wav", ".flac", ".aac", ".mov", ".mkv", ".webm",
}


class MeetingBusyError(RuntimeError):
    pass


class MeetingStore:
    def __init__(self, root: Path = _MEETINGS_ROOT) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def create(self, source_path: Path, expected_speakers: Optional[int]) -> dict:
        meeting_id = (
            _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
            + "-"
            + uuid.uuid4().hex[:8]
        )
        now = _dt.datetime.now().isoformat(timespec="seconds")
        record = {
            "id": meeting_id,
            "title": source_path.stem,
            "source_name": source_path.name,
            "source_path": str(source_path),
            "created_at": now,
            "updated_at": now,
            "status": "queued",
            "progress": 0,
            "stage": "等待处理",
            "error": "",
            "duration_ms": 0,
            "expected_speakers": expected_speakers,
            "speakers": {},
            "segments": [],
        }
        self.save(record)
        return record

    def meeting_dir(self, meeting_id: str) -> Path:
        path = (self.root / meeting_id).resolve()
        root = self.root.resolve()
        if path.parent != root:
            raise ValueError("非法会议 ID")
        return path

    def audio_path(self, meeting_id: str) -> Path:
        return self.meeting_dir(meeting_id) / "audio.wav"

    def save(self, record: dict) -> None:
        record = dict(record)
        record["updated_at"] = _dt.datetime.now().isoformat(timespec="seconds")
        folder = self.meeting_dir(record["id"])
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / "meeting.json"
        temp = folder / "meeting.json.tmp"
        payload = json.dumps(record, ensure_ascii=False, indent=2)
        with self._lock:
            temp.write_text(payload, encoding="utf-8")
            os.replace(temp, target)

    def load(self, meeting_id: str) -> Optional[dict]:
        path = self.meeting_dir(meeting_id) / "meeting.json"
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, json.JSONDecodeError):
            return None

    def list(self) -> list[dict]:
        records = []
        for path in self.root.glob("*/meeting.json"):
            try:
                records.append(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, ValueError, json.JSONDecodeError):
                log.warning("跳过损坏的会议记录: %s", path)
        records.sort(key=lambda item: item.get("created_at", ""), reverse=True)
        return records

    def delete(self, meeting_id: str) -> None:
        folder = self.meeting_dir(meeting_id)
        if folder.exists():
            shutil.rmtree(folder)


def _clean_rich_text(text: str) -> str:
    try:
        from funasr.utils.postprocess_utils import rich_transcription_postprocess

        return rich_transcription_postprocess(text).strip()
    except Exception:
        return re.sub(r"<\|[^|]*\|>", "", text).strip()


def normalize_segments(result: dict, duration_ms: int) -> list[dict]:
    segments = []
    for item in result.get("sentence_info") or []:
        text = item.get("text") or item.get("sentence") or ""
        text = _clean_rich_text(str(text))
        if not text or not any(character.isalnum() for character in text):
            continue
        start = max(0, int(item.get("start", 0) or 0))
        end = max(start, int(item.get("end", start) or start))
        speaker = str(item.get("spk", 0))
        segments.append({
            "start_ms": start,
            "end_ms": end,
            "speaker": speaker,
            "text": text,
        })

    if not segments:
        text = _clean_rich_text(str(result.get("text", "")))
        if text:
            segments.append({
                "start_ms": 0,
                "end_ms": max(0, duration_ms),
                "speaker": "0",
                "text": text,
            })

    segments.sort(key=lambda item: (item["start_ms"], item["end_ms"]))
    return segments


def format_time(milliseconds: int, *, srt: bool = False) -> str:
    milliseconds = max(0, int(milliseconds))
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    seconds, millis = divmod(remainder, 1_000)
    if srt:
        return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"
    if hours:
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
    return f"{minutes:02d}:{seconds:02d}"


def speaker_sort_key(speaker: str) -> tuple[int, str]:
    value = str(speaker)
    match = re.search(r"\d+", value)
    return (int(match.group()) if match else 999_999, value)


def speaker_name(record: dict, speaker: str) -> str:
    mapping = record.get("speakers", {})
    speaker = str(speaker)
    if speaker in mapping:
        return mapping[speaker]
    number, _ = speaker_sort_key(speaker)
    return f"说话人 {number + 1}" if number < 999_999 else f"说话人 {speaker}"


def render_text(record: dict, *, include_title: bool = True) -> str:
    lines = [record.get("title", "会议转写"), ""] if include_title else []
    for segment in record.get("segments", []):
        name = speaker_name(record, str(segment["speaker"]))
        lines.append(f"[{format_time(segment['start_ms'])}] {name}")
        lines.append(segment["text"])
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_srt(record: dict) -> str:
    blocks = []
    for index, segment in enumerate(record.get("segments", []), start=1):
        name = speaker_name(record, str(segment["speaker"]))
        blocks.append(
            f"{index}\n"
            f"{format_time(segment['start_ms'], srt=True)} --> "
            f"{format_time(segment['end_ms'], srt=True)}\n"
            f"{name}：{segment['text']}"
        )
    return "\n\n".join(blocks) + ("\n" if blocks else "")


class MeetingService:
    def __init__(self, config, store: Optional[MeetingStore] = None) -> None:
        self._config = config
        self._store = store or MeetingStore()
        self._model = None
        self._model_lock = threading.Lock()
        self._run_lock = threading.Lock()
        self._mark_interrupted_records()

    @property
    def supported_extensions(self) -> set[str]:
        return set(_SUPPORTED_EXTENSIONS)

    @property
    def is_running(self) -> bool:
        return self._run_lock.locked()

    def list_records(self) -> list[dict]:
        return self._store.list()

    def get_record(self, meeting_id: str) -> Optional[dict]:
        return self._store.load(meeting_id)

    def start(
        self,
        source_path: str,
        *,
        expected_speakers: Optional[int] = None,
        on_progress: Optional[ProgressCallback] = None,
        on_done: Optional[DoneCallback] = None,
        on_error: Optional[ErrorCallback] = None,
        record_id: Optional[str] = None,
    ) -> dict:
        source = Path(source_path)
        if source.suffix.lower() not in _SUPPORTED_EXTENSIONS:
            raise ValueError("不支持该文件格式")
        if not source.is_file():
            raise FileNotFoundError("会议文件不存在或已被移动")
        if not self._run_lock.acquire(blocking=False):
            raise MeetingBusyError("已有会议正在处理，请等待完成")

        try:
            if record_id:
                record = self._store.load(record_id)
                if record is None:
                    raise FileNotFoundError("会议记录不存在")
                record.update({
                    "source_path": str(source),
                    "source_name": source.name,
                    "expected_speakers": expected_speakers,
                    "status": "queued",
                    "progress": 0,
                    "stage": "等待处理",
                    "error": "",
                    "segments": [],
                    "speakers": {},
                })
                self._store.save(record)
            else:
                record = self._store.create(source, expected_speakers)
        except Exception:
            self._run_lock.release()
            raise

        worker = threading.Thread(
            target=self._run,
            args=(record["id"], on_progress, on_done, on_error),
            daemon=True,
            name=f"meeting-{record['id']}",
        )
        worker.start()
        return record

    def retry(
        self,
        meeting_id: str,
        *,
        on_progress: Optional[ProgressCallback] = None,
        on_done: Optional[DoneCallback] = None,
        on_error: Optional[ErrorCallback] = None,
    ) -> dict:
        record = self._store.load(meeting_id)
        if record is None:
            raise FileNotFoundError("会议记录不存在")
        return self.start(
            record["source_path"],
            expected_speakers=record.get("expected_speakers"),
            on_progress=on_progress,
            on_done=on_done,
            on_error=on_error,
            record_id=meeting_id,
        )

    def rename_speaker(self, meeting_id: str, speaker: str, name: str) -> dict:
        record = self._store.load(meeting_id)
        if record is None:
            raise FileNotFoundError("会议记录不存在")
        speaker = str(speaker)
        number, _ = speaker_sort_key(speaker)
        fallback = f"说话人 {number + 1}" if number < 999_999 else f"说话人 {speaker}"
        record.setdefault("speakers", {})[speaker] = name.strip() or fallback
        self._store.save(record)
        return record

    def delete(self, meeting_id: str) -> None:
        self._store.delete(meeting_id)

    def export(self, meeting_id: str, output_path: str) -> None:
        record = self._store.load(meeting_id)
        if record is None:
            raise FileNotFoundError("会议记录不存在")
        target = Path(output_path)
        content = render_srt(record) if target.suffix.lower() == ".srt" else render_text(record)
        target.write_text(content, encoding="utf-8-sig")

    def play_speaker(self, meeting_id: str, speaker: str, max_seconds: float = 10.0) -> None:
        record = self._store.load(meeting_id)
        if record is None:
            raise FileNotFoundError("会议记录不存在")
        candidates = [
            segment for segment in record.get("segments", [])
            if str(segment.get("speaker")) == str(speaker)
        ]
        if not candidates:
            raise ValueError("没有可试听的语音片段")
        segment = max(
            candidates,
            key=lambda item: min(
                max_seconds * 1000,
                max(0, item["end_ms"] - item["start_ms"]),
            ),
        )
        audio_path = self._store.audio_path(meeting_id)
        samples, sample_rate = self._read_excerpt(
            audio_path,
            segment["start_ms"],
            min(segment["end_ms"], segment["start_ms"] + int(max_seconds * 1000)),
        )
        import sounddevice as sd

        sd.stop()
        sd.play(samples, sample_rate)

    def stop_playback(self) -> None:
        try:
            import sounddevice as sd

            sd.stop()
        except Exception:
            pass

    def _notify(
        self,
        meeting_id: str,
        progress: int,
        stage: str,
        detail: str,
        callback: Optional[ProgressCallback],
    ) -> dict:
        record = self._store.load(meeting_id)
        if record is None:
            raise FileNotFoundError("会议记录不存在")
        record.update({
            "status": "processing",
            "progress": max(0, min(100, int(progress))),
            "stage": stage,
            "error": "",
        })
        self._store.save(record)
        if callback:
            callback(meeting_id, record["progress"], detail or stage)
        return record

    def _run(
        self,
        meeting_id: str,
        on_progress: Optional[ProgressCallback],
        on_done: Optional[DoneCallback],
        on_error: Optional[ErrorCallback],
    ) -> None:
        model = None
        completed_record = None
        failed_record = None
        try:
            record = self._store.load(meeting_id)
            if record is None:
                raise FileNotFoundError("会议记录不存在")
            source = Path(record["source_path"])
            audio_path = self._store.audio_path(meeting_id)

            self._notify(meeting_id, 5, "提取音频", "正在读取会议文件", on_progress)
            self._convert_to_wav(source, audio_path)
            duration_ms = self._wav_duration_ms(audio_path)

            self._notify(
                meeting_id, 18, "准备模型",
                "首次使用可能需要下载本地会议模型", on_progress,
            )
            model = self._get_model()

            self._notify(
                meeting_id, 30, "分析说话人",
                "正在检测语音、转写并区分说话人", on_progress,
            )
            generate_kwargs = {
                "input": str(audio_path),
                "cache": {},
                "batch_size_s": 60,
            }
            expected = record.get("expected_speakers")
            if expected:
                generate_kwargs["preset_spk_num"] = int(expected)

            with self._model_lock:
                result = model.generate(**generate_kwargs)

            if not result:
                raise RuntimeError("没有识别到可转写的语音")
            segments = normalize_segments(result[0], duration_ms)
            if not segments:
                raise RuntimeError("没有识别到可转写的语音")

            self._notify(
                meeting_id, 92, "整理结果",
                "正在生成带时间戳的逐字稿", on_progress,
            )
            speaker_ids = sorted(
                {str(item["speaker"]) for item in segments},
                key=speaker_sort_key,
            )
            record = self._store.load(meeting_id) or record
            record.update({
                "status": "completed",
                "progress": 100,
                "stage": "处理完成",
                "error": "",
                "duration_ms": duration_ms,
                "segments": segments,
                "speakers": {
                    speaker: f"说话人 {index + 1}"
                    for index, speaker in enumerate(speaker_ids)
                },
            })
            self._store.save(record)
            if on_progress:
                on_progress(meeting_id, 100, "处理完成，可以为说话人命名")
            completed_record = record
        except Exception as exc:
            log.exception("会议转写失败: %s", meeting_id)
            record = self._store.load(meeting_id) or {"id": meeting_id}
            record.update({
                "status": "failed",
                "stage": "处理失败",
                "error": self._friendly_error(exc),
            })
            try:
                self._store.save(record)
            except Exception:
                log.exception("保存会议错误状态失败")
            failed_record = record
        finally:
            model = None
            self._release_model()
            self._run_lock.release()
        try:
            if failed_record is not None and on_error:
                on_error(failed_record)
            elif completed_record is not None and on_done:
                on_done(completed_record)
        except Exception:
            log.exception("会议任务完成回调失败")

    def _mark_interrupted_records(self) -> None:
        for record in self._store.list():
            if record.get("status") not in {"queued", "processing"}:
                continue
            record.update({
                "status": "failed",
                "stage": "处理已中断",
                "error": "VoxFlow 上次在处理过程中关闭。请确认原始文件仍在，然后重新处理。",
            })
            self._store.save(record)

    def _get_model(self):
        if self._model is not None:
            return self._model
        from funasr import AutoModel

        self._install_funasr_speaker_guard()
        device = "cuda:0" if self._config.device == "cuda" else "cpu"
        self._model = AutoModel(
            model="paraformer-zh",
            vad_model="fsmn-vad",
            vad_kwargs={"max_single_segment_time": 30_000},
            punc_model="ct-punc",
            spk_model="cam++",
            spk_mode="punc_segment",
            device=device,
            disable_update=True,
        )
        return self._model

    @staticmethod
    def _install_funasr_speaker_guard() -> None:
        """Ignore invalid sentence boundaries produced by FunASR 1.3.x.

        Some short SenseVoice sentences carry ``None`` as their start/end after
        punctuation alignment. FunASR's speaker assignment compares those
        values with floats and crashes the whole meeting. Keep valid sentence
        dictionaries (the function mutates them in place) and drop only entries
        that cannot be aligned to audio.
        """
        from funasr.auto import auto_model as auto_model_module

        current = auto_model_module.distribute_spk
        if getattr(current, "_voxflow_guarded", False):
            return

        def _guarded(sentence_list, speaker_output, *args, **kwargs):
            valid = []
            for sentence in sentence_list:
                start = sentence.get("start")
                end = sentence.get("end")
                if isinstance(start, (int, float)) and isinstance(end, (int, float)):
                    valid.append(sentence)
                else:
                    log.warning("跳过无有效时间边界的说话人句段: %r", sentence.get("text", ""))
            return current(valid, speaker_output, *args, **kwargs)

        _guarded._voxflow_guarded = True
        auto_model_module.distribute_spk = _guarded

    def _release_model(self) -> None:
        if self._model is None:
            return
        self._model = None
        try:
            import gc
            import torch

            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            log.debug("释放会议模型缓存失败", exc_info=True)

    @staticmethod
    def _find_ffmpeg() -> str:
        bundled = ROOT / "ffmpeg.exe"
        if bundled.is_file():
            return str(bundled)
        try:
            import imageio_ffmpeg

            executable = imageio_ffmpeg.get_ffmpeg_exe()
            if executable and Path(executable).is_file():
                return executable
        except Exception:
            pass
        executable = shutil.which("ffmpeg")
        if executable:
            return executable
        raise RuntimeError("未找到 FFmpeg，无法读取 MP4/M4A 等会议文件")

    @classmethod
    def _convert_to_wav(cls, source: Path, target: Path) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        command = [
            cls._find_ffmpeg(),
            "-y",
            "-hide_banner",
            "-loglevel", "error",
            "-i", str(source),
            "-vn",
            "-ac", "1",
            "-ar", "16000",
            "-c:a", "pcm_s16le",
            str(target),
        ]
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            creationflags=flags,
            timeout=None,
        )
        if completed.returncode != 0 or not target.is_file():
            detail = (completed.stderr or "").strip().splitlines()
            reason = detail[-1] if detail else "音频解码失败"
            raise RuntimeError(reason)

    @staticmethod
    def _wav_duration_ms(path: Path) -> int:
        with wave.open(str(path), "rb") as wav:
            return int(wav.getnframes() / wav.getframerate() * 1000)

    @staticmethod
    def _read_excerpt(path: Path, start_ms: int, end_ms: int) -> tuple[np.ndarray, int]:
        with wave.open(str(path), "rb") as wav:
            sample_rate = wav.getframerate()
            channels = wav.getnchannels()
            width = wav.getsampwidth()
            if width != 2:
                raise ValueError("试听仅支持 16 位 PCM 音频")
            start_frame = max(0, int(start_ms * sample_rate / 1000))
            end_frame = max(start_frame, int(end_ms * sample_rate / 1000))
            wav.setpos(min(start_frame, wav.getnframes()))
            raw = wav.readframes(min(end_frame - start_frame, wav.getnframes() - start_frame))
        samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        if channels > 1:
            samples = samples.reshape(-1, channels).mean(axis=1)
        if not len(samples):
            raise ValueError("该说话人的片段太短，无法试听")
        return samples, sample_rate

    @staticmethod
    def _friendly_error(exc: Exception) -> str:
        message = str(exc).strip()
        lowered = message.lower()
        if "ffmpeg" in lowered:
            return "缺少 FFmpeg，无法读取该媒体文件。请安装 FFmpeg 后重试。"
        if "cuda" in lowered or "out of memory" in lowered:
            return "显存不足。请关闭占用显卡的程序，或在“语音模型”中改用 CPU 后重启。"
        if "download" in lowered or "network" in lowered or "connect" in lowered:
            return "会议模型下载失败。首次使用需要联网，下载完成后即可离线使用。"
        if "不存在" in message or "not found" in lowered:
            return "原始会议文件不存在或已被移动，请重新选择文件。"
        return message or "处理失败，请重试。"
