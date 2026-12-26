"""Build a draft from current edits and exact excerpts, without collection writes."""

import re
from dataclasses import dataclass
from typing import Optional

from ..agent.workbench import evidence_quotes
from ..document import SourceLocation
from ..document.source_spans import _locator_from_location
from .beginner_ai_card_drafts import MISSING_QUOTE
from .beginner_flow_models import BeginnerReviewDecision
from .read_only_anki_targets import BeginnerAnkiDeckOption
from .source_location_presenter import present_source_location


def local_decks(collection):
    """Mirror the review service's normal-deck restriction and current default."""
    decks = collection.decks
    choices = tuple(
        BeginnerAnkiDeckOption(id=entry.id, name=entry.name)
        for entry in decks.all_names_and_ids()
        if not decks.get(entry.id)["dyn"]
    )
    return choices, decks.current()["id"]


@dataclass(frozen=True)
class _Block:
    start: int
    end: int
    document_id: Optional[str]
    block_id: Optional[str]
    label: str
    location: Optional[SourceLocation]

    def match_priority(self, card):
        span = card.source_span
        same_doc = span is not None and span.document_id == self.document_id
        return (
            same_doc,
            same_doc and span.block_id is not None and span.block_id == self.block_id,
            same_doc and self.location is not None
            and _locator_from_location(self.location) == (span.locator_kind, span.locator_value),
            card.source_location is not None and card.source_location == self.location,
            span is not None and span.source_label == self.label,
        )


def local_source(text, documents):
    """Keep a map back to actual imported blocks, including unpreviewed tails."""
    if not documents:
        return text.replace("\r\n", "\n"), []
    pieces, positions = [], []
    pos = 0
    for doc in documents:
        for section in doc.sections:
            for block in section.blocks:
                content = block.text.replace("\r\n", "\n")
                pieces.append(content)
                positions.append(_Block(
                    pos, pos + len(content), getattr(doc, "document_id", None),
                    getattr(block, "block_id", None), doc.source_label, block.location,
                ))
                pos += len(content) + 1
    return "\n".join(pieces), positions


def _locate(card, source, quote, positions, language):
    """Rank only exact occurrences. Stale metadata cannot supply a page by itself."""
    first = source.index(quote)
    multiple = source.find(quote, first + 1) >= 0
    offset, best, match = first, None, None
    for block in positions:
        if block.end <= first:
            continue
        if not multiple and block.start > first:
            break
        found = source.find(quote, block.start, block.end)
        if found < 0:
            continue
        priority = block.match_priority(card)
        if best is None or priority > best:
            offset, best, match = found, priority, block

    zh = language == "zh"
    if match is not None:
        name = re.split(r"[\\/]", match.label or "")[-1][:48]
        chip = present_source_location(match.location, "", language=language).chip
        label = f"{name} · {chip}" if name and not chip.startswith(name) else chip
        label = re.sub(r"[\\/:\r\n]", " ", label)
    elif positions:
        label = "导入材料" if zh else "Imported material"
    else:
        label = "输入材料" if zh else "Input text"
    suffix = ""
    if multiple:
        suffix = " · 多处匹配，展示一处" if zh else " · multiple matches, one shown"
    if len(source) > 100000:
        suffix += f" · 原文 #{offset + 1} · 摘录" if zh else f" · original #{offset + 1} · excerpts"
    return offset, label[:100 - len(suffix)] + suffix


def local_references(card, source, positions, language):
    excerpt = card.source_excerpt if card.source_excerpt != MISSING_QUOTE else ""
    refs = []
    for quote, kind in evidence_quotes(source, excerpt, card.back_preview):
        index, locator = _locate(card, source, quote, positions, language)
        if kind == "uncertain":
            prefix = "待核实上下文 · " if language == "zh" else "Context only · "
            locator = prefix + locator[-(100 - len(prefix)):]
        refs.append(dict(quote=quote, kind=kind, locator=locator, offset=index))
    return refs


def compact_source(source, items):
    if len(source) <= 100000:
        return source
    excerpts = []
    offset = 0
    for item in items:
        for ref in item.get("evidence", [item]):
            ref["offset"] = offset
            offset += len(ref["quote"]) + 1
            excerpts.append(ref["quote"])
    return "\n".join(excerpts)


def local_batch(session, cards, source, positions, language, choose_quote=None, *, images=None):
    """Auto-locate by default. A custom selector can cancel or skip a card."""
    source = source.replace("\r\n", "\n")
    items = []
    for card in cards:
        decision = session.candidate_review_decisions.get(card.id)
        if decision is BeginnerReviewDecision.SKIP_FOR_NOW:
            continue
        quote = card.source_excerpt.replace("\r\n", "\n").strip()
        if choose_quote and (not quote or quote == MISSING_QUOTE or len(quote) > 360 or quote not in source):
            quote = choose_quote(card, source)
            if quote is None:
                return None
            if not quote:
                continue
            quote = quote.replace("\r\n", "\n").strip()
            if not quote.strip() or len(quote) > 360 or quote not in source:
                raise ValueError("invalid quote selection")
        if choose_quote:
            index, locator = _locate(card, source, quote, positions, language)
            refs = [dict(quote=quote, locator=locator, offset=index, kind="quote")]
        else:
            refs = local_references(card, source, positions, language)
        selected = (
            decision is not BeginnerReviewDecision.NEEDS_CHANGES
            and not session.quality_for_candidate(card.id).is_blocking
            and not any(ref["kind"] == "uncertain" for ref in refs)
        )
        item = dict(id=f"c{len(items) + 1}", front=card.front_preview,
                    back=card.back_preview, selected=selected)
        item.update((images or {}).get(card.id, {}))
        if len(refs) == 1 and refs[0]["kind"] == "quote":
            item.update({k: refs[0][k] for k in ("quote", "locator", "offset")})
        else:
            item["evidence"] = refs
        items.append(item)
    return compact_source(source, items), items
