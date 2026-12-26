"""Resolve only the contested field. Other learner changes are kept by rebase."""
from __future__ import annotations

from .ui_locale import ui
from aqt.qt import QHBoxLayout, QPlainTextEdit, Qt, QVBoxLayout, QWidget
from PyQt6.QtGui import QColor, QTextCursor
from PyQt6.QtWidgets import QBoxLayout, QTextEdit

from ..agent.collection import digest
from ..agent.edits import media_value
from .learning_theme import colors, dark_mode
from .learning_widgets import button, label, row
from .review_content import field_label, text_value
from .review_editor import Picture
from .studio_edit import display_picture, pictures
from .text_changes import spans


def _mark(editor, content, other, local):
    editor.setPlainText(content)
    palette = colors(dark_mode())
    highlights, offset = [], 0
    for value, changed in spans(content, other):
        # QTextCursor addresses UTF-16 code units, not code points.
        end = offset + len(value.encode("utf-16-le", "surrogatepass")) // 2
        if changed and end > offset and end < editor.document().characterCount():
            style = QTextEdit.ExtraSelection()
            style.cursor = editor.textCursor()
            style.cursor.setPosition(offset)
            style.cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
            style.format.setBackground(QColor(palette["soft" if local else "good-bg"]))
            style.format.setForeground(QColor(palette["accent" if local else "good"]))
            highlights.append(style)
        offset = end
    editor.setExtraSelections(highlights)


def install(d, layout):
    d.conflict = QWidget()
    box = QVBoxLayout(d.conflict)
    box.setContentsMargins(0, 8, 0, 0)
    box.setSpacing(14)
    d.conflict_title = label("", "section")
    d.remaining = label("", "muted", wrap=False)
    box.addLayout(row((d.conflict_title, 1), d.remaining))
    d.context = label("", "lead")
    d.conflict_large = button(ui("完整对照", "Full comparison"), lambda: _expand(d), "ghost")
    box.addLayout(row((d.context, 1), d.conflict_large))
    d.conflict_choices = []
    d.conflict_plain = QWidget()
    d.conflict_rows = QHBoxLayout(d.conflict_plain)
    d.conflict_rows.setContentsMargins(0, 0, 0, 0)
    d.conflict_words = None
    actions = QHBoxLayout()
    d.conflict_rows.setSpacing(20)
    for local, title in ((True, ui("我的手改", "My edits")), (False, ui("收到的新版", "New version"))):
        side = QVBoxLayout()
        side.setSpacing(8)
        side.addWidget(label(title, "heading"))
        text = QPlainTextEdit()
        text.setReadOnly(True)
        text.setProperty("af", "compare")
        text.setAccessibleName(title + ui(" · 内容", " · Content"))
        text.setTabChangesFocus(True)
        text.setMinimumHeight(54)
        photo = Picture(lambda _: None)
        photo.setAccessibleName(title + ui(" · 图片和区域", " · Images and regions"))
        accept = button(ui("保留我的修改", "Keep my edits") if local else ui("采用新版", "Use new version"),
                        lambda local=local: d._choose(local), "ink" if local else "")
        side.addWidget(photo, 2)
        side.addWidget(text, 1)
        actions.addWidget(accept, 1)
        d.conflict_choices.append((text, photo, accept))
        d.conflict_rows.addLayout(side, 1)
    box.addWidget(d.conflict_plain, 1)
    box.addLayout(actions)
    layout.addWidget(d.conflict, 1)
    d.conflict.hide()


def arrange(d, available):
    narrow = available < 620
    d.conflict_rows.setDirection(QBoxLayout.Direction.TopToBottom if narrow else QBoxLayout.Direction.LeftToRight)
    d.conflict_rows.setSpacing(12 if narrow else 22)
    d.conflict.layout().setSpacing(6 if narrow else 14)


