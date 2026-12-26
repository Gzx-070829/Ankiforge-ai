"""A read-only field comparison. Text inherits the draft's math allowlist."""
from __future__ import annotations

from .ui_locale import ui
from html import escape

from aqt.qt import QDialog, Qt, QVBoxLayout

from .text_changes import highlight as _highlight
from .learning_theme import dark_mode, qt_style
from .learning_widgets import button, label, row
from .studio import watch
from .studio_reading import PracticeView


_STYLE = """
<style>
.variation-diff {padding:10px 1px}
.variation-diff section {border-top:1px solid var(--af-border);padding:20px 0 26px;
  display:grid;grid-template-columns:repeat(auto-fit,minmax(min(268px,100%),1fr));gap:22px}
.variation-diff article {min-width:0;white-space:pre-wrap;font:17px/1.65 var(--af-font);
  overflow-wrap:anywhere;text-wrap:pretty;color:var(--af-text)}
.variation-diff header {font-weight:600;margin-bottom:8px;color:var(--af-good)}
.variation-diff article:first-child header {color:var(--af-muted)}
.variation-diff mark {background-color:var(--af-good-bg);color:var(--af-good)}
.variation-diff article:first-child mark {background-color:var(--af-soft);color:var(--af-accent)}
.variation-diff mjx-container {max-width:100%;overflow:auto;padding:5px 0}
.variation-diff code {font:inherit}
.variation-diff details {padding-top:12px;font-size:15px;color:var(--af-muted)}
.variation-diff summary {cursor:pointer}
.variation-diff pre {white-space:pre-wrap;overflow-wrap:anywhere}
</style>
"""


def _compare(versions, fields):
    parts = [_STYLE, '<div class="variation-diff">']
    for title, values in fields:
        parts.append("<section>")
        if len(versions) != len(values):
            raise ValueError("A comparison needs one value for each version")
        for i, (name, value) in enumerate(zip(versions, values)):
            base = values[0] if i else values[-1]
            body = _highlight(value, base) if value else ui("（空）", "(empty)")
            head = escape(name) + (" · " + escape(title) if title else "")
            if r"\(" in value or r"\[" in value:
                summary = ui("原字段", "Original field")
                body += (f'<details class="tex2jax_ignore"><summary>{summary}</summary>'
                         f'<pre>{escape(value)}</pre></details>')
            parts.append(f"<article><header><code>{head}</code></header>{body}</article>")
        parts.append("</section>")
    return "".join(parts) + "</div>"


class ComparisonDialog(QDialog):
    def __init__(self, parent, title, versions, fields, *, summary="", warning="", confirm=""):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle(title)
        self.resize(min(parent.width(), 1020 if len(versions) > 2 else 880), min(parent.height(), 590))
        box = QVBoxLayout(self)
        box.setContentsMargins(24, 20, 24, 20)
        box.setSpacing(14)
        box.addWidget(label(title, "title"))
        if warning:
            box.addWidget(label(warning, "warning"))
        if summary:
            box.addWidget(label(summary, "lead"))
        self.preview = PracticeView(self)
        self.finished.connect(lambda *_: self.preview.dispose())
        box.addWidget(self.preview, 1)
        problem = label("", "warning")
        problem.hide()
        self.preview.failed.connect(problem.setText)
        self.preview.failed.connect(lambda *_: problem.show())
        box.addWidget(problem)
        self.apply = button(confirm or ui("关闭", "Close"), self.accept if confirm else self.reject, "ink")
        if confirm:
            self.apply.setEnabled(False)
            self.preview.loaded.connect(lambda: self.apply.setEnabled(True))
            box.addLayout(row(button(ui("保留原题", "Keep original"), self.reject, "quiet"), None, self.apply))
        else:
            box.addLayout(row(None, self.apply))
        self.setStyleSheet(qt_style(dark_mode()))
        watch(self, self._theme)
        self.preview._render(_compare(versions, fields))

    def _theme(self, dark):
        self.setStyleSheet(qt_style(dark))
        self.preview.set_dark(dark)
