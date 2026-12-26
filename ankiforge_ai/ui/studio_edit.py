"""One toolbar for the review, original template and learner's working copy."""
from __future__ import annotations

from .ui_locale import ui
from aqt.qt import (
    QCheckBox, QComboBox, QDialog, QHBoxLayout, QPlainTextEdit, QScrollArea,
    QTimer, Qt, QVBoxLayout, QWidget,
)

from .batch_logic import revision
from .learning_theme import dark_mode, qt_style
from .learning_widgets import button, label, row
from .reading import frame
from .review_content import field_label
from .review_editor import Media, Picture, Sources
from .studio import watch

_TEXT = ("front", "back", "extra")


class Pictures(QDialog):
    """Zoom each original without altering a citation, mask or active crop."""

    def __init__(self, d, versions):
        super().__init__(d)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle(ui("核对图片", "Check image"))
        self.resize(min(d.width(), 1080), min(d.height(), 780))
        self.versions = [(name, data) for name, data in versions if data.get("png")]
        self.pick = QComboBox()
        self.pick.setAccessibleName(ui("图片版本", "Image version"))
        self.pick.addItems([name for name, _ in self.versions])
        self.pick.currentIndexChanged.connect(self._load)
        self.zoom = button(ui("原始尺寸", "Actual size"), self._size, "quiet")
        self.zoom.setCheckable(True)
        self.area = QScrollArea()
        self.pic = Picture(lambda _: None)
        self.pic.setAccessibleName(ui("原图及标记", "Image and markers"))
        self.area.setWidget(self.pic)
        box = QVBoxLayout(self)
        box.setContentsMargins(18, 16, 18, 16)
        box.addLayout(row(self.pick, self.zoom, None, button(ui("关闭", "Close"), self.reject, "quiet")))
        box.addWidget(self.area, 1)
        self.setStyleSheet(qt_style(dark_mode()))
        watch(self, lambda dark: self.setStyleSheet(qt_style(dark)))
        self._load()

    def _load(self):
        _, data = self.versions[self.pick.currentIndex()]
        display_picture(self.pic, data)
        self._size()

    def _size(self):
        zoom = self.zoom.isChecked()
        self.zoom.setText(ui("适合窗口", "Fit to window") if zoom else ui("原始尺寸", "Actual size"))
        self.area.setWidgetResizable(not zoom)
        if zoom:
            self.pic.resize(self.pic.photo.size())
            QTimer.singleShot(0, self._locate)
        else:
            self.pic.setMinimumSize(1, 1)

    def _locate(self):
        if not self.zoom.isChecked() or not self.pic.boxes:
            return
        box = self.pic.boxes[0]
        for bar, axis, length, dim in (
            (self.area.horizontalScrollBar(), "x", "w", self.pic.width()),
            (self.area.verticalScrollBar(), "y", "h", self.pic.height())
        ):
            bar.setValue(round((box[axis] + box[length] / 2) * dim / 1000 - bar.pageStep() / 2))


def display_picture(photo, data):
    boxes = data.get("occlusions") or []
    refs = [r["roi"] for r in data.get("evidence") or [] if r.get("roi")]
    photo.display(data.get("png"), boxes or refs, False, evidence=not boxes)
    photo.setMinimumHeight(62)


def pictures(d, versions):
    if any(data.get("png") for _, data in versions):
        d.picture_view = Pictures(d, versions)
        d.picture_view.open()


class Field(QPlainTextEdit):
    """Grow for real content, with an upper bound for very long answers."""

    def __init__(self, d, key):
        super().__init__()
        self.setProperty("af", "wording")
        self.setAccessibleName(field_label(key))
        self.setTabChangesFocus(True)
        self.setPlaceholderText(ui("写下自己的补充", "Add your own notes") if key == "extra" else "")
        self.setMinimumHeight(72)
        self.textChanged.connect(lambda: d._edit(key, self.toPlainText()))
        self.pending = QTimer(self)
        self.pending.setSingleShot(True)
        self.pending.timeout.connect(self._fit)
        self.document().documentLayout().documentSizeChanged.connect(lambda *_: self.pending.start(10))

    def _fit(self):
        lines = max(2, int(self.document().size().height()))
        wanted = 28 + self.fontMetrics().lineSpacing() * min(12, lines)
        if self.height() != wanted or self.maximumHeight() != wanted:
            self.setFixedHeight(wanted)

    def showEvent(self, event):
        super().showEvent(event)
        self.pending.start(0)


