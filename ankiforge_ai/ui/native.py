"""Optional presentation on Anki's existing deck browser and study cards."""
from __future__ import annotations

import base64
from functools import lru_cache
from html import escape
import json
import re

from .native_face import FACE_CSS, FACE_INIT


def options():
    from .studio_appearance import native_options
    return native_options()


@lru_cache(maxsize=3)
def _banner(name):
    from aqt.qt import QByteArray, QBuffer, QIODevice, QImage, Qt
    from .studio_appearance import art_bytes
    image = QImage.fromData(art_bytes(name))
    if image.isNull():
        return ""
    if image.width() > 1440:
        image = image.scaledToWidth(1440, Qt.TransformationMode.SmoothTransformation)
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(buffer, "JPEG", 90):
        return ""
    return "url(data:image/jpeg;base64," + base64.b64encode(bytes(data)).decode("ascii") + ")"


_DECK = """
@supports selector(center:has(> table)) {
body:has(#ankiforge-ai-home-entry.af-decks) {
  --afd-bg:#fffefa; --afd-text:#232420; --afd-muted:#656762; --afd-line:#e9e6e0;
  --afd-soft:#f6f5f1; --afd-hover:#f9eee6; --afd-accent:#a04121; --afd-good:#136258;
  background:var(--afd-bg); color:var(--afd-text);
}
body:has(#ankiforge-ai-home-entry.af-dark) {
  --afd-bg:#16191e; --afd-text:#f4f2eb; --afd-muted:#c0c4cc; --afd-line:#30343b;
  --afd-soft:#1d2229; --afd-hover:#332923; --afd-accent:#ffbc90; --afd-good:#8edace;
}
center:has(> #ankiforge-ai-home-entry.af-decks) {
  display:flex; flex-direction:column; align-items:center; margin:18px auto 24px;
  width:min(95%,990px); font-family:'Segoe UI','Microsoft YaHei',sans-serif;
}
.af-decks { order:-1; box-sizing:border-box; width:100%; text-align:start; margin-bottom:20px }
.af-decks .af-cover {
  box-sizing:border-box; border-radius:16px; padding:clamp(20px,3vw,40px) clamp(22px,4vw,48px);
  display:flex; flex-direction:column; align-items:start; justify-content:center; gap:16px;
  aspect-ratio:4.5; background:#ece0c9 var(--afd-art) center / cover; color:#242821;
}
.af-decks .af-cover.moon { background-color:#142339; color:#f8f5eb }
.af-decks .af-cover.planet { background-color:#f6b291; color:#49281b }
.af-decks strong { font:700 clamp(28px,4vw,42px)/1.25 'Noto Serif SC','Songti SC','STZhongsong','SimSun',serif }
.af-decks a { color:inherit; text-decoration:none; font:600 15px/1.5 system-ui,'Microsoft YaHei',sans-serif }
.af-decks a:hover { text-decoration:underline }
.af-decks a:focus-visible { outline:3px solid currentColor; outline-offset:4px }
.af-decks .af-go { display:inline-block; padding:9px 18px; background:#252820; color:#fffefa; border-radius:10px }
.af-decks .af-go:hover { background:#3d4037 }
.af-decks .moon .af-go { background:#ffdbb6; color:#232420 }
.af-decks .af-cover.none { aspect-ratio:auto; background:none; color:inherit; padding:6px 0 }
.af-decks .af-cover.none strong { font-size:28px }
.af-decks .af-cover > div {display:flex;align-items:center;flex-wrap:wrap;gap:8px 22px}
.af-decks .af-go {display:inline-flex;align-items:center;gap:10px;max-width:100%;box-sizing:border-box}
.af-decks .af-go span {max-width:min(15em,45vw);white-space:nowrap;text-overflow:ellipsis;overflow:hidden}
.af-decks .af-workbench {font-size:15px}
center:has(> .af-decks) > table {
  width:100%; table-layout:auto; border-collapse:collapse; border:0; box-shadow:none; background:transparent;
}
center:has(> .af-decks) > table > tbody > tr > th {
  color:var(--afd-muted); font-size:14px; font-weight:400; padding:10px 6px; white-space:nowrap;
}
center:has(> .af-decks) > table > tbody > tr > th:first-child { font-size:20px; font-weight:600; color:var(--afd-text) }
center:has(> .af-decks) > table > tbody > tr.deck > td {
  padding:14px 6px; border:0; border-bottom:1px solid var(--afd-line); font-size:17px;
  color:var(--afd-text); font-variant-numeric:tabular-nums; vertical-align:middle;
}
center:has(> .af-decks) > table > tbody > tr.deck > td[align=end] { width:8%; font-weight:600 }
center:has(> .af-decks) > table > tbody > tr.deck > td.decktd { white-space:normal; overflow-wrap:anywhere }
center:has(> .af-decks) tr.deck a.deck:not(.filtered) { color:var(--afd-text); font-weight:600 }
center:has(> .af-decks) tr.deck a.collapse { color:var(--afd-muted) }
center:has(> .af-decks) tr.deck a.deck:hover { text-decoration:underline }
center:has(> .af-decks) tr.deck .review-count { color:var(--afd-good) }
center:has(> .af-decks) tr.deck .learn-count { color:var(--afd-accent) }
center:has(> .af-decks) tr.deck.current > td { background:var(--afd-soft) }
center:has(> .af-decks) tr.deck:hover > td { background:var(--afd-hover) }
@media(max-width:620px) {
  center:has(> .af-decks) { margin-top:4px; width:100% }
  .af-decks .af-cover { aspect-ratio:auto; gap:12px; padding:16px; background-position:70% center }
  .af-decks .af-cover:not(.none) { background-image:linear-gradient(90deg,#f8e6c9cc,transparent),var(--afd-art) }
  .af-decks .af-cover.moon { background-image:linear-gradient(90deg,#101827dd,transparent),var(--afd-art) }
  .af-decks .af-go { padding:8px 10px }
  .af-decks .af-cover > div {gap:7px 13px}
  center:has(> .af-decks) > table > tbody > tr.deck > td { padding:12px 3px; font-size:15px }
  center:has(> .af-decks) > table > tbody > tr > th { font-size:13px; padding-inline:3px }
}
}
"""


