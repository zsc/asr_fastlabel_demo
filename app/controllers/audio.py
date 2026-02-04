from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Dict, List, Optional

from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import JSONResponse, Response, StreamingResponse

from app.models.schemas import (
    ApplyRulesPreview,
    AudioMeta,
    BackendTranscript,
    ExportFormat,
    Project,
    Rule,
    RuleType,
    Span,
    SpanState,
    SpanType,
    Variant,
)
from app.services import audio as audio_svc, rules as rules_svc, storage
from app.services.asr_pipeline import run_mock_asr
from app.services.asr_backends.mock_funasr import MockFunASRBackend
from app.services.asr_backends.mock_whisper import MockWhisperBackend
from app.utils.pydantic_compat import model_dump


router = APIRouter(prefix="/api/audio", tags=["audio"])


def _now_ts() -> int:
    return int(time.time())


def _resolve(project_id: Optional[str], audio_id: str) -> str:
    if project_id:
        return project_id
    pid = storage.resolve_project_id_for_audio(audio_id)
    if not pid:
        raise HTTPException(status_code=404, detail="unknown audio_id")
    return pid


def _get_project_or_404(project_id: str) -> Project:
    try:
        return storage.load_project(project_id)
    except Exception as e:
        raise HTTPException(status_code=404, detail="unknown project_id")


def _get_audio_meta_or_404(project: Project, audio_id: str) -> AudioMeta:
    for a in project.audios:
        if a.audio_id == audio_id:
            return a
    raise HTTPException(status_code=404, detail="unknown audio_id")


@router.post("/upload")
async def upload_audio(project_id: Optional[str] = Query(default=None), file: UploadFile = File(...)) -> Dict:
    storage.ensure_projects_layout()
    if project_id is None:
        project = storage.create_project()
    else:
        project = _get_project_or_404(project_id)

    audio_id = storage.new_id("a")
    paths = storage.audio_paths(project.project_id, audio_id)
    base_dir = paths["base"]
    base_dir.mkdir(parents=True, exist_ok=True)

    ext = audio_svc.infer_extension(file.filename or "")
    original_path = paths["original"].with_suffix(ext or ".bin")
    upload_bytes = await file.read()
    audio_svc.safe_write_upload(upload_bytes, original_path)

    processed_wav = audio_svc.ensure_processed_wav(original_path, paths["wav"])
    browser_path = audio_svc.ensure_browser_audio(original_path, paths["browser"])

    duration_ms = None
    if processed_wav:
        duration_ms = audio_svc.wav_duration_ms(processed_wav)

    audio_meta = AudioMeta(
        audio_id=audio_id,
        filename=file.filename or original_path.name,
        created_at=_now_ts(),
        duration_ms=duration_ms,
        stripe_sec=project.stripe_sec,
    )
    storage.register_audio_in_project(project, audio_meta)
    storage.init_audio_state(project.project_id, audio_id, stripe_sec=project.stripe_sec)

    return {
        "project_id": project.project_id,
        "audio_id": audio_id,
        "duration_ms": duration_ms,
        "stream_url": f"/api/audio/{audio_id}/stream",
    }


def _iter_file_range(path: Path, start: int, end: int, chunk_size: int = 1024 * 1024):
    with path.open("rb") as f:
        f.seek(start)
        remaining = end - start + 1
        while remaining > 0:
            chunk = f.read(min(chunk_size, remaining))
            if not chunk:
                break
            yield chunk
            remaining -= len(chunk)


