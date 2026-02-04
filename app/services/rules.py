from __future__ import annotations

import re
import time
from typing import Dict, List, Optional, Tuple

from app.models.schemas import (
    ApplyRulesPreview,
    Hyperparameters,
    MatchMode,
    Rule,
    RulePreviewItem,
    RuleType,
    Span,
    SpanState,
    SpanType,
    Variant,
)
from app.services.storage import new_id


def create_rule(rule_type: RuleType, from_text: str, to_text: str) -> Rule:
    return Rule(
        rule_id=new_id("r"),
        type=rule_type,
        **{"from": from_text, "to": to_text},
        min_len=max(1, len(from_text)),
        created_at=int(time.time()),
        hit_count=0,
        last_applied_at=None,
        enabled=True,
    )


def _replace(text: str, from_text: str, to_text: str, match_mode: MatchMode, allow_substring_fallback: bool) -> Tuple[str, bool]:
    if from_text == "":
        return text, False

    if match_mode == MatchMode.exact:
        if text == from_text:
            return to_text, True
        return text, False

    if match_mode == MatchMode.substring:
        if from_text in text:
            return text.replace(from_text, to_text), True
        return text, False

    # whole_word
    # For non-word-ish patterns, whole-word is meaningless; optionally fallback to substring.
    if re.search(r"\\w", from_text) is None:
        if allow_substring_fallback and from_text in text:
            return text.replace(from_text, to_text), True
        return text, False

    pattern = r"(?<!\\w)" + re.escape(from_text) + r"(?!\\w)"
    new_text, n = re.subn(pattern, to_text, text)
    if n > 0:
        return new_text, True
    if allow_substring_fallback and from_text in text:
        return text.replace(from_text, to_text), True
    return text, False


def applicable_rules(rules: List[Rule], hp: Hyperparameters) -> List[Rule]:
    out = []
    for r in rules:
        if not r.enabled:
            continue
        if r.type == RuleType.edit and len(r.from_text) < hp.min_len_for_edit_rules:
            continue
        if r.type == RuleType.swap and len(r.from_text) < hp.min_len_for_swap_rules:
            continue
        out.append(r)
    return out


def preview_apply_rules(spans: List[Span], rules: List[Rule], hp: Hyperparameters, sample_limit: int = 10) -> ApplyRulesPreview:
    affected_count = 0
    samples = []
    for s in spans:
        if s.state in (SpanState.confirmed, SpanState.edited):
            continue
        before = span_text(s)
        after = before
        changed = False
        for r in rules:
            after, did = _replace(after, r.from_text, r.to_text, hp.match_mode, hp.allow_substring_fallback)
            changed = changed or did
        if changed and after != before:
            affected_count += 1
            if len(samples) < sample_limit:
                samples.append(RulePreviewItem(span_id=s.span_id, before=before, after=after))
    return ApplyRulesPreview(affected_count=affected_count, samples=samples)


def apply_rules_in_place(spans: List[Span], rules: List[Rule], hp: Hyperparameters) -> Tuple[int, List[Dict]]:
    changed_count = 0
    changes: List[Dict] = []
    for s in spans:
        if s.state in (SpanState.confirmed, SpanState.edited):
            continue
        before = span_text(s)
        after = before
        changed = False
        for r in rules:
            after, did = _replace(after, r.from_text, r.to_text, hp.match_mode, hp.allow_substring_fallback)
            changed = changed or did
        if not changed or after == before:
            continue

        _set_span_text(s, after, source_backend="auto_rule")
        s.state = SpanState.auto_applied
        changed_count += 1
        changes.append({"span_id": s.span_id, "before": before, "after": after})
    return changed_count, changes


def span_text(span: Span) -> str:
    if span.type == SpanType.common:
        return span.selected.text if span.selected else ""
    # conflict
    if not span.variants or not span.selected_variant_id:
        return ""
    for v in span.variants:
        if v.variant_id == span.selected_variant_id:
            return v.text
    return span.variants[0].text


def _set_span_text(span: Span, new_text: str, source_backend: str) -> None:
    if span.type == SpanType.common:
        if span.selected is None:
            return
        span.selected.text = new_text
        return

    # conflict: create/choose a synthetic variant so we don't mutate original backend variants.
    auto_id = "auto"
    existing: Optional[Variant] = None
    for v in span.variants:
        if v.variant_id == auto_id:
            existing = v
            break
    if existing is None:
        existing = Variant(variant_id=auto_id, text=new_text, backends=[source_backend], avg_conf=None)
        span.variants.append(existing)
    else:
        existing.text = new_text
        if source_backend not in existing.backends:
            existing.backends.append(source_backend)
    span.selected_variant_id = auto_id
