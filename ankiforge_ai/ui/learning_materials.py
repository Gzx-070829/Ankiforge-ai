"""Local, temporary page choices and narrowly attached project evidence."""
from __future__ import annotations

from .ui_locale import ui
import base64
from pathlib import Path

from aqt.operations import QueryOp
from aqt.qt import (QDialog, QFileDialog, QLineEdit, QListWidget, QListWidgetItem,
                    QPixmap, QPlainTextEdit, QScrollArea, QTimer, QVBoxLayout, Qt, sip)

from ..document.learning_pdf import MAX_PAGES
from ..document.learning_source import MAX_SECTIONS, SourceError, from_file, inspect_pages, parse_pages
from .course_surface import Picture, prepare
from .learning_widgets import button, label, row, short
from .reading import frame, glyph

_CHECKED = Qt.CheckState.Checked
_NUMBER = Qt.ItemDataRole.UserRole


def _local(dialog, work, done, failed):
    """Only the selected file is read. A closed dialog receives no late updates."""
    def deliver(callback, value):
        if not sip.isdeleted(dialog) and dialog.isVisible():
            callback(value)

    QueryOp(parent=dialog, op=lambda _: work(), success=lambda data: deliver(done, data)
            ).without_collection().failure(lambda exc: deliver(
                failed, str(exc) if isinstance(exc, ValueError) else ui("未能读取文件，请检查原件。", "Could not read file. Check the original.")
            )).run_in_background()


def choose_pages(parent, path):
    """Return native project options, {} for unpaged inputs or None on cancellation."""
    if Path(path).suffix.lower() not in (".pdf", ".pptx"):
        return {}
    dialog = PageSelection(parent, path)
    if dialog.exec() == QDialog.DialogCode.Accepted:
        return dict(pages=dialog.pages, expected_version=dialog.info["version"])
    return None


