"""Bounded, immutable planned/generated/reviewed coverage accounting."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from itertools import islice
from typing import Mapping

from .learning_intent import CoverageStatus, KnowledgePointPriority

MAX_COVERAGE_POINTS = MAX_COVERAGE_CARDS = 96
MAX_COVERAGE_SECTIONS = 20_000
_SAFE_POINT_ID = re.compile(r"^point-[a-f0-9]{16}$")
_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_PRIORITIES = {"high": KnowledgePointPriority.ESSENTIAL, "medium": KnowledgePointPriority.IMPORTANT,
               "low": KnowledgePointPriority.OPTIONAL, "essential": KnowledgePointPriority.ESSENTIAL,
               "important": KnowledgePointPriority.IMPORTANT, "optional": KnowledgePointPriority.OPTIONAL}


@dataclass(frozen=True, repr=False)
class PointCoverageResult:
    knowledge_point_id: str
    priority: KnowledgePointPriority
    desired_card_count: int
    generated_count: int
    kept_count: int
    discarded_count: int
    status: CoverageStatus

    def __post_init__(self):
        if not isinstance(self.knowledge_point_id, str) or not _SAFE_POINT_ID.fullmatch(self.knowledge_point_id):
            raise ValueError("knowledge_point_id must be a safe stable identifier")
        try:
            priority, status = KnowledgePointPriority(self.priority), CoverageStatus(self.status)
        except (TypeError, ValueError):
            raise ValueError("point coverage priority or status is unsupported") from None
        counts = (self.desired_card_count, self.generated_count, self.kept_count, self.discarded_count)
        if any(isinstance(value, bool) or not isinstance(value, int) or value < 0 for value in counts):
            raise ValueError("point coverage counts must be non-negative integers")
        if self.kept_count + self.discarded_count > self.generated_count:
            raise ValueError("reviewed counts cannot exceed generated count")
        object.__setattr__(self, "priority", priority)
        object.__setattr__(self, "status", status)


@dataclass(frozen=True, repr=False)
class PriorityCoverageSummary:
    priority: KnowledgePointPriority
    planned: int
    generated: int
    reviewed_kept: int
    reviewed_discarded: int
    missing: int

    def __post_init__(self):
        try: priority = KnowledgePointPriority(self.priority)
        except (TypeError, ValueError): raise ValueError("priority is unsupported") from None
        values = (self.planned, self.generated, self.reviewed_kept, self.reviewed_discarded, self.missing)
        if any(isinstance(value, bool) or not isinstance(value, int) or value < 0 for value in values):
            raise ValueError("priority summary counts must be non-negative integers")
        object.__setattr__(self, "priority", priority)


@dataclass(frozen=True, repr=False)
class CoverageReport:
    missing_high_priority_point_ids: tuple[str, ...]
    uncovered_section_ids: tuple[str, ...]
    overcovered_section_ids: tuple[str, ...]
    duplicate_point_ids: tuple[str, ...]
    card_count: int
    max_cards: int
    overflow_count: int
    supplement_recommended: bool
    point_results: tuple[PointCoverageResult, ...] = ()
    priority_summaries: tuple[PriorityCoverageSummary, ...] = ()

    def __post_init__(self):
        for values, limit, name, pattern in ((self.missing_high_priority_point_ids, MAX_COVERAGE_POINTS, "missing_high_priority_point_ids", _SAFE_POINT_ID),
                                             (self.uncovered_section_ids, MAX_COVERAGE_SECTIONS, "uncovered_section_ids", _SAFE_ID),
                                             (self.overcovered_section_ids, MAX_COVERAGE_SECTIONS, "overcovered_section_ids", _SAFE_ID),
                                             (self.duplicate_point_ids, MAX_COVERAGE_POINTS, "duplicate_point_ids", _SAFE_POINT_ID)):
            bounded = _bounded_tuple(values, limit, name)
            if len(set(bounded)) != len(bounded) or not all(isinstance(item, str) and pattern.fullmatch(item) for item in bounded):
                raise ValueError(f"{name} must contain unique safe IDs")
            object.__setattr__(self, name, bounded)
        for value, name in ((self.card_count, "card_count"), (self.max_cards, "max_cards"), (self.overflow_count, "overflow_count")):
            if isinstance(value, bool) or not isinstance(value, int) or value < 0: raise ValueError(f"{name} must be a non-negative integer")
        if self.max_cards > MAX_COVERAGE_CARDS or self.card_count > MAX_COVERAGE_CARDS: raise ValueError("card counts exceed the approved limit")
        if self.overflow_count != max(0, self.card_count - self.max_cards): raise ValueError("overflow_count does not match card counts")
        if not isinstance(self.supplement_recommended, bool): raise TypeError("supplement_recommended must be a boolean")
        if self.supplement_recommended and (not self.missing_high_priority_point_ids or self.card_count >= self.max_cards):
            raise ValueError("supplement requires missing high-priority points and card capacity")
        results = _bounded_tuple(self.point_results, MAX_COVERAGE_POINTS, "point_results")
        if not all(isinstance(item, PointCoverageResult) for item in results) or len({item.knowledge_point_id for item in results}) != len(results):
            raise ValueError("point_results must contain unique PointCoverageResult instances")
        summaries = _bounded_tuple(self.priority_summaries, len(KnowledgePointPriority), "priority_summaries")
        if not all(isinstance(item, PriorityCoverageSummary) for item in summaries) or len({item.priority for item in summaries}) != len(summaries):
            raise ValueError("priority_summaries must contain unique priority summaries")
        object.__setattr__(self, "point_results", results)
        object.__setattr__(self, "priority_summaries", summaries)

    def point(self, knowledge_point_id: str) -> PointCoverageResult:
        for result in self.point_results:
            if result.knowledge_point_id == knowledge_point_id: return result
        raise KeyError(knowledge_point_id)

    @property
    def covered_point_ids(self) -> tuple[str, ...]:
        return tuple(item.knowledge_point_id for item in self.point_results if item.status is CoverageStatus.COVERED)

    def __repr__(self):
        return f"CoverageReport(missing_high_priority={len(self.missing_high_priority_point_ids)}, uncovered_sections={len(self.uncovered_section_ids)}, overcovered_sections={len(self.overcovered_section_ids)}, duplicate_points={len(self.duplicate_point_ids)}, cards={self.card_count}/{self.max_cards}, overflow={self.overflow_count})"


def assess_generation_coverage(points, cards, *, section_ids, max_cards: int = MAX_COVERAGE_CARDS,
                               review_decisions: Mapping[str, str | None] | None = None, blocked_candidate_ids=()) -> CoverageReport:
    if isinstance(max_cards, bool) or not isinstance(max_cards, int) or not 0 <= max_cards <= MAX_COVERAGE_CARDS: raise ValueError("max_cards must be a bounded non-negative integer")
    point_items, card_items = _bounded_tuple(points, MAX_COVERAGE_POINTS, "points"), _bounded_tuple(cards, MAX_COVERAGE_CARDS, "cards")
    sections = _validated_ids(section_ids, MAX_COVERAGE_SECTIONS, _SAFE_ID, "section_ids")
    records, point_ids = [], set()
    for point in point_items:
        point_id, raw_priority, section_id = (_required_value(point, name) for name in ("point_id", "priority", "section_id"))
        if not isinstance(point_id, str) or not _SAFE_POINT_ID.fullmatch(point_id) or point_id in point_ids: raise ValueError("points require unique safe point IDs")
        try: priority = _PRIORITIES[raw_priority]
        except (KeyError, TypeError): raise ValueError("point priority is unsupported") from None
        if section_id not in sections: raise ValueError("point references an unknown section")
        desired = _optional_value(point, "desired_card_count", 1)
        if isinstance(desired, bool) or not isinstance(desired, int) or not 0 <= desired <= 2: raise ValueError("desired_card_count must be within 0-2")
        records.append((point_id, priority, section_id, desired)); point_ids.add(point_id)
    decisions = _normalize_decisions(review_decisions)
    blocked = _validated_ids(blocked_candidate_ids, MAX_COVERAGE_CARDS, _SAFE_ID, "blocked_candidate_ids")
    cards_by_point, sections_by_point, candidate_ids = {}, Counter(), set()
    for card in card_items:
        point_id, section_id, candidate_id = (_required_value(card, name) for name in ("point_id", "section_id", "candidate_id"))
        if point_id not in point_ids: raise ValueError("card references an unknown point")
        expected_section = next(item[2] for item in records if item[0] == point_id)
        if section_id != expected_section: raise ValueError("card section does not match its point")
        if not isinstance(candidate_id, str) or not _SAFE_ID.fullmatch(candidate_id) or candidate_id in candidate_ids: raise ValueError("cards require unique safe candidate IDs")
        candidate_ids.add(candidate_id); cards_by_point.setdefault(point_id, []).append(candidate_id); sections_by_point[section_id] += 1
    if not set(decisions).issubset(candidate_ids) or not set(blocked).issubset(candidate_ids): raise ValueError("review or blocked candidate is unknown")
    results = tuple(_result_for(record, cards_by_point.get(record[0], ()), decisions, set(blocked), review_decisions is not None) for record in records)
    missing_high = tuple(item.knowledge_point_id for item in results if item.priority is KnowledgePointPriority.ESSENTIAL and item.status in {CoverageStatus.MISSING, CoverageStatus.BLOCKED})
    uncovered = tuple(section for section in sections if not sections_by_point[section])
    average = len(card_items) / max(1, len(sections))
    overcovered = tuple(section for section in sections if sections_by_point[section] > max(2, 2 * average))
    duplicates = tuple(point_id for point_id, _priority, _section, _desired in records if len(cards_by_point.get(point_id, ())) > 1)
    summaries = tuple(_priority_summary(priority, results) for priority in KnowledgePointPriority)
    return CoverageReport(missing_high, uncovered, overcovered, duplicates, len(card_items), max_cards, max(0, len(card_items) - max_cards), bool(missing_high) and len(card_items) < max_cards, results, summaries)


def _result_for(record, candidates, decisions, blocked, reviewed):
    point_id, priority, _section, desired = record
    generated, blocked_count = len(candidates), sum(item in blocked for item in candidates)
    kept = sum(decisions.get(item) == "keep" for item in candidates)
    discarded = sum(decisions.get(item) == "discard" for item in candidates)
    undecided = any(item not in blocked and decisions.get(item) is None for item in candidates)
    if not generated and desired == 0: status = CoverageStatus.PLANNED
    elif not generated: status = CoverageStatus.MISSING
    elif not reviewed: status = CoverageStatus.BLOCKED if blocked_count == generated else CoverageStatus.GENERATED
    elif kept >= desired and desired > 0: status = CoverageStatus.COVERED
    elif kept > 0: status = CoverageStatus.PARTIALLY_COVERED
    elif undecided: status = CoverageStatus.GENERATED
    elif discarded: status = CoverageStatus.DISCARDED
    elif blocked_count == generated: status = CoverageStatus.BLOCKED
    else: status = CoverageStatus.GENERATED
    return PointCoverageResult(point_id, priority, desired, generated, kept, discarded, status)


def _priority_summary(priority, results):
    relevant = tuple(item for item in results if item.priority is priority)
    return PriorityCoverageSummary(priority, len(relevant), sum(item.generated_count > 0 for item in relevant), sum(item.kept_count for item in relevant), sum(item.discarded_count for item in relevant), sum(item.status is CoverageStatus.MISSING for item in relevant))


def _normalize_decisions(value):
    if value is None: return {}
    if not isinstance(value, Mapping): raise TypeError("review_decisions must be a mapping")
    result = {}
    for candidate_id, decision in value.items():
        if not isinstance(candidate_id, str) or not _SAFE_ID.fullmatch(candidate_id) or decision not in {"keep", "discard", None}: raise ValueError("review decisions must be safe keep, discard, or None values")
        result[candidate_id] = decision
    return result


def _required_value(item, name):
    if isinstance(item, Mapping):
        if name not in item: raise ValueError(f"coverage item requires {name}")
        return item[name]
    if not hasattr(item, name): raise ValueError(f"coverage item requires {name}")
    return getattr(item, name)
def _optional_value(item, name, default):
    return item.get(name, default) if isinstance(item, Mapping) else getattr(item, name, default)
def _validated_ids(value, limit, pattern, name):
    result = _bounded_tuple(value, limit, name)
    if len(set(result)) != len(result) or not all(isinstance(item, str) and pattern.fullmatch(item) for item in result): raise ValueError(f"{name} must contain unique safe IDs")
    return result
def _bounded_tuple(value, limit, name):
    if isinstance(value, (str, bytes)): raise TypeError(f"{name} must be a sequence")
    try: result = tuple(islice(iter(value), limit + 1))
    except TypeError: raise TypeError(f"{name} must be iterable") from None
    if len(result) > limit: raise ValueError(f"{name} exceeds its approved limit")
    return result
