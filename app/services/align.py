from __future__ import annotations

from typing import Dict, List

from app.models.schemas import BackendTranscript, SelectedText, Span, SpanType, Variant
from app.services.storage import new_id


def build_spans(transcripts: List[BackendTranscript]) -> List[Span]:
    """
    MVP alignment: assume all transcripts share the same time windows (as our mock backends do).

    If segment windows diverge, we fall back to a boundary-union approach per index.
    """
    if not transcripts:
        return []

    # Build per-backend segments by index.
    by_backend = {t.backend_id: t.segments for t in transcripts}
    max_len = max(len(s) for s in by_backend.values())

    spans: List[Span] = []
    for i in range(max_len):
        segs = []
        for backend_id, segments in by_backend.items():
            if i < len(segments):
                seg = segments[i]
                segs.append((backend_id, seg.start_ms, seg.end_ms, seg.text))
        if not segs:
            continue

        start_ms = min(s[1] for s in segs)
        end_ms = max(s[2] for s in segs)
        texts_by_backend: Dict[str, str] = {b: txt for (b, _, _, txt) in segs}
        uniq = list(dict.fromkeys(texts_by_backend.values()))

        if len(uniq) == 1:
            text = uniq[0]
            src = [b for b, t in texts_by_backend.items() if t == text]
            spans.append(
                Span(
                    span_id=new_id("s"),
                    start_ms=start_ms,
                    end_ms=end_ms,
                    type=SpanType.common,
                    selected=SelectedText(text=text, source_backends=src),
                )
            )
            continue

        variants: List[Variant] = []
        for vi, text in enumerate(uniq):
            backends = [b for b, t in texts_by_backend.items() if t == text]
            variants.append(Variant(variant_id=f"v{vi+1}", text=text, backends=backends))

        spans.append(
            Span(
                span_id=new_id("s"),
                start_ms=start_ms,
                end_ms=end_ms,
                type=SpanType.conflict,
                variants=variants,
                selected_variant_id=variants[0].variant_id,
            )
        )

    # Ensure spans are time-sorted
    spans.sort(key=lambda s: (s.start_ms, s.end_ms))
    return spans

