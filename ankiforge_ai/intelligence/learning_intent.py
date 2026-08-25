"""Safe, immutable learning intent passed between generation boundaries."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Mapping


class LearningGoal(str, Enum):
    CORE_UNDERSTANDING = "core_understanding"
    SYSTEMATIC_LEARNING = "systematic_learning"
    EXAM_REVIEW = "exam_review"
    DEEP_UNDERSTANDING = "deep_understanding"


class ContentDepth(str, Enum):
    CORE = "core"
    STANDARD = "standard"
    DETAILED = "detailed"


class KnowledgePointPriority(str, Enum):
    ESSENTIAL = "essential"
    IMPORTANT = "important"
    OPTIONAL = "optional"


class CoverageStatus(str, Enum):
    PLANNED = "planned"
    GENERATED = "generated"
    COVERED = "covered"
    PARTIALLY_COVERED = "partially_covered"
    MISSING = "missing"
    DISCARDED = "discarded"
    BLOCKED = "blocked"


@dataclass(frozen=True, repr=False)
class CardCountPreference:
    preferred_min: int = 4
    preferred_max: int = 8
    hard_max: int = 8

    def __post_init__(self) -> None:
        _validate_count_range(self.preferred_min, self.preferred_max, self.hard_max)

    def __repr__(self) -> str:
        return (
            "CardCountPreference("
            f"preferred_min={self.preferred_min}, "
            f"preferred_max={self.preferred_max}, hard_max={self.hard_max})"
        )

    def to_safe_dict(self) -> dict[str, int]:
        return {
            "preferred_min": self.preferred_min,
            "preferred_max": self.preferred_max,
            "hard_max": self.hard_max,
        }


@dataclass(frozen=True, repr=False)
class LearningIntent:
    goal: LearningGoal = LearningGoal.CORE_UNDERSTANDING
    depth: ContentDepth = ContentDepth.STANDARD
    card_count: CardCountPreference = field(default_factory=CardCountPreference)

    def __post_init__(self) -> None:
        object.__setattr__(self, "goal", _normalize_enum(self.goal, LearningGoal, "goal"))
        object.__setattr__(self, "depth", _normalize_enum(self.depth, ContentDepth, "depth"))
        if not isinstance(self.card_count, CardCountPreference):
            raise TypeError("card_count must be a CardCountPreference")

    def __repr__(self) -> str:
        return (
            "LearningIntent("
            f"goal={self.goal.value!r}, depth={self.depth.value!r}, "
            f"card_count={self.card_count!r})"
        )

    def to_safe_dict(self) -> dict[str, object]:
        return {
            "goal": self.goal.value,
            "depth": self.depth.value,
            "card_count": self.card_count.to_safe_dict(),
        }


@dataclass(frozen=True, repr=False)
class LearningIntentRecommendation:
    intent: LearningIntent
    reason_code: str
    confidence: str

    def __post_init__(self) -> None:
        if not isinstance(self.intent, LearningIntent):
            raise TypeError("intent must be a LearningIntent")
        if not isinstance(self.reason_code, str) or self.reason_code not in _REASON_CODES:
            raise ValueError("reason_code must be a safe bounded learning-intent code")
        if self.confidence not in {"low", "medium", "high"}:
            raise ValueError("confidence must be low, medium, or high")

    def __repr__(self) -> str:
        return (
            "LearningIntentRecommendation("
            f"intent={self.intent!r}, reason_code={self.reason_code!r}, "
            f"confidence={self.confidence!r})"
        )

    def to_safe_dict(self) -> dict[str, object]:
        return {
            "intent": self.intent.to_safe_dict(),
            "reason_code": self.reason_code,
            "confidence": self.confidence,
        }


_REASON_CODES = frozenset(
    {
        "goal.core_understanding",
        "goal.systematic_learning",
        "goal.exam_review",
        "goal.deep_understanding",
    }
)


def learning_intent_from_settings(settings: object) -> LearningIntent:
    """Read only the normalized, safe intent fields from a settings-like object."""

    if settings is None:
        raise TypeError("settings must provide normalized learning-intent fields")
    try:
        goal = getattr(settings, "learning_goal")
        depth = getattr(settings, "content_depth")
        card_count = CardCountPreference(
            getattr(settings, "preferred_card_min"),
            getattr(settings, "preferred_card_max"),
            getattr(settings, "card_hard_max"),
        )
    except AttributeError as exc:
        raise TypeError("settings must provide normalized learning-intent fields") from exc
    return LearningIntent(goal=goal, depth=depth, card_count=card_count)


def _normalize_enum(value: object, enum_type: type[Enum], name: str) -> Enum:
    try:
        return enum_type(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a supported {enum_type.__name__}") from exc


def _validate_count_range(preferred_min: int, preferred_max: int, hard_max: int) -> None:
    values = (preferred_min, preferred_max, hard_max)
    if any(isinstance(value, bool) or not isinstance(value, int) for value in values):
        raise ValueError("card count bounds must be integers")
    if not 0 < preferred_min <= preferred_max <= hard_max <= 30:
        raise ValueError("card count bounds must satisfy 0 < min <= max <= hard_max <= 30")
