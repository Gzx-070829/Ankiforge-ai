"""An opt-in, offline reading layout. Existing note types retain their exact CSS."""
from __future__ import annotations

import re

from . import pocket_5 as prior
from .learning_3 import prompt_block as ordinary
from .pocket_5 import FIELDS, QUESTION, ANSWER, answer_block

NAME = "AnkiForge 随身卡 6"

# A whole sequence item, never an arbitrary TeX fragment. Only split rows
# with complete delimiters, simple subscripts and a finite scalar value.
_SAMPLE = re.compile(r"\\\([a-zA-Z]\[-?\d{1,3}\]\s*=\s*[+-]?\d{1,4}(?:\.\d{1,4})?\\\)")


def prompt_block(html, text):
    """Reflow two rows of given values, preserving every character and line break."""
    lines = text.split("\n")
    tag, body = html.split(">", 1)
    fields = body[:-6].split("<br>")
    if len(lines) != len(fields) or len(lines) < 4 or len(lines) > 8:
        return ordinary(html, text)
    rows = []
    for i, line in enumerate(lines):
        if line.count(r"\(") != line.count(r"\)") or r"\[" in line or r"\]" in line:
            return html
        parts = line.split("，")
        if 2 <= len(parts) <= 6 and all(map(_SAMPLE.fullmatch, parts)):
            rows.append(i)
    if len(rows) != 2 or rows[0] < 1 or rows[1] != rows[0]+1 or rows[1] >= len(lines)-1:
        return ordinary(html, text)
    for i in rows:
        parts = fields[i].split("，")
        fields[i] = '<span class="af-series">' + "".join(
            '<span>' + value + ("，" if index < len(parts)-1 else "") + '</span>'
            for index, value in enumerate(parts)) + '</span>'
    for i in range(1, len(fields)):
        if i in rows:
            continue
        if lines[i].startswith("我的提醒　"):
            cls = "af-reminder"
        elif i < rows[0] or re.fullmatch("其余(?:样本)?均?为零。", lines[i]):
            cls = "af-given"
        else:
            cls = "af-request"
        fields[i] = f'<span class="{cls}">{fields[i]}</span>'
    return tag + '>' + '<br>'.join(fields) + '</div>'


_BODY = ("font-family:'Segoe UI','PingFang SC','Microsoft YaHei',system-ui,sans-serif; "
         "font-weight:400; line-height:1.58; font-size:clamp(17px,4.4vw,20px); text-align:start; ")
_RULES = (
    (".afs-sheet .af-front:has(.af-series) > br", "display:none"),
    (".afs-sheet .af-front:has(.af-series)", "text-align:start; text-wrap:pretty; container-type:inline-size"),
    (".afs-sheet .af-series", _BODY + "display:flex; flex-wrap:wrap; margin:12px 0 0; gap:3px 0; color:var(--af-ink)"),
    (".afs-sheet .af-series + br + .af-series", "margin-top:5px"),
    (".afs-sheet .af-series > span", "display:block; white-space:nowrap; max-width:100%; min-width:0;"
                                     " flex:0 0 auto; overflow-x:auto; padding-block:2px; box-sizing:border-box"),
    (".afs-sheet .af-given", _BODY + "display:block; margin-top:6px; color:var(--af-secondary)"),
    (".afs-sheet .af-request", _BODY + "display:block; margin-top:15px; color:var(--af-ink); font-weight:500; "
                                       "text-wrap:pretty; padding:10px 14px; background:var(--af-tint); "
                                       "border-inline-start:3px solid var(--af-accent); border-radius:1px 8px 8px 1px"),
    (".afs-sheet .af-reminder", _BODY + "display:block; margin-top:10px; font-size:17px; color:var(--af-accent)"),
    (".afs-sheet .af-guide .af-reading", _BODY + "text-align:center; font-size:17px; margin:0 0 3px; position:sticky; top:0; z-index:1; background:var(--af-paper); "
                                               "text-wrap:balance; color:var(--af-ink); font-weight:600"),
    (".afs-sheet .af-guide .af-key", "font-size:16px; line-height:1.5; text-wrap:balance"),
    (".afs-sheet .af-guide .af-unit", "line-height:1.45; font-size:16px; margin:4px 0 6px"),
    (".afs-sheet .af-guide .af-pane", "background:transparent; margin:4px auto; border-radius:6px"),
    (".afs-sheet .af-guide .af-remind", "font-size:17px; margin:0 auto 5px; text-align:start; text-wrap:pretty"),
    (".afs-sheet .af-guide .af-remind summary", "color:var(--af-accent); text-align:center; background:none"),
    (".afs-sheet .af-guide .af-remind summary::before", "content:'＋ '"),
    (".afs-sheet .af-guide .af-remind[open] summary::before", "content:'− '"),
    # A plain note on a phone can hide the big image as soon as a section
    # is open. The prompt remains available and the pixels stay unfiltered.
    (".afs-sheet .afs-line:has(.af-window[open]) .afs-pan", "display:none"),
    (".afs-sheet .afs-line:has(.af-window[open]) > .afs-label, "
     ".afs-sheet .afs-line:has(.af-window[open]) > .afs-zoom, "
     ".afs-sheet .af-guide:has(.af-window[open]) .af-times", "display:none"),
    (".afs-sheet .af-guide:has(.af-window[open]) .af-windows", "margin-top:0"),
    (".afs-sheet .af-guide:has(.af-window[open])", "margin-top:0"),
    (".afs-sheet .afs-line .afs-prompt .afs-pan", "background:transparent"),
    (".afs-sheet .afs-prompt .afs-pan > img", "background:transparent; filter:none !important"),
    (".afs-sheet .af-guide .af-window[open] > summary", "min-height:44px; padding:7px 3px"),
    (".afs-sheet .af-guide .af-pane img", "background:transparent; filter:none !important"),
)


def stylesheet(prefix=""):
    body = "\n".join(", ".join(prefix+s for s in selectors.split(", ")) + " {" + declarations + "}"
                     for selectors, declarations in _RULES)
    # Pairs are kept on one row at phone width. Very large system text
    # falls back to natural, whole-expression wrapping.
    return (prior.stylesheet(prefix) + "\n" + body + "\n@container (min-width:286px) and (max-width:525px) {\n" +
            prefix + ".afs-sheet .af-series:has(> span:nth-child(4):last-child) > span {flex-basis:50%}\n}")


CSS = stylesheet()