@router.get("/{audio_id}/stream")
def stream_audio(request: Request, audio_id: str, project_id: Optional[str] = Query(default=None)):
    pid = _resolve(project_id, audio_id)
    project = _get_project_or_404(pid)
    _get_audio_meta_or_404(project, audio_id)
    paths = storage.audio_paths(pid, audio_id)

    # Prefer browser mp3 if it exists, else fall back to original.
    audio_path = paths["browser"] if paths["browser"].exists() else None
    if audio_path is None:
        originals = list(paths["base"].glob("original.*"))
        if not originals:
            raise HTTPException(status_code=404, detail="audio file missing")
        audio_path = originals[0]

    file_size = audio_path.stat().st_size
    range_header = request.headers.get("range")
    content_type = "audio/mpeg" if audio_path.suffix.lower() == ".mp3" else "audio/wav"

    if not range_header:
        return StreamingResponse(audio_path.open("rb"), media_type=content_type)

    # Parse Range: bytes=start-end
    try:
        units, rng = range_header.strip().split("=")
        if units != "bytes":
            raise ValueError("unsupported range units")
        start_s, end_s = rng.split("-", 1)
        start = int(start_s) if start_s else 0
        end = int(end_s) if end_s else file_size - 1
        start = max(0, start)
        end = min(file_size - 1, end)
        if start > end:
            raise ValueError("invalid range")
    except Exception:
        raise HTTPException(status_code=416, detail="invalid Range header")

    headers = {
        "Content-Range": f"bytes {start}-{end}/{file_size}",
        "Accept-Ranges": "bytes",
        "Content-Length": str(end - start + 1),
    }
    return StreamingResponse(_iter_file_range(audio_path, start, end), status_code=206, media_type=content_type, headers=headers)


@router.post("/{audio_id}/run_asr")
def run_asr(audio_id: str, project_id: Optional[str] = Query(default=None)) -> Dict:
    pid = _resolve(project_id, audio_id)
    project = _get_project_or_404(pid)
    audio_meta = _get_audio_meta_or_404(project, audio_id)
    paths = storage.audio_paths(pid, audio_id)

    duration_ms = audio_meta.duration_ms or 60_000
    wav_path = paths["wav"] if paths["wav"].exists() else None

    spans = run_mock_asr(pid, audio_id, duration_ms=duration_ms, wav_path=wav_path)
    state = storage.load_audio_state(pid, audio_id)
    return {"audio_id": audio_id, "stripe_sec": state.stripe_sec, "spans": [model_dump(s) for s in spans]}


@router.get("/{audio_id}/spans")
def get_spans(audio_id: str, project_id: Optional[str] = Query(default=None)) -> Dict:
    pid = _resolve(project_id, audio_id)
    project = _get_project_or_404(pid)
    _get_audio_meta_or_404(project, audio_id)
    state = storage.load_audio_state(pid, audio_id)
    return {
        "audio_id": audio_id,
        "project_id": pid,
        "stripe_sec": state.stripe_sec,
        "spans": [model_dump(s) for s in state.spans],
        "rules": [model_dump(r, by_alias=True) for r in project.rules],
        "hyperparameters": model_dump(project.hyperparameters),
    }


