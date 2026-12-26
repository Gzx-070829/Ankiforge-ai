"""Source and local picture editing. Only a published revision leaves the editor."""

from __future__ import annotations

from .ui_locale import preference_label, problem_text, ui
import base64
from copy import deepcopy
from math import ceil, floor
from pathlib import Path

from aqt.qt import (
    QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
    QPixmap, QPushButton, QVBoxLayout, QWidget, Qt,
)
from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QColor, QPainter, QPen

from ..agent.images import MAX_BYTES, ImageError, normalize_image
from ..agent.inputs import KIND, ORIGIN
from ..agent.picture_cut import selection


def _label(text):
    result = QLabel()
    result.setTextFormat(Qt.TextFormat.PlainText)
    result.setWordWrap(True)
    result.setText(text)
    result.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return result


def _button(label, callback):
    button = QPushButton(label)
    button.setAutoDefault(False)
    button.clicked.connect(lambda *_: callback())
    return button


class Sources(QWidget):
    def __init__(self, edit):
        super().__init__()
        self.edit = edit
        self.loading = True
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 6, 0, 6)
        row = QHBoxLayout()
        self.picker = QComboBox()
        self.picker.setAccessibleName(ui("选择来源段落", "Select source passage"))
        self.picker.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.picker.currentIndexChanged.connect(self._pick)
        self.add = _button(ui("再加一段", "Add passage"), self._add)
        self.remove = _button(ui("移除此段", "Remove passage"), self._remove)
        row.addWidget(self.picker, 1)
        row.addWidget(self.add)
        row.addWidget(self.remove)
        layout.addLayout(row)
        self.kind = QComboBox()
        self.kind.setAccessibleName(ui("依据类型", "Evidence type"))
        for name, label in KIND.items():
            self.kind.addItem(preference_label("evidence", name, label), name)
        self.name = QLineEdit()
        self.name.setAccessibleName(ui("来源名称和位置", "Source name and location"))
        self.name.setPlaceholderText(ui("文档名和位置，例如《讲义》第 4 节", "Document and location, e.g. Lecture notes §4"))
        self.name.setMaxLength(100)
        row = QHBoxLayout()
        row.addWidget(self.kind)
        row.addWidget(self.name, 1)
        layout.addLayout(row)
        self.quote = QPlainTextEdit()
        self.quote.setTabChangesFocus(True)
        self.quote.setMinimumHeight(84)
        self.quote.setMaximumHeight(112)
        self.quote.setAccessibleName(ui("引用的原文", "Source excerpt"))
        self.quote.setPlaceholderText(ui("原文摘录，最多 360 字。内容改变后将标为手动提供。", "Excerpt up to 360 characters. Edits will be marked as user-provided."))
        self.link = QLineEdit()
        self.link.setAccessibleName(ui("公开的来源链接", "Public source link"))
        self.link.setPlaceholderText(ui("可选公开链接 · https://… （不含查询参数）", "Optional public URL · https://… (no query parameters)"))
        self.link.setMaxLength(600)
        layout.addWidget(self.quote)
        layout.addWidget(self.link)
        self.draw_tip = ui("拖动框选。保留坐标、刻度、单位和图例，避免框出答案。",
            "Drag to mark the region. Keep axes, ticks, units and legend visible. Avoid including the answer.")
        self.status = _label("")
        layout.addWidget(self.status)
        row = QHBoxLayout()
        self.draw = _button(ui("框选图证位置", "Mark evidence region"), self._show_image)
        self.draw.setCheckable(True)
        self.draw.setToolTip(self.draw_tip)
        self.clear_box = _button(ui("清除图证框", "Clear region"), lambda: self._mark([]))
        row.addWidget(self.draw)
        row.addWidget(self.clear_box)
        layout.addLayout(row)
        self.crop = QCheckBox(ui("优先看框内（仍保留整图）", "Focus on this area (keeps the full image)"))
        self.crop.clicked.connect(self._crop)
        layout.addWidget(self.crop)
        self.marker = Picture(self._mark)
        self.marker.setAccessibleName(ui("拖出图证区域，重新框选可替换。仅供定位，不遮挡卡片。",
            "Drag to replace the evidence region. This locates the evidence without masking the card."))
        layout.addWidget(self.marker)
        self.details = _button(ui("定位详情", "Location details"), self._toggle_details)
        self.details.setCheckable(True)
        self.trace = _label("")
        self.trace.setStyleSheet("padding:4px")
        layout.addWidget(self.details)
        layout.addWidget(self.trace)
        self.quote.textChanged.connect(self._update)
        self.kind.currentIndexChanged.connect(self._update)
        self.name.textChanged.connect(self._update)
        self.link.textChanged.connect(self._update)

    def show_refs(self, item, draft):
        self.draft = draft
        self.png = item.get("png")
        self.refs = deepcopy(item.get("evidence", []))
        if not self.refs and item.get("quote"):
            self.refs = [dict(quote=item["quote"], locator=item["locator"], kind="quote", origin="legacy")]
        self._reload(0)

    def _reload(self, index):
        self.loading = True
        self.picker.clear()
        for n in range(len(self.refs)):
            self.picker.addItem(ui(f"第 {n+1} 段依据 / 共 {len(self.refs)} 段", f"Evidence {n + 1} / {len(self.refs)}"))
        self.picker.setCurrentIndex(index)
        self.add.setVisible(self.draft)
        self.add.setEnabled(len(self.refs) < 8)
        self.remove.setVisible(self.draft and len(self.refs) > 1)
        self.loading = False
        self._pick(self.picker.currentIndex())

    def _pick(self, index):
        if self.loading:
            return
        self.loading = True
        ref = self.refs[index] if index >= 0 else {}
        self.draw.setChecked(False)
        self.marker.hide()
        self.name.setText(ref.get("locator", ""))
        self.quote.setPlainText(ref.get("quote", ""))
        self.link.setText(ref.get("url", ""))
        self.kind.setCurrentIndex(max(0, self.kind.findData(ref.get("kind", "quote"))))
        self.kind.setEnabled(self.draft and bool(ref))
        for widget in (self.name, self.link, self.quote):
            widget.setReadOnly(not self.draft or not ref)
        self._info(ref)
        self.loading = False

    def _info(self, ref):
        self.details.setChecked(False)
        self.trace.hide()
        version = ref.get("version", "")
        self.details.setVisible(bool(version))
        image = ref.get("kind") == "image"
        self.quote.setVisible(not image or bool(ref.get("quote")))
        self.draw.setVisible(bool(image and self.draft and self.png))
        self.crop.setVisible(bool(image and self.draft and self.png and ref.get("roi")))
        self.crop.setChecked(bool(ref.get("practice_crop")))
        self.clear_box.setVisible(bool(image and self.draft and self.png and ref.get("roi")))
        if not image:
            self.draw.setChecked(False)
            self.marker.hide()
        self.status.show()
        if not ref:
            self.status.setText(ui("没有可核对的来源。", "No source available to check."))
            return
        origin = ORIGIN.get(ref.get("origin"), ui("已有笔记来源", "Existing note source") if ref.get("origin") == "note" else ui("此前摘录", "Previous excerpt"))
        origin = preference_label("origin", ref.get("origin"), origin)
        line = ui(f' · 第 {ref["line"]} 行', f" · Line {ref['line']}") if ref.get("line") and ref.get("origin") != "excerpt" else ""
        position = ui(f'第 {ref["offset"] + 1} 个字符　', f"Character {ref['offset'] + 1}  ") if line else ""
        self.trace.setText(position + ui("版本 ", "Version ") + version)
        if image:
            self.draw.setText(ui("查看或重画图证框", "View or redraw region") if ref.get("roi") else ui("框选图证位置", "Mark evidence region"))
            self.status.setText(ui("请添加图片或更改依据类型。", "Add an image or change the evidence type.") if not self.png else
                                ui("图证不能含摘录。请清空原文，或改回文字依据。",
                                    "Image evidence cannot include a quote. Clear it or switch to text evidence.") if ref.get("quote") else
                                "")
            self.status.setVisible(bool(self.status.text()))
            return
        if ref.get("multiple"):
            line += ui("（多处匹配，显示首次）", " (first of several matches)") if ref.get("first") else ui("（多处匹配）", " (multiple matches)")
        self.status.setText(f"{origin}{line}")

    def _toggle_details(self):
        self.trace.setVisible(self.details.isChecked())

    def _show_image(self):
        if not self.draw.isChecked():
            self.marker.hide()
            return
        roi = self.refs[self.picker.currentIndex()].get("roi")
        self.marker.display(self.png, [roi] if roi else [], True, evidence=True)

    def _crop(self, checked):
        ref = self.refs[self.picker.currentIndex()]
        for other in self.refs:
            other.pop("practice_crop", None)
        if checked and ref.get("roi"):
            ref["practice_crop"] = True
        self.edit("evidence", deepcopy(self.refs))

    def _mark(self, boxes):
        index = self.picker.currentIndex()
        if not self.draft or not self.png or index < 0 or self.refs[index]["kind"] != "image":
            return
        ref = self.refs[index]
        if boxes:
            box = boxes[-1]
            if not box["w"] or not box["h"]:
                return
            ref["roi"] = box
        else:
            ref.pop("roi", None)
        ref.pop("practice_crop", None)
        self.marker.boxes = boxes[-1:]
        self.marker.update()
        self._info(ref)
        self.edit("evidence", deepcopy(self.refs))

    def replace_image(self, png):
        """A change of pixels invalidates the old region, not the user's text."""
        self.png = png
        self.draw.setChecked(False)
        self.marker.hide()
        updated = False
        for ref in self.refs:
            if ref.get("kind") == "image":
                ref.pop("roi", None)
                ref.pop("practice_crop", None)
                ref.pop("version", None)
                updated = True
        if updated:
            self._info(self.refs[self.picker.currentIndex()])
            self.edit("evidence", deepcopy(self.refs))

    def _update(self, *_):
        index = self.picker.currentIndex()
        if self.loading or not self.draft or index < 0:
            return
        ref = self.refs[index]
        quote = self.quote.toPlainText()
        if quote != ref.get("quote") or (self.kind.currentData() == "image") != (ref.get("kind") == "image"):
            ref.clear()
            ref["origin"] = "editor"
        ref.update(kind=self.kind.currentData(), locator=self.name.text(), url=self.link.text(), quote=quote)
        self._info(ref)
        self.edit("evidence", deepcopy(self.refs))

    def _add(self):
        if not self.draft or len(self.refs) >= 8:
            return
        self.refs.append(dict(kind="quote", locator="", quote="", url="", origin="editor"))
        self._reload(len(self.refs) - 1)
        self.edit("evidence", deepcopy(self.refs))
        self.name.setFocus()

    def _remove(self):
        if self.draft and len(self.refs) > 1:
            del self.refs[self.picker.currentIndex()]
            self._reload(0)
            self.edit("evidence", deepcopy(self.refs))


