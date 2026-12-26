"""Plain text differences shared by saved edits, unsaved drafts and exercises."""
from __future__ import annotations

from difflib import SequenceMatcher
from html import escape
import re

from ..agent.collection import Problem
from ..agent.inputs import _text

# TeX delimiters must stay inside the same DOM text node. Latin words and
# decimals change as a unit, Chinese punctuation and characters individually.
_TOKEN = re.compile(r"\\\([^\n]*?\\\)|\\\[[^\n]*?\\\]|[A-Za-z]+(?:['’-][A-Za-z]+)*|\d+(?:\.\d+)?|.", re.S)


def spans(text, base):
    """Yield (content, changed) without quadratic work on a whole long page."""
    if text == base or not text:
        return [(text, False)]
    if len(text) + len(base) > 16000:
        return [(text, False)]
    left, right = _TOKEN.findall(text), _TOKEN.findall(base)
    # Strip common edges before handling dense/repeated sequences.
    start = end = 0
    size = min(len(left), len(right))
    while start < size and left[start] == right[start]:
        start += 1
    while end < size - start and left[-end - 1] == right[-end - 1]:
        end += 1
    parts = [("".join(left[:start]), False)] if start else []
    a, b = left[start:len(left)-end], right[start:len(right)-end]
    if len(a) * len(b) > 600_000:
        parts.append(("".join(a), True))
    else:
        for tag, i, j, _, _ in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
            if i != j:
                parts.append(("".join(a[i:j]), tag != "equal"))
    if end:
        parts.append(("".join(left[-end:]), False))
    return parts


def highlight(text, base):
    # An unfinished local edit can contain an invalid expression. Keep that
    # editable, but do not ask MathJax to parse it in the comparison.
    if "\\" in text:
        try:
            _text("back", text, True)
        except Problem:
            return '<code class="tex2jax_ignore">' + escape(text) + '</code>'
    return "".join("<mark>" + escape(s) + "</mark>" if changed else escape(s)
                   for s, changed in spans(text, base))
