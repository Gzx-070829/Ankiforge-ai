"""Last checks for generated, persisted fields. Never echo suspected private text.

This is not an arbitrary HTML sanitizer. Keep the writer's escaping, exact
template checks, evidence scope and user review. A plain URL may cite a paper.
"""
from __future__ import annotations

from html.parser import HTMLParser
import re
from typing import Iterable


ALT = "题图。如果未显示，请先下载媒体再作答。"


class PortableError(ValueError):
    """Safe for display, even when a field contains a live credential."""


_PRIVATE = re.compile(
    r"file:/{1,3}|(?<![a-z0-9])[a-z]:[\\/]|\\\\[\w.-]+\\[\w.-]+"
    r"|(?<![a-z0-9./])(?:~/|/(?:users|home|private|var|tmp|volumes|mnt|opt|etc|usr|root|media|applications|windows)/)"
    r"|(?<![\w./])/(?:[\w.-]+/)+[\w.-]+\.[a-z0-9]{1,8}\b"
    r"|https?://(?:localhost|127(?:\.\d+){3}|\[::1\])(?:[:/?#]|$)"
    r"|https?://[^/\s@:]+:[^/\s@]+@"
    r"|(?<![a-z0-9])(?:sk-[\w-]{20,}|gh[pousr]_[\w-]{24,}|github_pat_[\w-]{20,}|AKIA[A-Z0-9]{16})"
    r"|(?<![a-z0-9])bearer\s+[a-z0-9_./+=-]{16,}"
    r"|(?<![a-z0-9])(?:api[_-]?key|(?:(?:access|refresh|auth)[_-]?)?token|session(?:[_-]?id)?|"
    r"password|authorization|secret[_-]?key)"
    r"""["']?\s*[:=]\s*["']?[a-z0-9_./+=-]{8,}"""
    r"|-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----",
    re.I,
)
_ACTIVE = re.compile(
    r"data:(?:image|audio|video|application|text|font)/|\[\s*(?:sound\s*:|latex\])"
    r"|\\(?:href|url|includegraphics|require|cssId|htmlClass|htmlStyle|htmlData)\s*[\[{]"
    r"|(?:javascript|pycmd|ankiweb|anki-mobile):", re.I,
)
_MARKUP_ERROR = "卡片含未支持的标记或媒体。请改用普通文字和随卡保存的图片。"


def validate_text(text: str) -> None:
    if _PRIVATE.search(text):
        raise PortableError("内容可能含本机路径、接口或凭证，请删除后重试。")
    if _ACTIVE.search(text):
        raise PortableError(_MARKUP_ERROR)


class _Fields(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)

    def handle_starttag(self, tag, attrs):
        if tag not in {"br", "hr", "div", "span", "b", "strong", "small", "p", "i", "em",
                       "u", "details", "summary", "img", "table", "caption", "thead", "tbody", "tr",
                       "th", "td"} or len(attrs) != len(dict(attrs)):
            raise PortableError(_MARKUP_ERROR)
        if tag == "img" and not re.fullmatch(r"ankiforge-[0-9a-f]{64}\.png", dict(attrs).get("src") or ""):
            raise PortableError(_MARKUP_ERROR)
        for key, val in attrs:
            if key == "name":
                from .figure_windows import window_name
                if window_name(tag, attrs):
                    continue
            if tag == "img" and key == "src":
                continue
            if tag == "img" and key == "alt" and val in ("", ALT):
                continue
            if tag == "th" and key == "scope" and val in {"col", "row"}:
                continue
            if key in {"class", "id"} and re.fullmatch(r"[a-zA-Z0-9_ -]+", val or ""):
                continue
            if key == "style" and re.fullmatch(r"[a-zA-Z0-9.:; %(),/\-]+", val or "") and not re.search(
                    r"url|expression|image-set|/\*", val, re.I):
                continue
            raise PortableError(_MARKUP_ERROR)

    def handle_comment(self, data):
        raise PortableError(_MARKUP_ERROR)


def validate_fields(fields: Iterable[str]) -> None:
    """Call on generated HTML before persistence, never on temporary preview data URLs."""
    for field in fields:
        parser = _Fields()
        parser.feed(field)
        parser.close()
        validate_text("".join(parser.parts))
