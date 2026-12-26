"""Passive third layout. One original media file, optional author-checked viewport."""
from __future__ import annotations

import base64
import re
import struct

from . import learning_2 as previous
from .learning_1 import annotated_image

NAME = "AnkiForge 学习卡 3"
_TOGGLE = (
    '<details class="afs-original"><summary><span>查看原页</span>'
    '<span>只看图形</span></summary></details>'
)
_LINE = _TOGGLE + previous._ZOOM + previous._PROMPT
QUESTION = (
    '<div class="afs-sheet afs-question"><div class="afs-line">'
    '<div class="afs-label">本题</div>' + _LINE + '</div></div>'
)
ANSWER = (
    '<div class="afs-sheet afs-answer" id="answer">'
    '<div class="afs-result"><div class="afs-label">参考答案</div>'
    '<div class="afs-key">{{Back}}</div></div>'
    '{{#Extra}}<details class="afs-more"><summary>展开说明</summary>{{Extra}}</details>{{/Extra}}'
    '<details class="afs-recall"><summary>回看题目</summary><div class="afs-line">'
    '<div class="afs-label">本题</div>' + previous._MARKS + _LINE + '</div></details>'
    '{{#Source}}<div class="afs-proof">{{Source}}</div>{{/Source}}</div>'
)

_RULES = (
    (".afs-more, .afs-proof, .afs-recall",
     "padding:5px 0; margin:10px 2% 0; border-top:1px solid var(--af-rule)"),
    (".afs-answer .afs-line", "margin-top:6px"),
    (".afs-answer .afs-key .af-back", "font-weight:600; font-size:1em; text-wrap:pretty"),
    (".afs-answer .afs-check",
     "display:block; margin-top:10px; padding-top:8px; border-top:1px solid var(--af-edge); "
     "font:400 18px/1.6 'Segoe UI','Microsoft YaHei',sans-serif"),
    # The clipped accessibility copy may be wider than the typeset expression.
    # Keep MathML available to assistive technology without making short sums scroll.
    (".afs-sheet mjx-container > mjx-assistive-mml", "width:1px !important"),
    (".afs-answer .afs-key mjx-container[display], .afs-more mjx-container[display]",
     "font-size:clamp(16px,4.1cqi,21px) !important; padding:6px 0; margin:4px 0 !important"),
    (".afs-sheet .af-front .afs-passage, .afs-sheet .af-back .afs-letter",
     "display:block; text-wrap:pretty; font:400 18px/1.48 'Segoe UI','Microsoft YaHei',sans-serif; "
     "font-size:clamp(17px,3.1cqi,20px); max-width:64ch"),
    (".afs-passage > br, .afs-letter > br", "display:none"),
    (".afs-letter + br", "display:none"),
    (".afs-passage .afs-paragraph, .afs-letter .afs-paragraph", "display:block; margin-top:8px"),
    (".afs-passage .afs-ask", "color:var(--af-ink); font-weight:600; margin-top:13px"),
    (".afs-letter:has(+ br + .afs-check) + br + .afs-check",
     "font-size:17px; line-height:1.5; font-weight:500"),
    (".afs-original", "display:none"),
    (".afs-line:has(.afs-crop) .afs-original", "display:block"),
    (".afs-line:has(.afs-crop):not(:has(.afs-original[open])) .afs-plain", "display:none"),
    (".afs-line .afs-plain[open] ~ .afs-prompt .afs-crop .afs-region", "display:none"),
    (".afs-question .afs-original[open] ~ .afs-prompt .afs-crop .afs-region:not(:first-of-type)", "display:none"),
    (".afs-line:has(img) .af-front::before",
     "content:'按本题作答，图中原有问题仅供参考。'; color:var(--af-accent); display:block; "
     "font-size:15px; font-weight:400; margin-bottom:6px"),
    (".afs-line:has(.afs-crop):not(:has(.afs-original[open])) .af-front::before", "display:none"),
    (".afs-line:not(:has(.afs-original[open])) .afs-crop",
     "display:block; overflow:hidden; position:relative; width:100%; max-width:100%; "
     "aspect-ratio:var(--af-ratio); margin:14px auto 0"),
    (".afs-line:not(:has(.afs-original[open])) .afs-crop img",
     "position:absolute; top:0; left:0; margin:0; width:var(--af-width) !important; "
     "min-width:0; max-width:none !important; max-height:none !important; transform:var(--af-shift)"),
    (".afs-zoom[open] + .afs-prompt .afs-crop", "min-width:200%"),
    (".afs-original[open] ~ .afs-prompt .afs-crop",
     "display:block; width:fit-content; max-width:100%; position:relative; margin:14px auto 0"),
    (".afs-original[open] ~ .afs-prompt .afs-crop img", "margin:0"),
    (".afs-original[open] ~ .afs-zoom[open] + .afs-prompt .afs-crop img", "min-width:100%"),
    (".afs-original[open] ~ .afs-prompt .afs-region",
     "display:block; position:absolute; box-sizing:border-box; border:2px solid #cb5100; pointer-events:none"),
    (".afs-line:not(:has(.afs-original[open])) .afs-crop .afs-region", "display:none"),
)


