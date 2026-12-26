"""Two literal observations about a batch of one-way questions, never a grade."""
from __future__ import annotations

import re
import unicodedata


def _text(value: str) -> str:
    # Preserve case (e.g. mW vs MW), signs, superscripts and decimal points.
    return " ".join(unicodedata.normalize("NFC", value).split())


def _visible(answer: str, question: str) -> bool:
    # Avoid partial words and numbers in spaced scripts. A Chinese phrase can
    # occur in the middle of an unsegmented sentence.
    if answer not in question:
        return False
    return re.search(r"(?<![a-zA-Z0-9_])" + re.escape(answer) + r"(?![a-zA-Z0-9_])", question) is not None


def assess_set(items: list[dict]) -> list[dict]:
    """Report one pair and one majority at most. Never return answer text."""
    fronts = {}
    groups = {}
    openings = {}
    for item in items:
        if not item["selected"] or item.get("duplicate"):
            continue
        key = item["id"]
        fronts[key] = _text(item["front"])
        first = re.split(r"[。！？!?]|\.(?=\s|$)", _text(item["back"]), maxsplit=1)[0].strip()
        if first:
            groups.setdefault(first, []).append(key)
            # A short decision can precede distinct reasons in the same
            # sentence. Don't split a comma within a number.
            opening = re.split(r"，|,(?!\d)", first, maxsplit=1)[0].strip()
            if opening:
                openings.setdefault(opening, []).append(key)

    hints = []
    # Prefer a longer match when several terms recur in the same lesson.
    for answer in sorted(groups, key=len, reverse=True):
        if sum(c.isalpha() for c in answer) < 3:
            continue
        target = next((k for k in groups[answer] if answer not in fronts[k]), None)
        if target is None:
            continue
        source = next((k for k, text in fronts.items() if _visible(answer, text)), None)
        if source is not None:
            hints.append(dict(kind="answer_visible", ids=[target, source],
                              hint="一道题的答案首句出现在另一道题的题面。若能照抄，换个问法，保留必要的已知条件。"))
            break
    for keys in openings.values():
        if len(keys) >= 3 and len(keys) * 2 > len(fronts):
            hints.append(dict(kind="repeated_answer", ids=keys,
                              hint=f"拟写入的 {len(fronts)} 题中有 {len(keys)} 题答案开头相同。"
                                   "若只猜结论就能得分，改问决定这一步的依据。"))
            break
    return hints


def record(task, req):
    """Optional, same-turn editorial observations. A client never approves by sending them."""
    if "set_check" not in req:
        return
    from .collection import Problem, digest
    from .inputs import _keys
    from .study_plan import value
    index = {i["id"]: i for i in task["items"]}
    rows = req["set_check"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= 6:
        raise Problem("整组核对可附 1 至 6 处具体问题。没有问题请直接省略。")
    observations = []
    for row in rows:
        _keys(row, ("ids", "shortcut", "why", "fix"))
        keys = row["ids"]
        if (not isinstance(keys, list) or not 2 <= len(keys) <= 3
                or not all(isinstance(k, str) and k in index for k in keys) or len(set(keys)) != len(keys)):
            raise Problem("请标明同批中可能互相提示的两至三道题。")
        observations.append(dict(ids=keys, fingerprint=digest([_content(index[k]) for k in keys]),
                                 **{k: value(row[k], 240) for k in ("shortcut", "why", "fix")}))
    task["_set_check"] = observations


def _content(item):
    return [item.get(k) for k in ("front", "back", "extra", "caption", "png", "evidence")]


def current(view):
    from .collection import digest
    index = {i["id"]: i for i in view["items"] if i["selected"] and not i.get("duplicate")}
    return [dict(kind="editorial", ids=r["ids"],
                 hint=f'助手提示　{r["shortcut"]}　{r["why"]}　建议　{r["fix"]}')
            for r in view.get("_set_check", []) if set(r["ids"]) <= index.keys()
            and r["fingerprint"] == digest([_content(index[k]) for k in r["ids"]])]
