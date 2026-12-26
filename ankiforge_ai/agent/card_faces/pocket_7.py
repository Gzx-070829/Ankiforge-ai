"""Pocket 7. Keep time selectors available without the desktop add-on or a script."""
from . import pocket_6 as prior
from .pocket_6 import FIELDS, QUESTION, ANSWER, prompt_block, answer_block

NAME = "AnkiForge 随身卡 7"


def window_css(sheet):
    return """
/* Keep all three native time disclosures in document order. The browser
   still owns open/close, keyboard navigation and mutually exclusive names.
   Older engines keep the vertical controls. Do not resize the plotted data. */
@supports selector(details::details-content) {
  .afs-sheet .af-guide:not(.af-bitmap) .af-windows {
    display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:5px;
  }
  .afs-sheet .af-guide:not(.af-bitmap) .af-window {display:contents}
  .afs-sheet .af-guide:not(.af-bitmap) .af-window > summary {
    grid-row:1;line-height:1.45;font-size:16px;padding:8px 0;min-height:44px;
    background:transparent;border-radius:0;border-bottom:2px solid var(--af-rule);
    text-align:center;cursor:pointer;
  }
  .afs-sheet .af-guide:not(.af-bitmap) .af-window[open] > summary {
    font-weight:600;border-color:currentColor;background:var(--af-tint);
  }
  .afs-sheet .af-guide:not(.af-bitmap) .af-window summary::after {content:none}
  .afs-sheet .af-guide:not(.af-bitmap) .af-window::details-content {
    grid-row:2;grid-column:1/-1;min-width:0;
  }
  .afs-sheet .af-guide:not(.af-bitmap) .af-window:not([open])::details-content {display:none}
  .afs-sheet .af-guide .af-window:has(.af-reading) .af-ms {display:none}
  .afs-sheet .af-guide .af-window[open]:has(.af-reading)::details-content {
    display:flex;flex-wrap:wrap;align-items:baseline;justify-content:center;column-gap:14px;
  }
  .afs-sheet .af-guide .af-window[open] .af-reading {margin:0}
  .afs-sheet .af-guide .af-window[open] .af-unit {flex-basis:100%}
}
""".replace(".afs-sheet", sheet)


def stylesheet(prefix=""):
    return prior.stylesheet(prefix) + window_css(prefix + ".afs-sheet")


CSS = stylesheet()
