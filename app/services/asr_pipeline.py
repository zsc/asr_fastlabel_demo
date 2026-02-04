from __future__ import annotations

import json
import time
from pathlib import Path
from typing import List, Optional

from app.models.schemas import BackendTranscript, Span
from app.services import align, storage
from app.services.asr_backends.mock_funasr import MockFunASRBackend
from app.services.asr_backends.mock_whisper import MockWhisperBackend
from app.utils.pydantic_compat import model_dump


def run_mock_asr(project_id: str, audio_id: str, duration_ms: int, wav_path: Optional[Path]) -> List[Span]:
    """
    MVP pipeline: run two mock backends and build spans.
    """
    paths = storage.audio_paths(project_id, audio_id)

    backends = [MockWhisperBackend(), MockFunASRBackend()]
    transcripts: List[BackendTranscript] = []
    for backend in backends:
        t = backend.transcribe(wav_path=wav_path, duration_ms=duration_ms)
        transcripts.append(t)
        out_dir = paths["asr"]
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / f"{backend.backend_id}.json").write_text(
            json.dumps(model_dump(t), ensure_ascii=False, indent=2), encoding="utf-8"
        )

    spans = align.build_spans(transcripts)
    state = storage.load_audio_state(project_id, audio_id)
    state.spans = spans
    storage.commit_audio_state(state)
    storage.append_event(
        project_id,
        audio_id,
        {"ts": int(time.time()), "type": "run_asr", "backend_ids": [b.backend_id for b in backends]},
    )
    return spans

