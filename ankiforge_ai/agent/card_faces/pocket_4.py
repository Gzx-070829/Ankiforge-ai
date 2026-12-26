"""Opt-in portable face. No desktop bridge or JavaScript is needed to read it."""
import re

from . import learning_3 as base

NAME = "AnkiForge 随身卡 4"
# The original page is an answer-side affordance. A crop is a reading aid,
# not redaction: the original PNG is still in the collection.
QUESTION = base.QUESTION.replace(base._TOGGLE, "").replace("放大原图", "放大题图")
ANSWER = base.ANSWER


def picture_viewport(image):
    """Only pan the diagram. Keep the time, operation and signs in view."""
    return '<span class="afs-pan">' + image.removeprefix("<br>") + "</span>"


def answer_block(html, text):
    lines = text.split("\n")
    for n, line in enumerate(lines):
        if n and re.match(r"(?i)^\s*(?:self[- ]check\b|check (?:both|your|whether)\b|自查|核对要点)", line):
            tag, body = html.split(">", 1)
            parts = body[:-6].split("<br>")
            if len(lines) != len(parts):
                break
            lead = base.answer_block(tag + ">" + "<br>".join(parts[:n]) + "</div>", "\n".join(lines[:n]))
            if 'class="afs-check"' in lead:
                break  # Keep working and the check under one answer heading.
            return lead[:-6] + '<br><span class="afs-check">' + "<br>".join(parts[n:]) + "</span></div>"
    return base.answer_block(html, text)

_FAMILY = ("font-family:-apple-system,BlinkMacSystemFont,'Segoe UI','PingFang SC',"
           "'Microsoft YaHei',system-ui,sans-serif")
_RULES = (
    (".afs-sheet, .afs-sheet .afs-label, .afs-answer .afs-check, "
     ".afs-sheet .af-front .afs-passage, .afs-sheet .af-back .afs-letter", _FAMILY),
    (".afs-sheet", "width:100%; max-width:42rem; padding:1rem 2%; line-height:1.64"),
    (".afs-sheet .afs-line", "gap:8px 12px; min-width:0"),
    (".afs-line .afs-label", "letter-spacing:.07em; font-size:15px; min-width:3em"),
    (".afs-key, .afs-question .afs-prompt",
     "font-size:21px; font-size:clamp(1.25rem,5vw,1.55rem); font-weight:600; "
     "text-wrap:pretty; line-height:1.58; overflow-wrap:anywhere"),
    (".afs-answer .afs-result", "border-inline-start-width:3px; padding:14px 4%; border-radius:3px 12px 12px 3px"),
    (".afs-answer .afs-check, .afs-sheet .af-front .afs-passage, .afs-sheet .af-back .afs-letter",
     "font-size:18px; font-size:clamp(1.1rem,4.6vw,1.23rem); line-height:1.59; font-weight:400"),
    (".afs-sheet summary", "min-height:44px; box-sizing:border-box; padding-block:10px; "
     "font-size:16px; font-weight:500; line-height:1.5; overflow-wrap:anywhere"),
    (".afs-sheet .afs-line summary", "padding:9px 12px"),
    (".afs-sheet .afs-proof", "margin-top:6px; font-size:16px"),
    (".afs-sheet .afs-more, .afs-sheet .afs-recall", "margin-top:6px; padding:2px 0"),
    (".afs-sheet img", "filter:none !important; object-fit:contain; background:#fff; color:#33423f; font-size:1rem"),
    (".afs-sheet mjx-container[display], .afs-answer .afs-key mjx-container[display]",
     "font-size:1.04rem !important; font-size:clamp(1.04rem,4.6vw,1.36rem) !important; "
     "max-width:100%; overflow-x:auto; padding-block:8px"),
    (".mobile .afs-sheet, .iphone .afs-sheet", "padding:10px 1.5%"),
    (".ipad .afs-sheet, .mac .afs-sheet", "max-width:42rem; margin-inline:auto"),
    (".afs-sheet .afs-more, .afs-sheet .afs-recall, .afs-sheet .afs-proof, .afs-result, .afs-sheet .af-front, .afs-sheet .af-back",
     "min-width:0; box-sizing:border-box; max-width:100%"),
    (".afs-sheet mjx-container:not([display])",
     "margin-inline:0; max-width:100%; overflow-x:auto; padding-block:.4em"),
    (".afs-sheet.afs-question .afs-prompt mjx-container:not([display])",
     "font-size:1.16rem !important; font-size:clamp(1.16rem,4.7vw,1.44rem) !important"),
    (".afs-question .afs-prompt .af-front", "text-wrap:balance; line-break:strict"),
    (".afs-question .afs-prompt .afs-passage", "text-wrap:pretty"),
    (".afs-sheet .afs-pan", "display:block; width:100%; max-width:100%; min-width:0; overflow-x:auto; "
                           "overscroll-behavior-x:contain; -webkit-overflow-scrolling:touch; text-align:start"),
    # Doubling a viewport is useful. Expanding to the full 2000+ source
    # pixels can push both axes and the return control off the first screen.
    (".afs-sheet .afs-zoom[open] + .afs-prompt .af-front > img, "
     ".afs-sheet .afs-zoom[open] + .afs-prompt .afs-pan > img, "
     ".afs-sheet .afs-zoom[open] + .afs-prompt .afs-figure",
     "width:230%; width:clamp(200%,46rem,250%)"),
    (".afs-sheet .afs-zoom[open] + .afs-prompt .afs-figure img", "width:100%"),
    (".afs-sheet .afs-zoom[open] + .afs-prompt .afs-crop", "min-width:200%"),
    # Keep the viewport even in engines that discard selectors using :has().
    (".afs-question .afs-prompt .afs-crop, .afs-original:not([open]) ~ .afs-prompt .afs-crop",
     "display:block; position:relative; overflow:hidden; width:100%; max-width:100%; "
     "aspect-ratio:var(--af-ratio); margin:14px auto 0"),
    (".afs-question .afs-prompt .afs-crop img, .afs-original:not([open]) ~ .afs-prompt .afs-crop img",
     "position:absolute; top:0; left:0; margin:0; width:var(--af-width) !important; "
     "height:auto; min-width:0; max-width:none !important; max-height:none !important; "
     "transform:var(--af-shift)"),
    (".afs-question .afs-crop .afs-region, .afs-original:not([open]) ~ .afs-prompt .afs-crop .afs-region",
     "display:none"),
)


def stylesheet(prefix=""):
    # An independent question image need not contain any source-page text.
    inherited = tuple(
        rule for rule in base._RULES
        if ".af-front::before" not in rule[0]
        and ".afs-line:not(:has(.afs-original[open]))" not in rule[0]
    )
    extra = "\n".join(
        ", ".join(prefix + s for s in selectors.split(", ")) + " {" + declarations + "}"
        for selectors, declarations in inherited + _RULES
    )
    return base.previous.stylesheet(prefix) + "\n" + extra


CSS = stylesheet()