def stylesheet(prefix=""):
    return previous.stylesheet(prefix) + "\n" + "\n".join(
        ", ".join(prefix + s for s in selectors.split(", ")) + " {" + declarations + "}"
        for selectors, declarations in _RULES
    )


CSS = stylesheet()


def _paragraphs(content, *, prompt=False):
    """Visually group long paragraphs, retaining every original line break when read back."""
    parts = content.split("<br><br>")
    out = []
    for index, part in enumerate(parts):
        ask = " afs-ask" if prompt and index == len(parts) - 1 and len(parts) > 1 and len(part) < 128 else ""
        out.append(f'<span class="afs-paragraph{ask}">{part}</span>')
    return "<br><br>".join(out)


def prompt_block(html, text):
    if len(text) < 160 or any(t in text for t in (r"\(", r"\[")):
        return html
    tag, body = html.split(">", 1)
    return tag + '><span class="afs-passage">' + _paragraphs(body[:-6], prompt=True) + "</span></div>"


def answer_block(html, text=""):
    """Keep an English passage together, otherwise separate the first answer line. Never split TeX."""
    if len(text) >= 60 and not any(t in text for t in (r"\(", r"\[")):
        # A salutation alone is not the response. For English followed by
        # a Chinese self-check, separate the languages at a whole-line boundary.
        lines = text.split("\n")
        boundary = next((i for i, line in enumerate(lines) if re.search(r"[\u3400-\u9fff]", line)), len(lines))
        if boundary and sum(ch.isascii() and ch.isalpha() for ch in "\n".join(lines[:boundary])) >= 44:
            tag, body = html.split(">", 1)
            parts = body[:-6].split("<br>")
            lead = _paragraphs("<br>".join(parts[:boundary]))
            note = "<br>".join(parts[boundary:])
            check = f'<br><span class="afs-check">{note}</span>' if note else ""
            return tag + '><span class="afs-letter">' + lead + "</span>" + check + "</div>"
    first, sep, rest = html.partition("<br>")
    if not sep or first.count(r"\(") != first.count(r"\)") or first.count(r"\[") != first.count(r"\]"):
        return html
    return first + '<br><span class="afs-check">' + rest[:-6] + '</span></div>'


def practice_image(image, card):
    from ..occlusion import validate

    evidence = card.get("evidence", ())
    crops = [r for r in evidence if r.get("kind") == "image" and r.get("practice_crop") is True]
    if len(crops) != 1 or not crops[0].get("roi"):
        return annotated_image(image, evidence)
    rect, = validate([crops[0]["roi"]])
    x, y, w, h = (rect[k] for k in "xywh")
    width, height = struct.unpack(">II", base64.b64decode(card["png"][:32])[16:24])
    style = (f"--af-ratio:{w * width}/{h * height};--af-width:{100000 / w:.6f}%;"
             f"--af-shift:translate(-{x/10:g}%,-{y/10:g}%)")
    # On the front only the practice frame can appear over the original.
    ordered = crops + [r for r in evidence if not r.get("practice_crop")]
    return annotated_image(image, ordered).replace('class="afs-figure"', f'class="afs-crop" style="{style}"', 1)
