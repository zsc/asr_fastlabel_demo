from __future__ import annotations

from typing import Dict

from fastapi import APIRouter, Query

from app.services import storage
from app.services.asr_pipeline import run_mock_asr


router = APIRouter(prefix="/api/demo", tags=["demo"])


@router.post("/bootstrap")
def bootstrap(run_asr: bool = Query(default=True), force_asr: bool = Query(default=False)) -> Dict:
    """
    Ensure a stable demo project/audio exists (using repo `test.wav` if available),
    optionally run mock ASR, and return IDs for the UI to load.
    """
    project = storage.ensure_demo_project()
    audio_meta, audio_state = storage.ensure_demo_audio(project)

    if run_asr and (force_asr or not audio_state.spans):
        duration_ms = audio_meta.duration_ms or 60_000
        paths = storage.audio_paths(project.project_id, audio_meta.audio_id)
        wav_path = paths["wav"] if paths["wav"].exists() else None
        run_mock_asr(project.project_id, audio_meta.audio_id, duration_ms=duration_ms, wav_path=wav_path)

    return {
        "project_id": project.project_id,
        "audio_id": audio_meta.audio_id,
        "filename": audio_meta.filename,
        "duration_ms": audio_meta.duration_ms,
        "stream_url": f"/api/audio/{audio_meta.audio_id}/stream",
    }