def show(d, index, op):
    item = d.items[index]
    key = op["field"]
    what = ui("图片和来源", "Images and sources") if key == "media" else field_label(key)
    d.conflict_title.setText(ui(f"第 {index + 1} 条 · 核对{what}", f"Note {index + 1} · Check {what}"))
    d.remaining.setText(ui(f"待选 {len(d._conflicts)} 处", f"{len(d._conflicts)} to resolve") if len(d._conflicts) > 1 else "")
    pending = {c["field"] for c in d._conflicts if c["id"] == op["id"]}
    context = next((" ".join(item[f].split()) for f in ("front", "back", "extra")
                    if f not in pending and item.get(f)), "")
    d.context.setText(context[:68] + ("…" if len(context) > 68 else ""))
    d.context.setVisible(bool(context) and d.height() >= 630)
    remote = (media_value(item, evidence="evidence" in op["value"])
              if key == "media" else item.get(key))
    pair = (op["value"], remote)
    # Identical labels may refer to different versions, pages or image regions.
    details = text_value(key, pair[0]) == text_value(key, pair[1])
    values = [text_value(key, x, technical=details) for x in pair]
    if key == "media":
        values = _media_differences(pair)
    d.conflict_images = []
    if len(d.conflict_choices) != len(pair):
        raise ValueError("A conflict needs one view for each version")
    for i, ((text, photo, _), value) in enumerate(zip(d.conflict_choices, pair)):
        data = value if key == "media" else dict(png=value) if key == "png" else {}
        display_picture(photo, data)
        d.conflict_images.append((ui("我的手改", "My edits") if i == 0 else ui("新版", "New version"), data))
        text.setVisible(bool(values[i]))
        _mark(text, values[i], values[1-i], i == 0)
    photo = any(data.get("png") for _, data in d.conflict_images)
    d.conflict_large.setText(ui("放大原图", "Enlarge image") if photo else
                             ui("含原稿对照", "Include original") if "original" in op else ui("完整对照", "Full comparison"))
    # Keep both alternatives readable while a formula is being typeset.
    # Plain text never needs a WebEngine round trip.
    d.conflict_formula = None
    if d.conflict_words:
        d.conflict_words.hide()
    d.conflict_plain.show()
    if key in ("front", "back", "extra") and any(r"\(" in v or r"\[" in v for v in values):
        d.conflict_formula = op
        _wording(d, values)


def _media_differences(pair):
    fields = [k for k in ("caption", "occlusions", "evidence") if pair[0].get(k) != pair[1].get(k)]
    def description(index):
        lines = []
        for k in fields:
            value = pair[index].get(k)
            other = pair[1-index].get(k)
            if k == "evidence" and value and other:
                changed = [v for i, v in enumerate(value) if i >= len(other) or v != other[i]]
                value = changed or value
            technical = text_value(k, value) == text_value(k, other)
            lines.append(text_value(k, value, technical=technical))
        return "\n".join(lines)
    return [description(0), description(1)]


def _wording(d, values):
    from .studio_reading import PracticeView
    from .variation_compare import _compare
    if d.conflict_words is None:
        view = d.conflict_words = PracticeView(d.conflict)
        view.hide()
        box = d.conflict.layout()
        box.insertWidget(box.count() - 1, view, 1)
        def typeset():
            # Never replace a later field with a stale render.
            if d._conflicts and d._conflicts[0] is d.conflict_formula:
                d.conflict_plain.hide()
                view.show()
        view.loaded.connect(typeset)
        d.finished.connect(lambda *_: view.dispose())
    else:
        d.conflict_words.set_dark(dark_mode())
    d.conflict_words._render(_compare([ui("我的手改", "My edits"), ui("收到的新版", "New version")], [("", values)]))


def _expand(d):
    from .variation_compare import ComparisonDialog
    if not d._conflicts:
        return
    if any(data.get("png") for _, data in d.conflict_images):
        pictures(d, d.conflict_images)
        return
    op = d._conflicts[0]
    names = [ui("我的手改", "My edits"), ui("新版", "New version")]
    values = [text.toPlainText() for text, _, _ in d.conflict_choices]
    original = op.get("original")
    if isinstance(original, str) and digest(original) == op["base"]:
        names.insert(0, ui("共同原稿", "Common original"))
        values.insert(0, original)
    d.comparison = ComparisonDialog(d, d.conflict_title.text(), names, [(field_label(op["field"]), values)])
    d.comparison.open()