class PageSelection(QDialog):
    """A range is cheap. Only explicit preview or final import decodes content."""
    def __init__(self, parent, path):
        super().__init__(parent)
        self.path = path
        self.info, self.pages = {}, []
        self._preview = self._pixmap = None
        self._busy = True
        self.setWindowTitle(ui("AnkiForge · 选择课件页", "AnkiForge · Select pages"))
        prepare(self)
        self.resize(920, 630)
        body = QVBoxLayout(self)
        body.setContentsMargins(22, 18, 22, 18)
        body.setSpacing(13)
        self.caption = label(ui("读取页数中…", "Reading page count…"), "muted")
        body.addLayout(row((label(ui("这次学哪几页？", "Which pages would you like to study?"), "title"), 1), (self.caption, 1)))
        self.range = QLineEdit()
        self.range.setPlaceholderText(ui("输入页码，例如 1、3-5", "Enter pages, e.g. 1, 3-5"))
        self.range.setAccessibleName(ui("要导入的页码", "Pages to import"))
        self.range.setEnabled(False)
        self.range.textChanged.connect(self._range)
        self.all = button(ui("全部页", "All pages"), self._all, "ghost")
        self.all.setEnabled(False)
        body.addLayout(row(label(ui("候选页", "Available pages"), wrap=False), (self.range, 1), self.all))
        self.listing = QListWidget()
        self.listing.setProperty("af", "index")
        self.listing.setAccessibleName(ui("取消勾选可排除该页", "Uncheck to exclude a page"))
        self.listing.setMinimumWidth(100)
        self.listing.setMaximumWidth(186)
        self.listing.currentRowChanged.connect(self._current)
        self.listing.itemChanged.connect(self._checked)
        paper = frame("paper")
        inside = QVBoxLayout(paper)
        inside.setContentsMargins(18, 14, 18, 14)
        self.heading = label(ui("页图与正文", "Page image and text"), "heading")
        self.preview = button(ui("预览这一页", "Preview page"), self._read, "ink")
        glyph(self.preview, "book", "ink-text")
        self.preview.setEnabled(False)
        self.zoom = button(ui("放大", "Enlarge"), self._zoom, "ghost")
        self.zoom.hide()
        inside.addLayout(row((self.heading, 1), self.zoom, self.preview))
        self.message = label(ui("只在本机预览所选页。", "Selected pages are previewed locally."), "muted")
        inside.addWidget(self.message)
        self.canvas = QScrollArea()
        self.canvas.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.picture = Picture(self.canvas)
        self.canvas.setWidget(self.picture)
        self.canvas.hide()
        inside.addWidget(self.canvas, 3)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setAccessibleName(ui("可提取的文字", "Extracted text"))
        self.text.setProperty("af", "source")
        self.text.setPlaceholderText(ui("选择一页后点击预览", "Select a page and click Preview"))
        inside.addWidget(self.text, 1)
        body.addLayout(row(self.listing, (paper, 1)), 1)
        self.status = label("", "accent")
        self.use = button(ui("导入所选页", "Import selection"), self.accept, "primary")
        self.use.setEnabled(False)
        body.addLayout(row((self.status, 1), button(ui("取消", "Cancel"), self.reject, "quiet"), self.use))
        self._started = False

    def showEvent(self, event):
        super().showEvent(event)
        if not self._started:
            self._started = True
            path = self.path
            _local(self, lambda: inspect_pages(path), self._loaded, self._error)

    def _loaded(self, info):
        self._busy = False
        self.info = info
        count = info["count"]
        if not count:
            self._error(ui("没有可选页面，请重新选择文件。", "No pages available. Choose another file."))
            return
        self.limit = MAX_PAGES if info["format"] == "pdf" else MAX_SECTIONS
        self.caption.setText(ui(f'{short(Path(self.path).name, 38)}  ·  共 {count} 页',
            f"{short(Path(self.path).name, 38)}  ·  Pages {count}"))
        self.range.setEnabled(True)
        self.all.setEnabled(count <= self.limit)
        self.all.setToolTip(ui(f"每次最多导入 {self.limit} 页", f"Import up to {self.limit} pages at a time"))
        if count <= 10:
            self._all()
        else:
            self.status.setText(ui(f"请输入这次要读的页码，每次最多 {self.limit} 页。", f"Enter up to {self.limit} pages to read."))
        self.range.setFocus()
        self.range.selectAll()

    def _all(self):
        count = self.info["count"]
        value = f"1-{count}" if count > 1 else "1"
        if self.range.text() == value:
            self._range(value)
        else:
            self.range.setText(value)

    def _range(self, raw):
        self.listing.blockSignals(True)
        self.listing.clear()
        try:
            pages = parse_pages(raw, self.info["count"])
            if len(pages) > self.limit:
                raise SourceError(ui(f"每次最多处理 {self.limit} 页，请缩小范围。", f"Select at most {self.limit} pages per import."))
            for number in pages:
                item = QListWidgetItem(ui(f"第 {number} 页", f"Page {number}"))
                item.setData(_NUMBER, number)
                item.setCheckState(_CHECKED)
                self.listing.addItem(item)
        except SourceError as exc:
            self.status.setText(str(exc))
        finally:
            self.listing.blockSignals(False)
        self._current()
        self._checked()
        if self.listing.count():
            self.listing.setCurrentRow(0)

    def _checked(self):
        items = [self.listing.item(i) for i in range(self.listing.count())]
        self.pages = [item.data(_NUMBER) for item in items if item.checkState() == _CHECKED]
        if self._preview and self._preview not in self.pages:
            self._current()
        if items:
            excluded = len(items) - len(self.pages)
            self.status.setText(ui(f"已排除 {excluded} 页", f"Excluded pages {excluded}") if excluded else "")
        self.use.setText(ui(f"导入 {len(self.pages)} 页", f"Import pages ({len(self.pages)})") if self.pages else ui("导入所选页", "Import selection"))
        self.use.setEnabled(bool(self.pages) and not self._busy)
        self._controls()

    def _controls(self):
        item = self.listing.currentItem()
        self.preview.setEnabled(bool(item and item.checkState() == _CHECKED and not self._busy))

    def _current(self):
        item = self.listing.currentItem()
        self._preview = self._pixmap = None
        self.zoom.hide()
        self.zoom.setText(ui("放大", "Enlarge"))
        self.canvas.hide()
        self.picture.clear()
        self.text.clear()
        self.text.show()
        self.heading.setText(item.text() if item else ui("页图与正文", "Page image and text"))
        self.message.setText(ui("仅在本机预览，取消勾选可排除这一页。", "Local preview only. Uncheck to exclude this page."))
        self._controls()

    def _read(self):
        number = self._preview = self.listing.currentItem().data(_NUMBER)
        path, version = self.path, self.info["version"]
        self._busy = True
        self._checked()
        self.message.setText(ui(f"正在读取第 {number} 页…", f"Reading page {number}…"))

        def ready(doc):
            self._busy = False
            self._checked()
            if self._preview != number:
                return
            entries = doc["sections"]
            first = entries[0]
            self.message.setText(first.get("review") or "")
            content = "\n".join(s["text"] for s in entries).strip()
            self.text.setPlainText(content)
            self.text.setVisible(bool(content))
            pictures = [s["image"] for s in entries if s.get("image")]
            if pictures:
                image = QPixmap()
                if image.loadFromData(base64.b64decode(pictures[0])):
                    self._pixmap = image
                    self.zoom.show()
                    self.canvas.show()
                    self._fit()
                    QTimer.singleShot(0, self._fit)
                    if len(pictures) > 1:
                        self.message.setText(ui("预览首张图片，导入后可逐张查看。", "Preview of first image. See all images after import."))
                else:
                    self.message.setText(ui("图片无法预览，请核对原件。", "Cannot preview image. Check original."))

        _local(self, lambda: from_file(path, pages=[number], expected_version=version), ready, self._error)

    def _error(self, message):
        self._busy = False
        if self.info:
            self._checked()
        else:
            self.caption.setText(ui("读取失败", "Read failed"))
        self.message.setText(message)

    def _zoom(self):
        self.zoom.setText(ui("适合窗口", "Fit window") if self.zoom.text() == ui("放大", "Enlarge") else ui("放大", "Enlarge"))
        self._fit()

    def _fit(self):
        if not sip.isdeleted(self) and self._pixmap:
            image = self._pixmap
            if self.zoom.text() == ui("放大", "Enlarge"):
                image = image.scaled(self.canvas.maximumViewportSize(), Qt.AspectRatioMode.KeepAspectRatio,
                                     Qt.TransformationMode.SmoothTransformation)
            self.picture.setPixmap(image)
            self.picture.resize(image.size())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.listing.setMaximumWidth(108 if self.width() < 680 else 186)
        self._fit()


