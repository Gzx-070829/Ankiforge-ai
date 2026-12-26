"""Pocket 8. A passive reading layout with optional one-flip range memory."""
from __future__ import annotations

import re

from . import pocket_7 as prior
from .pocket_7 import FIELDS, prompt_block


NAME = "AnkiForge 随身卡 8"

# Confined to one reviewer and the existing, opaque disclosure group. No
# interpolated fields, bridge, content copies or control of Anki's gestures.
# sessionStorage covers a new document in the same tab. When unavailable
# the in-memory value works if the reviewer replaces only the card body.
SCRIPT = """<script>(function () {
  var sheets = document.querySelectorAll('.af-pocket8');
  if (sheets.length !== 1 || sheets[0].closest('.af-studio-face')) return;
  var sheet = sheets[0], panels = sheet.querySelectorAll('.af-window');
  if (panels.length !== 3) return;
  var group = panels[0].getAttribute('name'), key = 'ankiforge.pocket8.range';
  if (!/^af-range-[0-9a-f]{16}$/.test(group)) return;
  function save(value) {
    document[key] = value;
    try {
      if (value) sessionStorage.setItem(key, value);
      else sessionStorage.removeItem(key);
    } catch (ignore) {}
  }
  if (sheet.classList.contains('afs-answer')) {
    var value = document[key];
    try { value = value || sessionStorage.getItem(key); } catch (ignore) {}
    save('');
    panels.forEach(function (panel, i) {
      if (value !== group + i) return;
      sheet.querySelector('.afs-recall').open = true;
      panel.open = true;
    });
    return;
  }
  save('');
  panels.forEach(function (panel, i) {
    panel.addEventListener('toggle', function () {
      if (!sheet.isConnected) return;
      if (panel.open) {
        panels.forEach(function (other) { if (other !== panel) other.open = false; });
        save(group + i);
      } else if (document[key] === group + i) save('');
    });
  });
})();</script>"""


def _face(markup):
    # Keep Front as the only card generation requirement. Text-only cards
    # and pictures with no guide don't need any script at all.
    return (markup.replace('class="afs-sheet ', 'class="afs-sheet af-pocket8 ', 1)
            + "{{#Front}}{{#Guide}}" + SCRIPT + "{{/Guide}}{{/Front}}")


QUESTION = _face(prior.QUESTION)
ANSWER = _face(prior.ANSWER)

_PAIR = re.compile(r"\\\(\(-?\d+, *-?\d+\)(?:\\to|→) *-?\d+\\\)")
_SUM = re.compile(r"\\\[-?\d+(?:[+-]\d+)+=-?\d+\\\]")
_CHECK = re.compile(r"(?i)^\s*(?:自查|核对要点|self[- ]check\b|check (?:both|your|whether)\b)")


def answer_block(html, text):
    """Separate whole term expressions without parsing, grading or rewriting numbers."""
    lines = text.split("\n")
    if len(lines) < 2 or any(line.count(r"\(") != line.count(r"\)")
                              or line.count(r"\[") != line.count(r"\]") for line in lines):
        return html
    # Leave ordinary prose intact. No length-based hiding of hand-edited lines.
    pairs, _, _ = lines[1].partition(r"\[")
    if (_SUM.match(lines[1], len(pairs)) and len(_PAIR.findall(pairs)) >= 2
            and not _PAIR.sub("", pairs).strip()):
        body = prior.answer_block(html, text)
        # The previous face already keeps this complete second line above the fold.
        if pairs in body.partition("<details")[0]:
            units = _PAIR.sub(lambda m: '<span class="af-pair">' + m[0] + '</span>', pairs)
            return body.replace(pairs, '<span class="af-pairs">' + units + '</span>', 1)
    cut = next((i for i, line in enumerate(lines) if i and _CHECK.match(line)), None)
    if cut:
        if cut == 1:
            return prior.answer_block(html, text)
        # A self-check label is a reliable boundary. Never fold a second line
        # of evidence because the whole answer exceeds a character threshold.
        body = html.removesuffix("</div>").split("<br>")
        if len(body) == len(lines):
            title = "Self-check" if lines[cut].lstrip().isascii() else "自查要点"
            return (body[0] + '<br><span class="afs-check">' + "<br>".join(body[1:cut]) +
                    f'</span><details class="af-follow"><summary>{title}</summary>' +
                    "<br>".join(body[cut:]) + "</details></div>")
    # Preserve line breaks and all prose, but distinguish supporting lines
    # from a short answer. No hidden content without an explicit boundary.
    first, br, rest = html.partition("<br>")
    if br and len(lines[0]) <= 50 and len(lines) <= 3:
        return first + br + '<span class="afs-check">' + rest[:-6] + '</span></div>'
    return html