@router.post("/{audio_id}/edit_span")
async def edit_span(audio_id: str, request: Request, project_id: Optional[str] = Query(default=None)) -> Dict:
    pid = _resolve(project_id, audio_id)
    project = _get_project_or_404(pid)
    _get_audio_meta_or_404(project, audio_id)
    payload = await request.json()

    span_id = payload.get("span_id")
    selected_variant_id = payload.get("selected_variant_id")
    new_text = payload.get("new_text")
    confirm = bool(payload.get("confirm", True))
    force = bool(payload.get("force", False))

    state = storage.load_audio_state(pid, audio_id)
    span = next((s for s in state.spans if s.span_id == span_id), None)
    if span is None:
        raise HTTPException(status_code=404, detail="unknown span_id")

    if span.state in (SpanState.confirmed, SpanState.edited) and not force:
        raise HTTPException(status_code=409, detail="span is locked (hold Shift to override)")

    before_text = rules_svc.span_text(span)

    created_rule: Optional[Rule] = None
    if new_text is not None:
        # Edit text
        if span.type == SpanType.common and span.selected:
            span.selected.text = str(new_text)
        elif span.type == SpanType.conflict:
            # Create "edited" variant
            edited_id = "edited"
            found = None
            for v in span.variants:
                if v.variant_id == edited_id:
                    found = v
                    break
            if found is None:
                span.variants.append(Variant(variant_id=edited_id, text=str(new_text), backends=["user"], avg_conf=None))
            else:
                found.text = str(new_text)
            span.selected_variant_id = edited_id
        span.state = SpanState.edited if confirm else SpanState.unconfirmed
        after_text = rules_svc.span_text(span)
        if confirm and after_text != before_text:
            created_rule = rules_svc.create_rule(RuleType.edit, from_text=before_text, to_text=after_text)

    elif selected_variant_id is not None:
        # Choose a variant on conflict span
        if span.type != SpanType.conflict:
            raise HTTPException(status_code=400, detail="selected_variant_id only valid for conflict spans")
        if selected_variant_id not in [v.variant_id for v in span.variants]:
            raise HTTPException(status_code=400, detail="unknown variant_id for span")
        old = span.selected_variant_id
        span.selected_variant_id = selected_variant_id
        span.state = SpanState.confirmed if confirm else SpanState.unconfirmed
        after_text = rules_svc.span_text(span)
        if confirm and old and after_text != before_text:
            created_rule = rules_svc.create_rule(RuleType.swap, from_text=before_text, to_text=after_text)

    else:
        # Confirm common span
        span.state = SpanState.confirmed if confirm else SpanState.unconfirmed

    storage.commit_audio_state(state)
    storage.append_event(
        pid,
        audio_id,
        {"ts": _now_ts(), "type": "edit_span", "span_id": span_id, "before": before_text, "after": rules_svc.span_text(span)},
    )

    if created_rule is not None:
        project.rules.append(created_rule)
        storage.save_project(project)
        storage.append_event(pid, audio_id, {"ts": _now_ts(), "type": "create_rule", "rule": model_dump(created_rule, by_alias=True)})

    return {
        "audio_id": audio_id,
        "project_id": pid,
        "span": model_dump(span),
        "rules": [model_dump(r, by_alias=True) for r in project.rules],
    }


@router.post("/{audio_id}/apply_rules")
async def apply_rules(audio_id: str, request: Request, project_id: Optional[str] = Query(default=None)) -> Dict:
    pid = _resolve(project_id, audio_id)
    project = _get_project_or_404(pid)
    _get_audio_meta_or_404(project, audio_id)
    payload = await request.json()

    preview_only = bool(payload.get("preview_only", True))
    rule_ids = payload.get("rule_ids") or []
    apply_all_enabled = bool(payload.get("apply_all_enabled", False))

    hp = project.hyperparameters
    rules = project.rules
    if apply_all_enabled:
        selected_rules = rules_svc.applicable_rules(rules, hp)
    else:
        selected_rules = [r for r in rules if r.rule_id in set(rule_ids)]
        selected_rules = rules_svc.applicable_rules(selected_rules, hp)

    state = storage.load_audio_state(pid, audio_id)
    preview: ApplyRulesPreview = rules_svc.preview_apply_rules(state.spans, selected_rules, hp)
    if preview_only:
        return {"preview": model_dump(preview), "rules_used": [r.rule_id for r in selected_rules]}

    changed_count, changes = rules_svc.apply_rules_in_place(state.spans, selected_rules, hp)
    storage.commit_audio_state(state)
    storage.append_event(
        pid,
        audio_id,
        {"ts": _now_ts(), "type": "apply_rules", "rule_ids": [r.rule_id for r in selected_rules], "changed": changed_count, "changes": changes},
    )
    # bump rule stats
    touched = set()
    for r in selected_rules:
        touched.add(r.rule_id)
        r.hit_count += changed_count
        r.last_applied_at = _now_ts()
    if touched:
        storage.save_project(project)

    return {"changed_count": changed_count, "spans": [model_dump(s) for s in state.spans], "rules": [model_dump(r, by_alias=True) for r in project.rules]}