class Picture(QWidget):
    """Normalize the drawn rectangle against the oriented image, not the widget."""
    def __init__(self, change, *, physical_cut=False):
        super().__init__()
        self.change = change
        self.physical_cut = physical_cut
        self.photo = QPixmap()
        self.start = self.end = None
        self.canvas = QRectF()
        self.source_size = None
        self.boxes = []
        self.drawing = False
        self.setMinimumHeight(230)

    def display(self, value, boxes, drawing, *, evidence=False):
        self.photo = QPixmap()
        self.setVisible(bool(value))
        self.boxes = list(boxes)
        self.drawing = drawing
        self.evidence = evidence
        self.start = self.end = None
        self.canvas = QRectF()
        self.source_size = None
        if value:
            self.photo.loadFromData(base64.b64decode(value), "PNG")
            if self.physical_cut and not self.photo.isNull():
                self.source_size = self.photo.width(), self.photo.height()
        self.setCursor(Qt.CursorShape.CrossCursor if drawing else Qt.CursorShape.ArrowCursor)
        self.setMinimumHeight(310 if drawing else 190)
        self.update()

    def paintEvent(self, _):
        if self.photo.isNull():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        w, h = self.photo.width(), self.photo.height()
        scale = min(self.width() / w, self.height() / h)
        self.canvas = QRectF((self.width() - w * scale)/2, (self.height() - h * scale)/2,
                             w * scale, h * scale)
        p.drawPixmap(self.canvas, self.photo, QRectF(self.photo.rect()))
        p.setPen(QPen(QColor("#dc590c"), 2))
        p.setBrush(QColor(244, 142, 45, 80))
        for i, r in enumerate(self.boxes, 1):
            if self.physical_cut and "left" in r:
                sx, sy = self.canvas.width() / w, self.canvas.height() / h
                box = QRectF(self.canvas.x() + r["left"] * sx, self.canvas.y() + r["top"] * sy,
                             (r["right"] - r["left"]) * sx, (r["bottom"] - r["top"]) * sy)
            else:
                box = QRectF(self.canvas.x() + r["x"] * self.canvas.width()/1000,
                             self.canvas.y() + r["y"] * self.canvas.height()/1000,
                             r["w"] * self.canvas.width()/1000, r["h"] * self.canvas.height()/1000)
            if self.evidence:
                # A translucent mask can change the apparent colour being tested.
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(QColor("white"), 4))
                p.drawRect(box)
                p.setPen(QPen(QColor("#b34708"), 2))
                p.drawRect(box)
            else:
                p.drawRect(box)
                p.drawText(box, Qt.AlignmentFlag.AlignCenter, str(i))
        if self.start is not None:
            p.drawRect(QRectF(self.start, self.end).normalized())
        p.end()

    def resizeEvent(self, event):
        if self.physical_cut:
            # Do not finish a drag against a different display transform.
            self.canvas = QRectF()
            self.start = self.end = None
        super().resizeEvent(event)

    def mousePressEvent(self, event):
        if self.physical_cut and self.drawing:
            self.start = self.end = None
            self.change([])
        if (self.drawing and event.button() == Qt.MouseButton.LeftButton
                and self.canvas.contains(event.position())):
            self.start = self.end = event.position()

    def mouseMoveEvent(self, event):
        if self.start is not None:
            self.end = event.position()
            self.update()

    def mouseReleaseEvent(self, event):
        if self.start is None:
            return
        if self.physical_cut and getattr(self, "source_size", None):
            start, end = self.start, event.position()
            self.start = self.end = None
            rect = selection(self.canvas.getCoords(), (start.x(), start.y()), (end.x(), end.y()),
                             *self.source_size)
            self.change([rect] if rect else [])
            self.update()
            return
        box = QRectF(self.start, event.position()).normalized().intersected(self.canvas)
        self.start = self.end = None
        if box.width() >= 3 and box.height() >= 3:
            def point(px, py, quantize):
                return (quantize(1000 * (px - self.canvas.x()) / self.canvas.width()),
                        quantize(1000 * (py - self.canvas.y()) / self.canvas.height()))

            # Without a source size the legacy protocol can only express
            # thousandths. Keep nearest rounding for markers and masks.
            x, y = point(box.left(), box.top(), ceil if self.physical_cut else round)
            right, bottom = point(box.right(), box.bottom(), floor if self.physical_cut else round)
            if self.physical_cut and (right <= x or bottom <= y):
                self.change([])
            else:
                self.change([*self.boxes, dict(x=x, y=y, w=right-x, h=bottom-y)])
        elif self.physical_cut:
            self.change([])
        self.update()


