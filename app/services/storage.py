from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path
from typing import Dict, Optional, Tuple

from app.models.schemas import AudioMeta, AudioState, Project
from app.utils.pydantic_compat import model_dump, model_validate


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def projects_dir() -> Path:
    override = os.getenv("PFD_PROJECTS_DIR")
    if override:
        return Path(override).expanduser().resolve()
    return _repo_root() / "app" / "projects"


def _audio_index_path() -> Path:
    return projects_dir() / "audio_index.json"


def _now_ts() -> int:
    return int(time.time())


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


def ensure_projects_layout() -> None:
    projects_dir().mkdir(parents=True, exist_ok=True)
    idx = _audio_index_path()
    if not idx.exists():
        idx.write_text("{}", encoding="utf-8")


def _load_json(path: Path) -> Dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _save_json(path: Path, data: Dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def project_path(project_id: str) -> Path:
    return projects_dir() / project_id


def load_project(project_id: str) -> Project:
    data = _load_json(project_path(project_id) / "project.json")
    return model_validate(Project, data)


def save_project(project: Project) -> None:
    _save_json(project_path(project.project_id) / "project.json", model_dump(project, by_alias=True))


def create_project() -> Project:
    ensure_projects_layout()
    project_id = new_id("p")
    project = Project(project_id=project_id, created_at=_now_ts())
    save_project(project)
    return project


def ensure_demo_project() -> Project:
    ensure_projects_layout()
    project_id = os.getenv("PFD_DEMO_PROJECT_ID", "p_demo")
    p = project_path(project_id) / "project.json"
    if p.exists():
        return load_project(project_id)
    project = Project(project_id=project_id, created_at=_now_ts())
    save_project(project)
    return project


def _update_audio_index(audio_id: str, project_id: str) -> None:
    ensure_projects_layout()
    idx_path = _audio_index_path()
    data = _load_json(idx_path)
    data[audio_id] = project_id
    _save_json(idx_path, data)


def resolve_project_id_for_audio(audio_id: str) -> Optional[str]:
    ensure_projects_layout()
    idx_path = _audio_index_path()
    data = _load_json(idx_path)
    return data.get(audio_id)


def audio_dir(project_id: str, audio_id: str) -> Path:
    return project_path(project_id) / "audio" / audio_id


def audio_paths(project_id: str, audio_id: str) -> Dict[str, Path]:
    base = audio_dir(project_id, audio_id)
    return {
        "base": base,
        "original": base / "original",
        "browser": base / "browser.mp3",
        "wav": base / "processed.wav",
        "asr": base / "asr",
        "state": base / "state.json",
        "events": base / "events.jsonl",
        "history": base / "history",
        "spec_cache": base / "spectrogram_cache",
    }


def init_audio_state(project_id: str, audio_id: str, stripe_sec: int) -> AudioState:
    state = AudioState(audio_id=audio_id, project_id=project_id, stripe_sec=stripe_sec)
    save_audio_state(state)
    # history index 0 snapshot
    write_audio_history_snapshot(state, index=0)
    return state


def load_audio_state(project_id: str, audio_id: str) -> AudioState:
    p = audio_paths(project_id, audio_id)["state"]
    data = _load_json(p)
    return model_validate(AudioState, data)


def save_audio_state(state: AudioState) -> None:
    p = audio_paths(state.project_id, state.audio_id)["state"]
    _save_json(p, model_dump(state))


def append_event(project_id: str, audio_id: str, event: Dict) -> None:
    p = audio_paths(project_id, audio_id)["events"]
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")


def write_audio_history_snapshot(state: AudioState, index: int) -> None:
    history_dir = audio_paths(state.project_id, state.audio_id)["history"]
    history_dir.mkdir(parents=True, exist_ok=True)
    snapshot_path = history_dir / f"{index:05d}.json"
    _save_json(snapshot_path, model_dump(state))


def _load_audio_history_snapshot(project_id: str, audio_id: str, index: int) -> AudioState:
    history_dir = audio_paths(project_id, audio_id)["history"]
    snapshot_path = history_dir / f"{index:05d}.json"
    data = _load_json(snapshot_path)
    return model_validate(AudioState, data)


def commit_audio_state(state: AudioState) -> AudioState:
    """
    Persist a new snapshot; if we are in the middle of history, truncate redo.
    """
    paths = audio_paths(state.project_id, state.audio_id)
    history_dir = paths["history"]
    history_dir.mkdir(parents=True, exist_ok=True)

    # Truncate redo snapshots if needed.
    if state.history_index < state.history_len - 1:
        for i in range(state.history_index + 1, state.history_len):
            p = history_dir / f"{i:05d}.json"
            if p.exists():
                p.unlink()
        state.history_len = state.history_index + 1

    state.history_index += 1
    state.history_len = state.history_index + 1
    save_audio_state(state)
    write_audio_history_snapshot(state, index=state.history_index)
    return state


def undo_audio_state(project_id: str, audio_id: str) -> Tuple[AudioState, bool]:
    state = load_audio_state(project_id, audio_id)
    if state.history_index <= 0:
        return state, False
    state.history_index -= 1
    restored = _load_audio_history_snapshot(project_id, audio_id, state.history_index)
    restored.history_len = state.history_len
    restored.history_index = state.history_index
    save_audio_state(restored)
    return restored, True


def redo_audio_state(project_id: str, audio_id: str) -> Tuple[AudioState, bool]:
    state = load_audio_state(project_id, audio_id)
    if state.history_index >= state.history_len - 1:
        return state, False
    state.history_index += 1
    restored = _load_audio_history_snapshot(project_id, audio_id, state.history_index)
    restored.history_len = state.history_len
    restored.history_index = state.history_index
    save_audio_state(restored)
    return restored, True


def register_audio_in_project(project: Project, audio_meta: AudioMeta) -> None:
    project.audios.append(audio_meta)
    save_project(project)
    _update_audio_index(audio_meta.audio_id, project.project_id)


def ensure_demo_audio(project: Project) -> Tuple[AudioMeta, AudioState]:
    """
    Ensure a stable demo audio exists for a project.
    Uses repo-root `test.wav` when present; otherwise generates a small test wav.
    """
    import shutil

    from app.services.audio import generate_test_wav, wav_duration_ms

    audio_id = os.getenv("PFD_DEMO_AUDIO_ID", "a_demo")
    paths = audio_paths(project.project_id, audio_id)
    base_dir = paths["base"]
    base_dir.mkdir(parents=True, exist_ok=True)

    original_path = paths["original"].with_suffix(".wav")
    if not original_path.exists():
        candidate = _repo_root() / "test.wav"
        if candidate.exists():
            shutil.copyfile(candidate, original_path)
        else:
            generate_test_wav(original_path, duration_ms=30_000)

    processed = None
    if not paths["wav"].exists():
        # Convert/copy into processed.wav
        from app.services import audio as audio_svc

        processed = audio_svc.ensure_processed_wav(original_path, paths["wav"])
    else:
        processed = paths["wav"]

    duration_ms = wav_duration_ms(processed) if processed else None

    audio_meta = next((a for a in project.audios if a.audio_id == audio_id), None)
    if audio_meta is None:
        audio_meta = AudioMeta(
            audio_id=audio_id,
            filename="test.wav",
            created_at=_now_ts(),
            duration_ms=duration_ms,
            stripe_sec=project.stripe_sec,
        )
        register_audio_in_project(project, audio_meta)
    else:
        # Ensure audio_index mapping exists
        _update_audio_index(audio_meta.audio_id, project.project_id)
        if audio_meta.duration_ms is None and duration_ms is not None:
            audio_meta.duration_ms = duration_ms
            save_project(project)

    if not paths["state"].exists():
        init_audio_state(project.project_id, audio_id, stripe_sec=project.stripe_sec)
    audio_state = load_audio_state(project.project_id, audio_id)
    return audio_meta, audio_state