def _switch(d, index, actual=False):
    if index == 0 and not d.tabs.isTabEnabled(0):
        return
    d.actual.setChecked(actual)
    d.tabs.setCurrentIndex(index)
    if index == 0:
        d._reveal()
    d._sync()


def install(d, layout):
    d.picker = QComboBox()
    d.picker.setAccessibleName(ui("选择要查看或编辑的笔记", "Choose a note to inspect or edit"))
    d.picker.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    d.picker.currentIndexChanged.connect(d._show_item)
    layout.insertWidget(0, d.picker)
    d.selected = QCheckBox(ui("保留此条", "Keep this note"))
    d.selected.toggled.connect(lambda value: d._edit("selected", value))
    d.info.addWidget(d.selected)

    d.switcher = frame("modes")
    line = QHBoxLayout(d.switcher)
    line.setContentsMargins(3, 3, 3, 3)
    line.setSpacing(1)
    d.digest = button(ui("问答", "Question and answer"), lambda: _switch(d, 0), "mode")
    d.edit_note = button(ui("编辑", "Edit"), lambda: _switch(d, 1), "mode")
    d.actual = button(ui("实际卡面", "Card preview"), lambda: _switch(d, 0, d.actual.isChecked()), "mode")
    d.actual.setToolTip(ui("按目标模板查看 Anki 正反面", "Preview both sides with the target Anki template"))
    for control in (d.digest, d.edit_note, d.actual):
        control.setCheckable(True)
        line.addWidget(control)
    d.info.setSpacing(4)
    d.info.addWidget(d.switcher)
    d.info.addStretch()
    d.compare = button(ui("对照", "Compare"), lambda: compare(d), "ghost")
    d.compare.setToolTip(ui("对照改动的完整字段", "Compare changed fields in full"))
    d.jump = button(ui("定位答案", "Find answer"), d._jump_answer, "quiet")
    d.jump.setToolTip(ui("跳到卡片背面，多张卡时依次查看   Alt+A", "Jump to the back or cycle through cards   Alt+A"))
    d.proof = button(ui("依据", "Evidence"), d._jump_evidence, "quiet")
    d.proof.setShortcut("Alt+E")
    d.proof.setToolTip(ui("查看依据与完整原图   Alt+E", "View evidence and full image   Alt+E"))
    for control in (d.compare, d.jump, d.proof):
        d.info.addWidget(control)

    panel = QWidget()
    column = QVBoxLayout(panel)
    column.setContentsMargins(0, 0, 0, 0)
    column.setSpacing(0)
    d.scroll = QScrollArea()
    d.scroll.setWidgetResizable(True)
    d.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    content = QWidget()
    content.setProperty("af", "surface")
    form = QVBoxLayout(content)
    form.setContentsMargins(2, 7, 12, 14)
    form.setSpacing(9)
    d.source = label("", "warning")
    form.addWidget(d.source)
    d.locate = button(ui("在 Anki 中核对这条笔记", "Check this note in Anki"), d._locate)
    form.addWidget(d.locate)
    d.reverse = QCheckBox(ui("生成反向卡", "Create reverse card"))
    d.reverse.toggled.connect(lambda value: d._edit("reverse", value))
    d.fields = {}
    d.open_picture = button(ui("放大原图", "Enlarge image"), lambda: pictures(
        d, [(ui("当前图片", "Current image"), d.items[d.picker.currentIndex()])]), "quiet")
    for key, name in (("front", ui("题面", "Prompt")), ("back", ui("答案", "Answer")), ("extra", ui("补充说明", "Extra"))):
        field = Field(d, key)
        head = label(name, "lead")
        if key == "front":
            form.addLayout(row((head, 1), d.reverse))
        else:
            form.addSpacing(4)
            form.addWidget(head)
        form.addWidget(field)
        d.fields[key] = field
    d.media = Media(d._edit, d.error)
    d.media.cut_action = d.cut_picture
    d.image_line = label(ui("图片", "Image"), "lead")
    d.original_image = button(ui("本机原证据", "Local original"), d.local_original, "quiet")
    d.original_image.hide()
    form.addLayout(row((d.image_line, 1), d.original_image, d.open_picture))
    form.addWidget(d.media)
    form.addSpacing(8)
    form.addWidget(label(ui("来源", "Source"), "lead"))
    d.sources = Sources(d._edit)
    form.addWidget(d.sources)
    d.scope_checks = button(ui("本地检查详情", "Local checks"), lambda: d.assessment.setVisible(d.scope_checks.isChecked()), "quiet")
    d.scope_checks.setCheckable(True)
    form.addWidget(d.scope_checks)
    d.assessment = label()
    d.assessment.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    form.addWidget(d.assessment)
    form.addStretch()
    d.scroll.setWidget(content)
    column.addWidget(d.scroll)
    d.tabs.addTab(panel, ui("编辑与来源", "Edit and source"))
    d.tabs.tabBar().hide()