class Media(QWidget):
    def __init__(self, edit, error):
        super().__init__()
        self.edit, self.error = edit, error
        self.loading = True
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 8, 0, 6)
        self.image = Picture(self._rects)
        self.caption = QPlainTextEdit()
        self.caption.setTabChangesFocus(True)
        self.caption.setAccessibleName(ui("背面图片说明", "Caption on back"))
        self.caption.setPlaceholderText(ui("可选图注 · 答案侧显示，最多 240 字", "Optional caption · shown on back, up to 240 characters"))
        self.caption.setMaximumHeight(76)
        self.caption.textChanged.connect(self._caption)
        self.choose = _button(ui("选择图片", "Choose image"), self._choose)
        self.cut_action = None
        self.cut = _button(ui("裁出题图…", "Crop…"), self._cut)
        self.remove = _button(ui("移除图片", "Remove image"), lambda: self._replace(None))
        self.pop = _button(ui("撤下最后一框", "Undo last mask"), lambda: self._rects(self.image.boxes[:-1]))
        self.help = _label(ui("在原图拖出 1–6 个框，每框生成一张卡。只有正在复习的框会被遮住。",
            "Draw 1–6 masks on the original image. Each creates one card. Only the mask under review is hidden."))
        buttons = QHBoxLayout()
        for button in (self.choose, self.cut, self.remove, self.pop):
            buttons.addWidget(button)
        layout.addLayout(buttons)
        layout.addWidget(self.help)
        layout.addWidget(self.image)
        layout.addWidget(self.caption)

    def _rects(self, boxes):
        from ..agent.occlusion import validate, OcclusionError
        try:
            checked = validate(boxes) if boxes else []
        except OcclusionError as exc:
            self.error(str(exc))
            return
        self.image.boxes = checked
        self.image.update()
        self.pop.setEnabled(bool(checked))
        self.edit("occlusions", checked)

    def _caption(self):
        if not self.loading:
            self.edit("caption", self.caption.toPlainText())

    def _choose(self):
        path, _ = QFileDialog.getOpenFileName(
            self, ui("选择题面图片 · PNG 或 JPEG，最多 4 MiB 和 800 万像素",
                     "Choose a PNG or JPEG · Up to 4 MiB and 8 megapixels"), "", "PNG / JPEG (*.png *.jpg *.jpeg)")
        if path:
            self.import_file(Path(path))

    def _cut(self):
        if not self.value or self.occlusion:
            return
        from .picture_cut import CutDialog
        if self.cut_action:
            self.cut_action()
            return
        dialog = CutDialog(self, self.value)
        if dialog.exec():
            self.caption.clear()
            self._replace(dialog.result_png)

    def import_file(self, path):
        try:
            with path.open("rb") as source:
                data = source.read(MAX_BYTES + 1)
            self._replace(normalize_image(base64.b64encode(data).decode("ascii")))
        except ImageError as exc:
            self.error(problem_text(str(exc)))
        except OSError:
            self.error(ui("无法读取图片，请选择可访问的本地 PNG 或 JPEG 文件。",
                "Cannot read the image. Select a local PNG or JPEG that you can open."))

    def _replace(self, value):
        self.edit("png", value)
        if not value:
            self.edit("caption", "")
        if self.occlusion:
            self._rects([])
        self.show_item(dict(png=value, caption=self.caption.toPlainText() if value else ""),
                       True, self.occlusion)

    def show_item(self, item, draft, occlusion):
        self.loading = True
        self.occlusion = occlusion
        value = item.get("png")
        self.value = value
        self.image.display(value, item.get("occlusions", []), draft and occlusion)
        self.help.setVisible(draft and occlusion)
        self.pop.setVisible(draft and occlusion)
        self.pop.setEnabled(bool(item.get("occlusions")))
        self.choose.setVisible(draft)
        self.cut.setVisible(bool(value and draft and not occlusion and not item.get("edit_target")))
        self.choose.setText(ui("替换图片…", "Replace image…") if value else ui("添加图片…", "Add image…"))
        self.remove.setVisible(draft and bool(value) and not occlusion)
        self.caption.setPlainText(item.get("caption", ""))
        self.caption.setReadOnly(not draft)
        self.caption.setVisible(bool(value))
        self.loading = False
