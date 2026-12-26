"""Legacy duplicate helpers. Creation now requires an approved review task."""

from dataclasses import dataclass
from typing import Iterable, List, Set, Tuple


@dataclass
class AddCardsResult:
    added: int = 0
    skipped_duplicates: int = 0


DuplicateKey = Tuple[str, str]


def add_cards_to_deck(cards: List, deck_name: str) -> AddCardsResult:
    raise RuntimeError("此写入入口已停用，请使用 AnkiForge 审核窗口。")


def split_new_and_duplicate_cards(
    cards: Iterable,
    existing_keys: Iterable[DuplicateKey],
) -> Tuple[List, int]:
    """Return approved, non-duplicate cards plus a skipped duplicate count."""
    seen: Set[DuplicateKey] = {
        make_duplicate_key(front, source) for front, source in existing_keys
    }
    writable_cards = []
    skipped_duplicates = 0

    for card in cards:
        if not card.approved:
            continue

        front = _required_text(card.front, "Front")
        _required_text(card.back, "Back")
        key = make_duplicate_key(front, card.source)
        if key in seen:
            skipped_duplicates += 1
            continue

        seen.add(key)
        writable_cards.append(card)

    return writable_cards, skipped_duplicates


def make_duplicate_key(front, source) -> DuplicateKey:
    """Duplicate rule: same note type, same Front, same Source."""
    return (normalize_duplicate_text(front), normalize_duplicate_text(source))


def normalize_duplicate_text(value) -> str:
    """Normalize duplicate keys with strip + whitespace collapsing only."""
    return " ".join(str(value or "").split())


def format_tags_field(tags) -> str:
    return " ".join(normalize_tags(tags))


def normalize_tags(tags) -> List[str]:
    normalized = []
    seen = set()
    for tag in tags or []:
        text = _optional_text(tag)
        if not text or text in seen:
            continue
        seen.add(text)
        normalized.append(text)
    return normalized


def _required_text(value, field_name: str) -> str:
    text = _optional_text(value)
    if not text:
        raise ValueError(f"已勾选卡片缺少 {field_name}，请先补全后再写入。")
    return text


def _optional_text(value) -> str:
    return str(value or "").strip()
