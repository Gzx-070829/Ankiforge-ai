"""Pocket Card 5. All study interactions must work from local HTML and CSS alone."""
from __future__ import annotations

import re

from . import learning_1, pocket_4 as previous


NAME = "AnkiForge 随身卡 5"
FIELDS = learning_1.FIELDS + ("Guide",)
# Keep the Front byte-compatible with Pocket 4, including the duplicate
# key. An auxiliary cutout can never make an empty question studyable.
_PROMPT = '<div class="afs-prompt">{{Front}}</div>'
_LINE = _PROMPT + "{{#Front}}{{Guide}}{{/Front}}"
QUESTION = previous.QUESTION.replace(_PROMPT, _LINE)
ANSWER = previous.ANSWER.replace(_PROMPT, _LINE)


def answer_block(html, text):
    """Keep explicit self-checks and long derivations available offline."""
    content = previous.answer_block(html, text)
    head, sep, rest = content.partition('<span class="afs-check">')
    if not sep or not rest.endswith("</span></div>"):
        return content
    lines = rest[:-len("</span></div>")].split("<br>")
    cut = next((i for i, line in enumerate(lines) if re.match(
        r"(?i)^\s*(?:自查|核对要点|self[- ]check\b|check (?:both|your|whether)\b)", line)), None)
    if 'class="afs-letter"' in head:
        # The previous renderer has already split complete English lines
        # from the Chinese check. It needn't start with a literal label.
        cut = 0
    if len(lines) >= 3 and len(text) >= 85 and cut != 0:
        cut = 1
    if cut is None:
        return content
    before, after = "<br>".join(lines[:cut]), "<br>".join(lines[cut:])
    for part in (head, before, after):
        if part.count(r"\(") != part.count(r"\)") or part.count(r"\[") != part.count(r"\]"):
            return content
    title = "完整推导与自查"
    if "afs-letter" in head:
        title = "核对意思"
    elif after.lstrip().startswith(("自查", "核对要点")):
        title = "自查要点"
    elif after.startswith(("Check ", "Self-check")):
        title = "Self-check"
    # Keep the short line inside a span, but place the disclosure beside
    # it. HTML parsers need a block parent for details.
    lead = sep + before + "</span>" if before else ""
    return (head.removesuffix("<br>") + ("<br>" + lead if lead else "") +
            f'<details class="af-follow"><summary>{title}</summary>{after}</details></div>')


