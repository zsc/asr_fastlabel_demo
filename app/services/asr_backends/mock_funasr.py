from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Optional

from app.models.schemas import BackendTranscript, Segment, Word
from app.services.asr_backends.base import ASRBackend
from app.services.audio import compute_segment_windows


class MockFunASRBackend(ASRBackend):
    backend_id = "mock_funasr"
    display_name = "Mock FunASR"

    def transcribe(self, wav_path: Optional[Path], duration_ms: int) -> BackendTranscript:
        windows = compute_segment_windows(duration_ms, window_ms=2500)
        segments = []
        for i, (start_ms, end_ms) in enumerate(windows):
            # Often agrees with the other mock backend, but introduces periodic disagreements.
            text = f"segment {i} pinyin fast label"
            if i % 5 == 0:
                text = f"segment {i} ping yin fastlabel"
            if i % 7 == 3:
                # One common ASR error example
                text = "Jones Smith"
            if i % 11 == 5:
                text = f"segment {i} piny in fast label"
            words = _words_for(text, start_ms, end_ms)
            segments.append(Segment(start_ms=start_ms, end_ms=end_ms, text=text, words=words))
        return BackendTranscript(backend_id=self.backend_id, segments=segments)


def _words_for(text: str, start_ms: int, end_ms: int) -> list:
    parts = text.split()
    if not parts:
        return []
    total = max(1, end_ms - start_ms)
    step = int(total / len(parts)) or 1
    words = []
    t = start_ms
    for w in parts:
        w_start = t
        w_end = min(end_ms, t + step)
        conf = _conf(text, w)
        words.append(Word(w=w, start_ms=w_start, end_ms=w_end, conf=conf))
        t = w_end
    return words


def _conf(seed_text: str, w: str) -> float:
    h = hashlib.sha1((seed_text + "|" + w).encode("utf-8")).hexdigest()
    v = int(h[:8], 16) / 0xFFFFFFFF
    return 0.45 + 0.45 * v
