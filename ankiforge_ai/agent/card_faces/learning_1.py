"""An optional, script-free Basic card. All styling lives in the Anki note type.

Keep this version immutable. The validator admits this exact combination only.
Fields, duplicate detection, receipts and in-place edits remain ordinary Basic.
"""

NAME = "AnkiForge 学习卡"
FIELDS = ("Front", "Back", "Extra", "Source")

# The disclosure changes the size of the original image. No copies, scripts,
# external assets or answer data on the question side.
_PROMPT = (
    '<details class="afs-zoom"><summary><span>放大原图</span>'
    '<span>适合窗口</span></summary></details>'
    '<div class="afs-prompt">{{Front}}</div>'
)
QUESTION = (
    '<div class="afs-sheet afs-question"><div class="afs-line">'
    '<span class="afs-label">问题</span>' + _PROMPT + '</div></div>'
)
ANSWER = (
    '<div class="afs-sheet afs-answer" id="answer">'
    '<div class="afs-label">答案</div><div class="afs-key">{{Back}}</div>'
    '{{#Extra}}<div class="afs-more">{{Extra}}</div>{{/Extra}}'
    '<div class="afs-line"><span class="afs-label">原题</span>'
    '<details class="afs-plain"><summary><span>隐藏标记</span>'
    '<span>显示标记</span></summary></details>' + _PROMPT + '</div>'
    '{{#Source}}<div class="afs-proof">{{Source}}</div>{{/Source}}</div>'
)

# Each selector is local to the face. Use the same declarations and order in
# the Anki model and inside the review's per-face isolation boundary.
_RULES = (
    (".afs-sheet",
     "--ink:#292622; --sub:#554f49; --accent:#a24613; --line:#ddd7d0; "
     "--tint:#fff6ed; color:var(--ink); font:400 19px/1.68 system-ui,"
     "'Microsoft YaHei','PingFang SC',sans-serif; text-align:start; "
     "max-width:37em; margin:0 auto; padding:clamp(16px,4vw,36px) 3%; "
     "overflow-wrap:anywhere; box-sizing:border-box"),
    (".nightMode .afs-sheet, .night_mode .afs-sheet",
     "--ink:#f6f2ed; --sub:#d8d1cb; --accent:#ffb17d; --line:#514b47; --tint:#3b322b"),
    (".afs-line",
     "display:grid; grid-template-columns:minmax(0,1fr) auto auto; align-items:center"),
    (".afs-label", "font-size:15px; font-weight:600; color:var(--accent); letter-spacing:.1em"),
    (".afs-label::before",
     "content:''; display:inline-block; height:12px; width:3px; border-radius:2px; "
     "margin-inline-end:9px; background:currentColor; vertical-align:-1px"),
    (".afs-prompt, .afs-key", "grid-column:1 / -1; margin-top:10px; min-width:0; overflow-x:auto"),
    (".afs-question .afs-prompt, .afs-key", "font-size:1.24em; font-weight:600; line-height:1.58"),
    (".afs-more", "margin-top:16px; color:var(--sub); overflow-x:auto"),
    (".afs-answer .afs-line", "border-top:1px solid var(--line); margin-top:24px; padding-top:16px"),
    (".afs-answer .afs-line .afs-label, .afs-answer .afs-prompt", "color:var(--sub)"),
    (".afs-proof", "color:var(--sub); font-size:16px; margin-top:20px; overflow-x:auto"),
    (".afs-proof details > div", "margin:8px 0; padding:8px 12px; background:var(--tint); border-radius:8px"),
    (".afs-sheet summary",
     "color:var(--accent); cursor:pointer; font-size:15px; padding:4px 2px; text-align:start"),
    (".afs-sheet summary:focus-visible", "outline:2px solid var(--accent); outline-offset:-2px"),
    (".afs-sheet summary:hover", "text-decoration:underline"),
    (".afs-sheet img", "display:block; margin:14px auto 0; height:auto; max-width:100%; max-height:58vh"),
    (".afs-answer img", "max-height:38vh"),
    (".afs-figure", "display:block; position:relative; width:fit-content; max-width:100%; margin:14px auto 0"),
    (".afs-figure img", "margin:0"),
    (".afs-region", "display:none"),
    (".afs-answer .afs-region",
     "display:block; position:absolute; pointer-events:none; box-sizing:border-box; "
     "border:2px solid #c65008; box-shadow:0 0 0 1px white,inset 0 0 0 1px white; border-radius:3px"),
    (".afs-zoom, .afs-plain", "display:none"),
    (".afs-line:has(img) .afs-zoom, .afs-line:has(.afs-region) .afs-plain", "display:block"),
    (".afs-plain", "margin-inline-end:12px"),
    (".afs-plain[open] ~ .afs-prompt .afs-region", "display:none"),
    (".afs-line details:not([open]) span:last-child, .afs-line details[open] span:first-child", "display:none"),
    (".afs-zoom[open] + .afs-prompt img", "max-width:none !important; max-height:none; min-width:200%"),
    (".afs-zoom[open] + .afs-prompt .afs-figure", "max-width:none; min-width:200%"),
    (".afs-zoom[open] + .afs-prompt .afs-figure img", "min-width:100%"),
    (".afs-sheet mjx-container[display]",
     "max-width:100%; overflow-x:auto; padding:6px 0; text-align:start !important"),
    (".afs-sheet .af-caption", "margin-top:8px; font-size:16px"),
)


def stylesheet(prefix=""):
    return "\n".join(
        ", ".join(prefix + s for s in selectors.split(", ")) + " {" + declarations + "}"
        for selectors, declarations in _RULES
    )


CSS = stylesheet()


def matches(model, *, css=CSS, question=QUESTION, answer=ANSWER, fields=FIELDS):
    if model["type"] != 0 or model.get("css") != css or len(model["tmpls"]) != 1:
        return False
    card = model["tmpls"][0]
    return (tuple(f["name"] for f in model["flds"]) == fields
            and all(field.get("ord", i) == i for i, field in enumerate(model["flds"]))
            and card["qfmt"] == question and card["afmt"] == answer
            and not card.get("bqfmt") and not card.get("bafmt")
            and not card.get("did") and card.get("ord", 0) == 0
            and model.get("req") == [[0, "any", [0]]])


def annotated_image(image, evidence):
    """Use only validated thousandths. Text stays in the separate Source field."""
    from ..occlusion import validate

    regions = []
    for ref in evidence:
        if ref.get("kind") != "image" or "roi" not in ref:
            continue
        # Evidence regions, unlike masks, are allowed to overlap each other.
        rect, = validate([ref["roi"]])
        style = ";".join(f"{name}:{rect[k]/10:g}%" for k, name in zip("xywh", ("left", "top", "width", "height")))
        regions.append(f'<span class="afs-region" style="{style}"></span>')
    if not regions:
        return image
    return '<span class="afs-figure">' + image.removeprefix("<br>") + "".join(regions) + "</span>"