_RULES = (
    (".afs-sheet", "max-width:46rem; padding:clamp(10px,2vh,24px) 1%; line-height:1.62"),
    (".afs-sheet .afs-line", "padding:0; gap:6px 10px"),
    (".afs-line > .afs-label", "font-size:15px; letter-spacing:0; font-weight:500"),
    (".afs-sheet .afs-result", "background:none; padding:0; border:none"),
    (".afs-sheet .afs-result > .afs-label", "letter-spacing:0; font-weight:500"),
    (".afs-sheet .afs-result .afs-key", "color:var(--af-accent)"),
    (".afs-sheet .afs-result .af-back", "font-variant-numeric:tabular-nums; text-wrap:pretty"),
    (".afs-sheet .afs-result .afs-check", "margin-top:10px; padding-top:0; border:0; color:var(--af-ink)"),
    (".afs-sheet .afs-result .afs-letter", "color:var(--af-ink); font-size:clamp(20px,5.2vw,25px); line-height:1.56"),
    (".afs-sheet .af-follow", "font-size:1.1rem; line-height:1.63; margin-top:8px; font-weight:400; "
                              "color:var(--af-ink); text-wrap:pretty; text-align:start"),
    (".afs-sheet .af-follow summary", "font-size:1rem; color:var(--af-accent)"),
    (".afs-sheet .afs-prompt .afs-pan", "margin:12px auto 0"),
    (".afs-sheet .afs-prompt .afs-pan > img", "margin:0 auto; border-radius:5px"),
    (".afs-sheet .af-guide", "box-sizing:border-box; width:100%; min-width:0; flex:0 0 100%; margin:4px 0; "
                            "font-size:1rem; line-height:1.5; text-align:start; color:var(--af-ink); "
                            "font-weight:400; font-variant-numeric:tabular-nums; order:4"),
    (".af-guide .af-windows", "display:flex; align-items:start; flex-wrap:wrap; gap:4px; margin:5px auto"),
    (".af-guide .af-window", "flex:1 0 78px; max-width:100%; min-width:0; box-sizing:border-box"),
    (".af-guide .af-window[open]", "order:-1; flex-basis:100%"),
    (".afs-line .af-guide summary", "box-sizing:border-box; min-height:44px; padding:10px 2px; "
                                     "border:0; border-radius:5px; font-size:1rem; font-weight:500; "
                                     "color:var(--af-accent); line-height:1.45; text-align:center; "
                                     "background:var(--af-tint); overflow-wrap:anywhere; list-style:none"),
    (".afs-line .af-guide summary::-webkit-details-marker", "display:none"),
    (".afs-line .af-guide summary:focus-visible", "outline:2px solid currentColor; outline-offset:-2px"),
    (".afs-sheet .af-guide .af-window[open] summary", "background:none; padding:10px 4px; color:var(--af-accent)"),
    (".af-guide .af-window[open] summary::after", "content:'　收起'"),
    ("[data-af-ui=en] .af-guide .af-window[open] summary::after", "content:'　Collapse'"),
    (".af-guide .af-window:not([open]) .af-ms", "display:none"),
    (".af-guide .af-ms", "font-weight:inherit"),
    (".af-guide .af-pane", "display:flex; margin:6px auto; width:100%; max-width:clamp(268px,69vh,440px); overflow:hidden; "
                           "background:white; border-radius:5px; isolation:isolate"),
    (".af-guide .af-pane > div", "flex:none; position:relative; overflow:hidden; height:auto"),
    (".af-guide.af-bitmap .af-pane > div + div", "box-shadow:-2px 0 0 #819592"),
    (".afs-sheet .af-guide .af-pane img", "position:absolute; display:block; height:auto !important; "
                                         "max-height:none !important; max-width:none !important; min-width:0; "
                                         "margin:0 !important; padding:0; border:0; border-radius:0; filter:none !important"),
    (".af-guide .af-key, .af-guide .af-unit", "text-align:center; text-wrap:balance; line-height:1.5; font-size:1rem"),
    (".af-guide .af-unit", "color:var(--af-secondary); margin:4px 0 8px"),
    (".af-guide .af-times", "font-size:1rem; color:var(--af-secondary)"),
    (".afs-sheet .af-guide details.af-data > summary", "background:none; text-align:start; padding-inline:0"),
    (".af-guide .af-data summary::before", "content:'＋ '; font-weight:600"),
    (".af-guide .af-data[open] summary::before", "content:'− '"),
    (".af-guide .af-grid", "max-width:100%; overflow-x:auto"),
    (".af-guide table", "width:100%; font-size:1rem; font-variant-numeric:tabular-nums; "
                         "border-collapse:collapse; color:var(--af-ink); background:none"),
    (".af-guide caption", "text-align:start; text-wrap:balance; font-size:1rem; color:var(--af-secondary); margin:2px 0 8px"),
    (".af-guide th, .af-guide td", "font-size:1rem; line-height:1.5; color:inherit; text-align:center; "
                                    "padding:6px 3px; border:0; border-bottom:1px solid var(--af-rule)"),
    (".af-guide th", "background:var(--af-tint); font-weight:600"),
    (".af-guide td, .af-guide tbody th", "white-space:nowrap"),
    # Disclosures stay useful on engines without :has(). Current engines
    # give the window the overview's space and retain the question.
    (".afs-line:has(.af-window[open]) .afs-pan, .afs-line:has(.af-window[open]) .afs-zoom", "display:none"),
    (".afs-line > .afs-zoom[open] ~ .af-guide", "display:none"),
)


def stylesheet(prefix=""):
    return previous.stylesheet(prefix) + "\n" + "\n".join(
        ", ".join(prefix + s for s in selectors.split(", ")) + " {" + declarations + "}"
        for selectors, declarations in _RULES
    )


CSS = stylesheet()