@router.post("/{audio_id}/undo")
def undo(audio_id: str, project_id: Optional[str] = Query(default=None)) -> Dict:
    pid = _resolve(project_id, audio_id)
    state, ok = storage.undo_audio_state(pid, audio_id)
    storage.append_event(pid, audio_id, {"ts": _now_ts(), "type": "undo", "ok": ok})
    return {"ok": ok, "spans": [model_dump(s) for s in state.spans], "history_index": state.history_index, "history_len": state.history_len}


@router.post("/{audio_id}/redo")
def redo(audio_id: str, project_id: Optional[str] = Query(default=None)) -> Dict:
    pid = _resolve(project_id, audio_id)
    state, ok = storage.redo_audio_state(pid, audio_id)
    storage.append_event(pid, audio_id, {"ts": _now_ts(), "type": "redo", "ok": ok})
    return {"ok": ok, "spans": [model_dump(s) for s in state.spans], "history_index": state.history_index, "history_len": state.history_len}


def _ms_to_timestamp(ms: int) -> str:
    # SRT timestamp: HH:MM:SS,mmm
    s, msec = divmod(max(0, ms), 1000)
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    return f"{h:02d}:{m:02d}:{s:02d},{msec:03d}"


def _ms_to_vtt(ms: int) -> str:
    # VTT timestamp: HH:MM:SS.mmm
    s, msec = divmod(max(0, ms), 1000)
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    return f"{h:02d}:{m:02d}:{s:02d}.{msec:03d}"


@router.post("/{audio_id}/export")
def export(audio_id: str, format: ExportFormat = Query(...), project_id: Optional[str] = Query(default=None)):
    pid = _resolve(project_id, audio_id)
    project = _get_project_or_404(pid)
    _get_audio_meta_or_404(project, audio_id)
    state = storage.load_audio_state(pid, audio_id)

    if format == ExportFormat.json:
        return {
            "project_id": pid,
            "audio_id": audio_id,
            "stripe_sec": state.stripe_sec,
            "spans": [model_dump(s) for s in state.spans],
            "rules": [model_dump(r, by_alias=True) for r in project.rules],
        }

    if format == ExportFormat.txt:
        text = " ".join([rules_svc.span_text(s) for s in state.spans]).strip()
        return Response(content=text, media_type="text/plain; charset=utf-8")

    if format == ExportFormat.vtt:
        lines = ["WEBVTT", ""]
        for i, s in enumerate(state.spans, start=1):
            lines.append(f"{_ms_to_vtt(s.start_ms)} --> {_ms_to_vtt(s.end_ms)}")
            lines.append(rules_svc.span_text(s))
            lines.append("")
        return Response(content="\n".join(lines), media_type="text/vtt; charset=utf-8")

    if format == ExportFormat.srt:
        lines = []
        for i, s in enumerate(state.spans, start=1):
            lines.append(str(i))
            lines.append(f"{_ms_to_timestamp(s.start_ms)} --> {_ms_to_timestamp(s.end_ms)}")
            lines.append(rules_svc.span_text(s))
            lines.append("")
        return Response(content="\n".join(lines), media_type="application/x-subrip; charset=utf-8")

    raise HTTPException(status_code=400, detail="unsupported export format")


@router.get("/{audio_id}/spectrogram_tile")
def spectrogram_tile(
    audio_id: str,
    stripe_index: int = Query(..., ge=0),
    project_id: Optional[str] = Query(default=None),
    width: int = Query(default=1200, ge=100, le=2000),
    height: int = Query(default=200, ge=60, le=600),
):
    from app.services.spectrogram import get_spectrogram_tile_bytes

    pid = _resolve(project_id, audio_id)
    project = _get_project_or_404(pid)
    _get_audio_meta_or_404(project, audio_id)
    paths = storage.audio_paths(pid, audio_id)
    cache_path = paths["spec_cache"] / f"{stripe_index:05d}_{width}x{height}.png"
    seed = (hash(audio_id) ^ (stripe_index * 1000003) ^ (width << 8) ^ height) & 0xFFFFFFFF
    png = get_spectrogram_tile_bytes(cache_path=cache_path, width=width, height=height, seed=seed)
    return Response(content=png, media_type="image/png")
