from __future__ import annotations

import os
import shutil
import subprocess
import math
import struct
import wave
from pathlib import Path
from typing import Optional, Tuple


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None


def _run(cmd: list, timeout_s: int = 60) -> None:
    subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout_s)


def convert_to_browser_mp3(src_path: Path, dst_path: Path) -> bool:
    if not ffmpeg_available():
        return False
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(src_path),
        "-vn",
        "-codec:a",
        "libmp3lame",
        "-q:a",
        "4",
        str(dst_path),
    ]
    _run(cmd)
    return True


def convert_to_wav_mono16k(src_path: Path, dst_path: Path) -> bool:
    if not ffmpeg_available():
        return False
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(src_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        str(dst_path),
    ]
    _run(cmd)
    return True


def wav_duration_ms(wav_path: Path) -> Optional[int]:
    try:
        with wave.open(str(wav_path), "rb") as wf:
            frames = wf.getnframes()
            rate = wf.getframerate()
            if rate <= 0:
                return None
            return int(frames * 1000 / rate)
    except Exception:
        return None


def ensure_browser_audio(original_path: Path, browser_mp3_path: Path) -> Path:
    if browser_mp3_path.exists():
        return browser_mp3_path
    if original_path.suffix.lower() in {".mp3", ".ogg", ".wav"}:
        return original_path
    if convert_to_browser_mp3(original_path, browser_mp3_path):
        return browser_mp3_path
    return original_path


def ensure_processed_wav(original_path: Path, wav_path: Path) -> Optional[Path]:
    if wav_path.exists():
        return wav_path
    if original_path.suffix.lower() == ".wav":
        # Best effort: copy as processed wav.
        wav_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.copyfile(original_path, wav_path)
            return wav_path
        except Exception:
            return None
    if convert_to_wav_mono16k(original_path, wav_path):
        return wav_path
    return None


def safe_write_upload(upload_bytes: bytes, dst_path: Path) -> None:
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dst_path.with_suffix(dst_path.suffix + ".tmp")
    tmp_path.write_bytes(upload_bytes)
    os.replace(tmp_path, dst_path)


def infer_extension(filename: str) -> str:
    if "." not in filename:
        return ""
    ext = "." + filename.rsplit(".", 1)[-1]
    return ext.lower()


def compute_segment_windows(duration_ms: int, window_ms: int = 2500) -> list:
    windows = []
    t = 0
    while t < duration_ms:
        end = min(duration_ms, t + window_ms)
        windows.append((t, end))
        t = end
    if not windows:
        windows = [(0, window_ms)]
    return windows


def generate_test_wav(path: Path, duration_ms: int = 30_000, sample_rate: int = 16000) -> None:
    """
    Generate a deterministic test wav: periodic short beeps so playback is obvious.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    total_frames = int(sample_rate * max(0.5, duration_ms / 1000.0))
    beep_period_s = 2.0
    beep_len_s = 0.25
    freq_hz = 440.0
    amp = 0.12

    frames = bytearray()
    for i in range(total_frames):
        t = i / sample_rate
        in_beep = (t % beep_period_s) < beep_len_s
        if in_beep:
            v = int(amp * 32767.0 * math.sin(2.0 * math.pi * freq_hz * t))
        else:
            v = 0
        frames.extend(struct.pack("<h", v))

    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(frames))