def supplement(parent, section):
    """Return data for one local append. It cannot replace the referenced original."""
    dialog = EvidenceDialog(parent, section)
    if dialog.exec() == QDialog.DialogCode.Accepted:
        return dict(supplement_for=section["id"], **dialog.payload)
    return None


class EvidenceDialog(QDialog):
    def __init__(self, parent, section):
        super().__init__(parent)
        self.setWindowTitle(ui("AnkiForge · 补充依据", "AnkiForge · Add evidence"))
        prepare(self)
        self.resize(560, 405)
        self.payload = {}
        box = QVBoxLayout(self)
        box.setContentsMargins(22, 18, 22, 18)
        box.setSpacing(12)
        box.addWidget(label(ui(f'为{section["locator"]}补充依据', f"Add evidence for {section['locator']}"), "title"))
        box.addWidget(label(ui("补充后停止共享，原件和已有草稿保留。", "Changes stop sharing. Originals and drafts stay unchanged."), "muted"))
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText(ui("写下需要补充的一段原文或说明，也可以选择一张截图。", "Enter an excerpt or explanation, or choose a screenshot."))
        self.text.setAccessibleName(ui("补充说明", "Explanation"))
        self.text.setTabChangesFocus(True)
        box.addWidget(self.text, 1)
        self.image = label("", wrap=False)
        self.image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image.hide()
        box.addWidget(self.image, 1)
        self.state = label(ui("请只截取愿意分享的可见区域，不含私人批注。", "Capture only the area you want to share. Exclude private annotations."), "muted")
        box.addWidget(self.state)
        self.pick = button(ui("选择截图…", "Choose screenshot…"), self._choose)
        self.clear = button(ui("改用文字", "Use text"), self._clear, "ghost")
        self.clear.hide()
        self.use = button(ui("补充依据", "Add evidence"), self._save, "primary")
        box.addLayout(row(self.pick, self.clear, None, button(ui("取消", "Cancel"), self.reject, "quiet"), self.use))

    def _clear(self):
        self.payload = {}
        self.image.clear()
        self.image.hide()
        self.clear.hide()
        self.text.show()
        self.state.setText(ui("请输入一段说明，最多 4,200 字。", "Enter an explanation of up to 4,200 characters."))

    def _choose(self):
        path = QFileDialog.getOpenFileName(self, ui("选择可见区域截图", "Choose screenshot of visible area"), "", ui("图片 (*.png *.jpg *.jpeg)", "Images (*.png *.jpg *.jpeg)"))[0]
        if not path:
            return
        if Path(path).suffix.casefold() not in (".png", ".jpg", ".jpeg"):
            self.state.setText(ui("请选择一张 PNG 或 JPEG 截图。", "Choose a PNG or JPEG screenshot."))
            return
        self._clear()
        self.state.setText(ui("正在读取截图…", "Reading screenshot…"))
        self.pick.setEnabled(False)
        self.use.setEnabled(False)

        def finish(error):
            self.state.setText(error)
            self.pick.setEnabled(True)
            self.use.setEnabled(True)

        def show(doc):
            png = doc["sections"][0]["image"]
            pixmap = QPixmap()
            if not pixmap.loadFromData(base64.b64decode(png)):
                finish(ui("截图无法显示，请重新选择。", "Cannot display screenshot. Choose another."))
                return
            self.image.setPixmap(pixmap.scaled(460, 220, Qt.AspectRatioMode.KeepAspectRatio,
                                               Qt.TransformationMode.SmoothTransformation))
            self.payload = dict(image=png)
            self.text.hide()
            self.image.show()
            self.clear.show()
            finish(ui("只补充上方截图。未提交输入框中的文字。", "Only this screenshot will be added. Text in the input box is excluded."))

        _local(self, lambda: from_file(path), show, finish)

    def _save(self):
        if not self.payload:
            value = self.text.toPlainText().strip()
            if not 1 <= len(value) <= 4200:
                self.state.setText(ui("请输入 1 至 4,200 字，或选择一张截图。", "Enter 1 to 4,200 characters or choose a screenshot."))
                return
            self.payload = dict(source=value, material_title=ui("补充说明", "Explanation"))
        self.accept()
