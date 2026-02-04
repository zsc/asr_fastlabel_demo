from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

try:
    # Pydantic v2
    from pydantic import ConfigDict  # type: ignore
except Exception:  # pragma: no cover
    ConfigDict = None  # type: ignore


class SpanType(str, Enum):
    common = "common"
    conflict = "conflict"


class SpanState(str, Enum):
    unconfirmed = "unconfirmed"
    confirmed = "confirmed"
    edited = "edited"
    auto_applied = "auto_applied"


class RuleType(str, Enum):
    edit = "edit"
    swap = "swap"


class RuleApplyScope(str, Enum):
    file = "file"
    project = "project"


class MatchMode(str, Enum):
    exact = "exact"
    whole_word = "whole_word"
    substring = "substring"


class Word(BaseModel):
    w: str
    start_ms: int
    end_ms: int
    conf: Optional[float] = None


class Segment(BaseModel):
    start_ms: int
    end_ms: int
    text: str
    words: List[Word] = Field(default_factory=list)


class BackendTranscript(BaseModel):
    backend_id: str
    segments: List[Segment]


class Variant(BaseModel):
    variant_id: str
    text: str
    backends: List[str] = Field(default_factory=list)
    avg_conf: Optional[float] = None


class SelectedText(BaseModel):
    text: str
    source_backends: List[str] = Field(default_factory=list)


class Span(BaseModel):
    span_id: str
    start_ms: int
    end_ms: int
    type: SpanType
    state: SpanState = SpanState.unconfirmed

    # common
    selected: Optional[SelectedText] = None

    # conflict
    variants: List[Variant] = Field(default_factory=list)
    selected_variant_id: Optional[str] = None


class Rule(BaseModel):
    rule_id: str
    type: RuleType
    from_text: str = Field(alias="from")
    to_text: str = Field(alias="to")
    min_len: int = 1
    apply_scope: RuleApplyScope = RuleApplyScope.project
    enabled: bool = True
    created_at: int
    hit_count: int = 0
    last_applied_at: Optional[int] = None

    if ConfigDict is not None:
        model_config = ConfigDict(populate_by_name=True)
    else:
        class Config:  # Pydantic v1 fallback
            allow_population_by_field_name = True


class Hyperparameters(BaseModel):
    min_len_for_edit_rules: int = 2
    min_len_for_swap_rules: int = 1
    match_mode: MatchMode = MatchMode.whole_word
    allow_substring_fallback: bool = False


class AudioMeta(BaseModel):
    audio_id: str
    filename: str
    created_at: int
    duration_ms: Optional[int] = None
    stripe_sec: int = 10


class Project(BaseModel):
    project_id: str
    created_at: int
    stripe_sec: int = 10
    hyperparameters: Hyperparameters = Field(default_factory=Hyperparameters)
    rules: List[Rule] = Field(default_factory=list)
    audios: List[AudioMeta] = Field(default_factory=list)


class AudioState(BaseModel):
    audio_id: str
    project_id: str
    stripe_sec: int
    spans: List[Span] = Field(default_factory=list)
    history_index: int = 0
    history_len: int = 1


class RulePreviewItem(BaseModel):
    span_id: str
    before: str
    after: str


class ApplyRulesPreview(BaseModel):
    affected_count: int
    samples: List[RulePreviewItem] = Field(default_factory=list)


class ExportFormat(str, Enum):
    json = "json"
    srt = "srt"
    vtt = "vtt"
    txt = "txt"


class ApiError(BaseModel):
    error: str
    detail: Optional[Dict[str, Any]] = None
