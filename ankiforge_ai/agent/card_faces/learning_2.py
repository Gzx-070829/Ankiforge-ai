"""Second opt-in study layout. Persist only HTML/CSS in the note type.

The four fields are byte-compatible with the first layout. Keep this pair
of templates and stylesheet together when checking the native model.
"""

NAME = "AnkiForge 学习卡 2"

_ZOOM = (
    '<details class="afs-zoom"><summary><span>放大原图</span>'
    '<span>适合窗口</span></summary></details>'
)
_MARKS = (
    '<details class="afs-plain"><summary><span>隐藏标记</span>'
    '<span>显示标记</span></summary></details>'
)
_PROMPT = '<div class="afs-prompt">{{Front}}</div>'
QUESTION = (
    '<div class="afs-sheet afs-question"><div class="afs-line">'
    '<div class="afs-label">问题</div>' + _ZOOM + _PROMPT + '</div></div>'
)
ANSWER = (
    '<div class="afs-sheet afs-answer" id="answer">'
    '<div class="afs-result"><div class="afs-label">答案</div>'
    '<div class="afs-key">{{Back}}</div></div>'
    '{{#Extra}}<div class="afs-more"><div class="afs-label">补充</div>{{Extra}}</div>{{/Extra}}'
    '<div class="afs-line"><div class="afs-label">原题</div>' + _MARKS + _ZOOM + _PROMPT + '</div>'
    '{{#Source}}<div class="afs-proof">{{Source}}</div>{{/Source}}</div>'
)

_RULES = (
    (".afs-sheet",
     "--af-ink:#262523; --af-secondary:#55524e; --af-accent:#08665f; --af-rule:#d9d6d1; "
     "--af-tint:#e3f1ed; --af-paper:#fff; --af-edge:#137e73; "
     "box-sizing:border-box; max-width:760px; margin:0 auto; padding:clamp(10px,3vh,32px) 2%; "
     "color:var(--af-ink); text-align:start; overflow-wrap:anywhere; "
     "font:400 19px/1.68 'Segoe UI','PingFang SC','Microsoft YaHei',sans-serif; "
     "container-type:inline-size"),
    (".nightMode .afs-sheet, .night_mode .afs-sheet",
     "--af-ink:#f6f3ef; --af-secondary:#d3cfca; --af-accent:#87dfcd; --af-rule:#565451; "
     "--af-tint:#203e3c; --af-paper:#34383b; --af-edge:#64c8b5"),
    (".afs-sheet .afs-label",
     "font:600 15px/1.5 system-ui,'Microsoft YaHei',sans-serif; letter-spacing:.08em; "
     "color:var(--af-accent); display:flex; align-items:center; gap:12px"),
    (".afs-line, .afs-more", "padding:0 2%"),
    (".afs-line", "display:flex; flex-wrap:wrap; align-items:center; gap:8px 12px"),
    (".afs-line .afs-label", "flex:1 0 auto"),
    (".afs-line .afs-label::after, .afs-more .afs-label::after",
     "content:''; height:1px; flex:1; background:var(--af-rule)"),
    (".afs-key, .afs-prompt", "min-width:0; width:100%; text-wrap:pretty; line-break:strict"),
    (".afs-key, .afs-question .afs-prompt:not(:has(mjx-container))", "text-wrap:balance"),
    (".afs-question .afs-prompt, .afs-key",
     "font-size:24px; font-size:clamp(22px,4.8cqi,25px); font-weight:600; line-height:1.54"),
    (".afs-question .afs-prompt", "margin-top:4px"),
    (".afs-result",
     "padding:12px 4% 16px; border-radius:4px 14px 14px 4px; "
     "border-inline-start:4px solid var(--af-edge); background:var(--af-tint)"),
    (".afs-key", "margin-top:4px"),
    (".afs-key .af-back:has(br)", "font-weight:500; font-size:.93em; font-variant-numeric:tabular-nums"),
    (".afs-more", "margin-block-start:20px"),
    (".afs-more .afs-label", "margin-bottom:6px"),
    (".afs-answer .afs-line", "margin-top:22px; color:var(--af-secondary); font-size:18px"),
    (".afs-answer .afs-line .afs-label", "color:inherit"),
    (".afs-sheet .af-caption", "color:var(--af-secondary); font-size:16px; margin-top:6px"),
    (".afs-proof", "margin:14px 2% 0; color:var(--af-secondary); font-size:16px"),
    (".afs-proof .af-source > div",
     "margin-top:8px; padding:10px 14px; background:var(--af-paper); "
     "border:1px solid var(--af-rule); border-radius:10px"),
    (".afs-sheet summary", "font-size:15px; color:var(--af-accent); cursor:pointer; padding:5px 0"),
    (".afs-sheet summary:hover", "text-decoration:underline"),
    (".afs-sheet summary:focus-visible", "outline:2px solid currentColor; outline-offset:2px"),
    (".afs-line summary",
     "border-radius:8px; border:1px solid var(--af-rule); padding:4px 10px; list-style:none"),
    (".afs-line details[open] summary", "background:var(--af-tint); border-color:var(--af-edge)"),
    (".afs-zoom, .afs-plain, .afs-region", "display:none"),
    (".afs-line:has(img) .afs-zoom, .afs-line:has(.afs-region) .afs-plain", "display:block"),
    (".afs-line details:not([open]) span:last-child, .afs-line details[open] span:first-child", "display:none"),
    (".afs-sheet img", "display:block; margin:14px auto 0; max-width:100%; height:auto; max-height:60vh"),
    (".afs-answer img", "max-height:46vh"),
    (".afs-figure", "display:block; position:relative; margin:14px auto 0; width:fit-content; max-width:100%"),
    (".afs-figure img", "margin:0"),
    (".afs-answer .afs-region",
     "display:block; position:absolute; pointer-events:none; box-sizing:border-box; border-radius:3px; "
     "border:2px solid #c04b00; box-shadow:0 0 0 1px #fff,inset 0 0 0 1px #fff"),
    (".afs-plain[open] ~ .afs-prompt .afs-region", "display:none"),
    (".afs-zoom[open] + .afs-prompt", "overflow-x:auto"),
    (".afs-zoom[open] + .afs-prompt img", "max-width:none !important; max-height:none; min-width:200%"),
    (".afs-zoom[open] + .afs-prompt .afs-figure", "max-width:none; min-width:200%"),
    (".afs-zoom[open] + .afs-prompt .afs-figure img", "min-width:100%"),
    # Scale display math gently in narrow containers. Keep the entire expression
    # atomic. Wider expressions pan on their own, separate from the surrounding text.
    (".afs-sheet mjx-container[display]",
     "box-sizing:border-box; max-width:100%; overflow-x:auto; text-align:start !important; "
     "font-size:clamp(18px,4.25cqi,23px) !important; margin:10px 0 !important; padding:10px 0"),
    (".afs-more mjx-container[display]",
     "padding:12px 2%; border-radius:8px; background:var(--af-paper)"),
    # Leave room for italic overhangs on inline symbols, including subscripts.
    (".afs-sheet mjx-container:not([display])",
     "display:inline-block; box-sizing:border-box; max-width:100%; overflow-x:auto; vertical-align:middle; "
     "font-size:106% !important; padding:4px .2em; margin-inline:-.15em"),
)


def stylesheet(prefix=""):
    return "\n".join(
        ", ".join(prefix + s for s in selectors.split(", ")) + " {" + declarations + "}"
        for selectors, declarations in _RULES
    )


CSS = stylesheet()