def deck_header(browser, content, marker, command):
    """Use the exact tree snapshot being rendered, never re-query the collection."""
    data = getattr(browser, "_render_data", None)
    if not data or not hasattr(content, "tree"):
        return ""
    cfg = options()
    if not cfg["decks"]:
        return ""
    name = cfg["hero"]
    try:
        art = _banner(name) if name in ("pine", "moon", "planet") else ""
    except Exception:
        art = ""
    if not art:
        name = "none"
    children = data.tree.children
    due = sum(node.review_count for node in children)
    title = f"{due} 张待复习" if due else "我的牌组"
    did = int(data.current_deck_id)
    goal = "进入当前牌组"
    stack = list(children)
    while stack:
        node = stack.pop()
        if getattr(node, "deck_id", None) == did:
            if getattr(node, "name", ""):
                goal = "进入" + node.name
            break
        stack.extend(getattr(node, "children", ()))
    goal = escape(goal)
    dark = " af-dark" if cfg["dark"] else ""
    css = _DECK
    if art:
        from .studio_appearance import deck_art
        for ident in re.findall(r"<tr class='deck(?: current)?' id='([0-9]+)'", content.tree)[:24]:
            thumb = deck_art(int(ident))
            if thumb:
                src = base64.b64encode(thumb).decode("ascii")
                css += (
                    f'@media(min-width:680px){{center:has(> .af-decks) tr.deck[id="{ident}"] a.deck::before'
                    '{content:"";display:inline-block;vertical-align:middle;margin-inline-end:14px;'
                    'width:72px;height:50px;border-radius:10px;background:center/cover '
                    f'url(data:image/png;base64,{src})}}}}'
                )
    return (
        f'<div class="af-decks{dark}" id="{marker}" style="--afd-art:{art or "none"}">'
        f'<style>{css}</style><div class="af-cover {name}"><strong>{title}</strong><div>'
        f'<a class="af-go" href="#" onclick="return pycmd(\'open:{did}\')" title="{goal}"><span>{goal}</span>→</a>'
        f'<a class="af-workbench" href="#" onclick="return pycmd(\'{command}\')">打开工作台</a>'
        '</div></div></div>'
    )


def _matches(card):
    from ..agent.card_faces import for_model

    model = card.note_type()
    layout = for_model(model) if model else None
    return layout is not None and layout.native_review


_CSS = FACE_CSS + """
body:has(#qa .af-native) { background:#fffefa }
body:has(#qa .af-native.af-dark) { background:#16191e }
"""


def card_html(text, card, kind):
    """Anki injects this into #qa only for a real review of an unmodified face."""
    if kind not in ("reviewQuestion", "reviewAnswer") or "afs-sheet" not in text:
        return text
    try:
        if not _matches(card):
            return text
        cfg = options()
        if not cfg["review"]:
            return text
        dark = " af-dark" if cfg["dark"] else ""
        return (
            '<style id="af-native-style">' + _CSS + '</style>'
            f'<div class="af-native af-studio-face{dark}">{text}</div>'
            f'<script>({FACE_INIT})(document.querySelector("#qa .af-native"))</script>'
        )
    except Exception:
        return text


def refresh():
    """Apply changes without moving to another card or calling reviewer.show()."""
    from aqt import mw
    if mw and mw.col:
        if mw.state == "deckBrowser":
            mw.deckBrowser.refresh()
        elif mw.state == "review" and mw.reviewer.card:
            cfg = options()
            request = getattr(mw.reviewer, "_af_later", None)
            if request and request.current() and not request.busy:
                request.render(cfg["review"])
            if not _matches(mw.reviewer.card):
                return
            mw.reviewer.web.eval("""
              ((enabled,dark,css,init) => {
                const qa = document.querySelector('#qa'), sheet = qa?.querySelector('.afs-sheet');
                if (!sheet) return;
                let root = qa.querySelector('.af-native');
                if (!enabled) {
                  if (!root) return;
                  sheet.afRestore?.();
                  root.replaceWith(...root.childNodes);
                  qa.querySelector('#af-native-style')?.remove();
                  return;
                }
                if (!root) {
                  root = document.createElement('div');
                  root.className = 'af-native af-studio-face';
                  const style = document.createElement('style');
                  style.id = 'af-native-style';
                  style.textContent = css;
                  sheet.before(style,root);
                  root.append(sheet);
                }
                root.classList.toggle('af-dark',dark);
                init(root);
              })(%s,%s,%s,%s)
            """ % (json.dumps(cfg["review"]), json.dumps(cfg["dark"]), json.dumps(_CSS), FACE_INIT))
