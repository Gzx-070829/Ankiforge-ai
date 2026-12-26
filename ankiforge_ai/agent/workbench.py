"""Local workbench decisions. No Anki, Qt, credentials, or persistent state."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field, replace

from .quality import guidance


def local_task_id(request: dict) -> str:
    """Identical retry, including across restarts, opens the original draft."""
    data = json.dumps(request, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "local_" + hashlib.sha256(data.encode()).hexdigest()[:48]


def one_card(*, source: str, front: str, back: str, deck: int, model: int, lang: str) -> dict:
    """Prepare one local draft. An uncertain excerpt requires manual selection."""
    front, back = front.strip(), back.strip()
    if not (1 <= len(front) <= 500 and 1 <= len(back) <= 1500):
        raise ValueError("front/back")
    material = source.replace("\r\n", "\n").strip()
    authored = not material
    text = material or back
    locator = (("本人撰写" if lang == "zh" else "Self-written") if authored else
               ("输入材料" if lang == "zh" else "Input text"))
    pieces = ([(text[:360], "quote")] if authored else
              evidence_quotes(text, text if len(text) <= 360 else "", back))
    refs = [dict(kind=kind, quote=quote, offset=text.index(quote), locator=locator)
            for quote, kind in pieces]
    item = dict(id="c1", front=front, back=back, evidence=refs,
                selected=all(r["kind"] != "uncertain" for r in refs))
    if len(text) > 100000:
        text = "\n".join(r["quote"] for r in refs)
        for ref in refs:
            ref["offset"] = text.index(ref["quote"])
    return dict(source=text, goal=" ".join(front.split())[:100], method="concept",
                deck_id=deck, model_id=model, items=[item])


def method_for(mode: str, goal: str) -> str:
    if re.search(r"看图|读图|图上|图中|辨图|识图|图形|图像", goal):
        return "visual"
    if re.search(r"翻译|表达|口语|外语|语气|听懂|发音|语法|中到英|英到中|英语|英文", goal):
        return "language"
    if mode == "formula_rule" or re.search(r"默写公式|求导|计算|推导|公式适用", goal):
        return "formula"
    return "concept"


@dataclass(frozen=True, repr=False)
class LearningRequest:
    method: str
    goal: str
    preferences: dict = field(default_factory=dict)
    share_text: bool = False

    def provider_data(self):
        # Unstructured personal details require a separate, per-run opt-in.
        keys = ("level", "budget", "direction", "detail")
        if self.share_text:
            keys += ("known", "focus", "language", "visual")
        prefs = {k: self.preferences[k] for k in keys if self.preferences.get(k)}
        return {"goal": self.goal, "preferences": prefs,
                "guidance": guidance(self.method, self.goal, prefs)}

    def limit(self, settings, *, capacity=30):
        """The provider's own capacity remains an upper bound."""
        preferred = self.preferences.get("budget")
        budget = min(capacity, preferred if type(preferred) is int and 1 <= preferred <= 30
                     else settings.card_hard_max)
        if budget == settings.card_hard_max:
            return settings
        return replace(settings, card_hard_max=budget,
                       preferred_card_min=min(budget, settings.preferred_card_min),
                       preferred_card_max=min(budget, settings.preferred_card_max))


def evidence_quotes(source, excerpt, answer):
    """Return exact strings, never an inferred paraphrase posing as a quote."""
    excerpt = excerpt.replace("\r\n", "\n").strip()
    if excerpt and "\n" not in excerpt and len(excerpt) <= 360 and excerpt in source:
        return [(excerpt, "quote")]
    parts = [part.strip() for part in re.split(r"\n+|…+|\.{3,}", excerpt) if part.strip()]
    matches = [p for p in parts if len(p) <= 360 and p in source]
    if matches:
        if len(matches) == 1 and excerpt in source and len(excerpt) <= 360:
            return [(excerpt, "quote")]
        kind = "summary" if 1 < len(matches) == len(parts) <= 8 else "uncertain"
        return [(p, kind) for p in dict.fromkeys(matches)][:8]

    # A nearby passage is a search lead only. Avoid attempting semantic
    # retrieval or silently inventing a quotation when the answer is absent.
    for text in (answer.strip(), excerpt):
        if not 3 <= len(text) <= 360:
            continue
        pos = source.find(text)
        if pos >= 0:
            start = max(source.rfind("\n", 0, pos) + 1, pos - (360 - len(text)) // 2)
            end = source.find("\n", pos + len(text))
            return [(source[start:min(start + 360, end if end >= 0 else len(source))].strip(),
                     "uncertain")]
    return [(source.lstrip()[:360].strip(), "uncertain")]