def sync(d, item, dirty):
    detail = not d.detail.isHidden() and d.mode != "trial" and not d._conflicts
    preview = d.tabs.currentIndex() == 0 and detail
    d.tabs.tabBar().hide()
    d.switcher.setVisible(detail)
    d.digest.setVisible(d.tabs.isTabVisible(0))
    d.digest.setChecked(preview and not d.actual.isChecked())
    d.digest.setEnabled(not dirty)
    d.edit_note.setVisible(d.tabs.isTabVisible(1))
    d.edit_note.setText(ui("编辑", "Edit") if d.draft else ui("详情", "Details"))
    d.edit_note.setChecked(d.tabs.currentIndex() == 1)
    d.actual.setVisible(d.tabs.isTabVisible(0))
    d.actual.setEnabled(d._ready and not d._busy and not dirty)
    if d.tabs.currentIndex() == 1:
        d.actual.setChecked(False)
    d.jump.setVisible(preview and not dirty)
    d.jump.setEnabled(d._ready and not d._busy)
    caption = ui("答案", "Answer") if d.width() < 550 else ui("定位答案", "Find answer")
    if d.jump.text() != caption or d.jump.shortcut().isEmpty():
        d.jump.setText(caption)
        d.jump.setShortcut("Alt+A")
    d.proof.setVisible(bool(preview and not dirty and (item.get("evidence") or item.get("quote") or item.get("png"))))
    d.proof.setEnabled(bool(d._ready and not d._busy))
    d.open_picture.setVisible(bool(item.get("png")))
    d.original_image.setVisible(bool(item.get("_cut_from") and not item.get("_cut_reference") and d.owner))
    d.open_picture.setText(ui("放大题图", "Enlarge crop") if item.get("_cut_from")
                           else ui("放大原图", "Enlarge image"))
    d.image_line.setVisible(bool(item.get("png") or (d.draft and not d.task.get("feedback"))))
    if item and detail:
        published = d.task["items"][d.picker.currentIndex()]
        changed = any(published.get(k) != item.get(k) for k in _TEXT + ("png",))
        earlier = d._delta.get(item["id"], {}).get("changes", []) or item.get("diff") or []
        available = changed or any(x["field"] in _TEXT + ("png",) for x in earlier)
    else:
        available = False
    d.compare.setVisible(available)
    d.compare.setEnabled(not d._busy)
    d.scope_checks.setVisible(bool(not dirty and d.assessment.text()))
    d.assessment.setVisible(not dirty and d.scope_checks.isChecked())
    return preview


def compare(d):
    from .variation_compare import ComparisonDialog
    idx = d.picker.currentIndex()
    if idx < 0 or d._conflicts or d.mode == "trial":
        return
    item = d.items[idx]
    current = d.task["items"][idx]
    target = current.get("edit_target", {})
    changes = d._delta.get(item["id"], {}).get("changes", [])
    versions = []
    if target.get("before"):
        versions.append((ui("原笔记", "Original note"), dict(target["before"], png=target.get("old_image"))))
    elif changes:
        versions.append((ui("上一版", "Previous version"), current | {x["field"]: x["before"] for x in changes}))
    versions.append((ui("当前稿", "Current draft"), current))
    if any(c["field"] in _TEXT + ("png",) for c in revision([current], item).get("changes", [])):
        versions.append((ui("我的修改", "My edits"), item))
    fields = []
    for k in _TEXT:
        values = tuple(data.get(k) or "" for _, data in versions)
        if len(set(values)) > 1:
            fields.append((field_label(k), values))
    photos = len({data.get("png") for _, data in versions}) > 1
    if not fields:
        pictures(d, versions)
        return
    d.comparison = ComparisonDialog(d, ui(f"第 {idx+1} 条 · 核对改动", f"Note {idx + 1} · Review changes"), [s for s, _ in versions], fields)
    if photos:
        d.comparison.layout().insertWidget(1, button(ui("对照原图", "Compare images"), lambda: pictures(d.comparison, versions), "ghost"))
    d.comparison.open()