_RULES = (
    # Stay in document flow above the native answer and grading area. Safe
    # insets collapse to zero in an already-inset web view or desktop preview.
    (".afs-sheet.af-pocket8",
     "padding:max(10px,env(safe-area-inset-top,0px)) max(2%,env(safe-area-inset-right,0px)) "
     "max(18px,env(safe-area-inset-bottom,0px)) max(2%,env(safe-area-inset-left,0px)); "
     "font-size:1.125rem; line-height:1.6; max-width:40rem; margin-inline:auto"),
    (".afs-sheet.af-pocket8:not(.af-page) .afs-label", "display:none"),
    (".af-pocket8:not(.af-page) .afs-line > details", "max-width:100%; min-width:0"),
    (".af-pocket8:not(.af-page) .afs-line:not(:has(.afs-zoom[open])) > .af-guide:not(:has(.af-window[open]))",
     "display:contents"),
    (".af-pocket8:not(.af-page) .afs-line:has(> .af-guide) > .afs-zoom:not([open])", "order:2"),
    (".af-pocket8:not(.af-page) .af-guide .af-times", "order:1; flex:1 1 auto; font-size:1rem"),
    (".af-pocket8:not(.af-page) .af-guide .af-windows", "order:3; width:100%; min-width:0; margin:0"),
    (".af-pocket8:not(.af-page) .af-guide .af-data", "order:4; width:100%; min-width:0"),
    (".af-pocket8.afs-answer:not(.af-page):has(.af-window[open])", "display:flex; flex-direction:column"),
    (".af-pocket8:not(.af-page):has(.af-window[open]) .afs-result", "order:-2"),
    (".af-pocket8:not(.af-page):has(.af-window[open]) .afs-recall", "order:-1"),
    (".af-pocket8:not(.af-page) .afs-prompt", "font-size:clamp(1.125rem,4.8vw,1.35rem); "
                                             "font-weight:400; line-height:1.6; margin-top:0; text-wrap:pretty"),
    (".af-pocket8:not(.af-page) .af-front", "font-weight:400; text-wrap:pretty"),
    (".af-pocket8:not(.af-page) .af-request, .af-pocket8:not(.af-page) .af-given, "
     ".af-pocket8:not(.af-page) .af-reminder, .af-pocket8:not(.af-page) .af-series",
     "font-size:1.0625rem; line-height:1.58"),
    (".af-pocket8:not(.af-page) .af-series > span", "flex:1 1 7.5em; max-width:100%; box-sizing:border-box"),
    (".af-pocket8:not(.af-page) .af-request", "padding:9px 10px; border-radius:0; font-weight:400"),
    (".af-pocket8 .af-back > br:has(+ .afs-check)", "display:none"),
    (".af-pocket8 .af-back .af-pairs", "display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,9em),1fr)); "
                                      "gap:0 .6em; margin:4px 0 0; text-align:start"),
    (".af-pocket8 .af-pairs .af-pair", "min-width:0; display:block; font-variant-numeric:tabular-nums"),
    (".af-pocket8 .af-back .af-pair mjx-container:not([display])", "padding-block:.22em"),
    (".af-pocket8:not(.af-page) .afs-key .af-back", "font-weight:500; text-wrap:pretty; line-height:1.52"),
    (".af-pocket8:not(.af-page) .afs-key .af-back:has(br):not(:has(.afs-check))",
     "font-size:1.125rem; color:var(--af-ink); font-weight:400"),
    (".af-pocket8:not(.af-page) .afs-key .af-back .afs-letter", "font-size:1.25rem; line-height:1.56; font-weight:400"),
    (".af-pocket8:not(.af-page) .afs-prompt .afs-passage", "font-size:1.125rem; line-height:1.6"),
    (".af-pocket8:not(.af-page) .afs-more, .af-pocket8:not(.af-page) .afs-recall, "
     ".af-pocket8:not(.af-page) .afs-proof", "margin:7px 0 0; padding:0; font-size:1.0625rem; line-height:1.6"),
    (".af-pocket8:not(.af-page) .afs-proof .af-source > div", "padding:4px 0; background:none; border:0"),
    (".af-pocket8:not(.af-page) .afs-line .af-guide .af-reading", "position:static; font-size:1.0625rem; background:none"),
    (".af-pocket8:not(.af-page) .af-guide .af-key, .af-pocket8:not(.af-page) .af-guide .af-unit", "font-size:1rem"),
    (".af-pocket8:not(.af-page) .af-guide .af-window > summary", "font-size:1rem; min-height:44px"),
    (".af-pocket8:not(.af-page) summary", "font-size:1rem; min-height:44px; min-width:44px; box-sizing:border-box; "
                                          "touch-action:manipulation"),
    (".af-pocket8:not(.af-page) summary:focus-visible", "outline:2px solid currentColor; outline-offset:-2px"),
    (".af-pocket8:not(.af-page) .af-guide .af-pane", "max-width:min(100%,clamp(264px,69vh,440px))"),
    (".af-pocket8:not(.af-page) .afs-key mjx-container[display]", "text-align:start !important"),
)


def stylesheet(prefix=""):
    return prior.stylesheet(prefix) + "\n" + "\n".join(
        ", ".join(prefix + s for s in selectors.split(", ")) + " {" + declarations + "}"
        for selectors, declarations in _RULES)


CSS = stylesheet()
