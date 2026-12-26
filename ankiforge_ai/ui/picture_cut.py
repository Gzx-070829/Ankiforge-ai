"""Explicit separate source and practice images. No file or card is changed on cancel."""
from __future__ import annotations

import base64
from pathlib import Path

from aqt.qt import QDialog, QFileDialog, QHBoxLayout, QVBoxLayout, Qt
from PyQt6.QtCore import QByteArray
from PyQt6.QtGui import QImage

from ..agent.collection import Problem
from ..agent.images import ImageError, MAX_BYTES, normalize_image, png_bytes
from ..agent.picture_cut import cut_pixels
from .learning_theme import dark_mode, qt_style
from .learning_widgets import button, label
from .review_editor import Picture
from .ui_locale import problem_text, ui


class CutDialog(QDialog):
    def __init__(self, parent, png, *, saved=False, separate=False):
        super().__init__(parent)
        self.setWindowTitle(ui("裁出题图", "Crop question image"))
        self.setStyleSheet(qt_style(dark_mode()))
        screen = self.screen().availableGeometry()
        self.resize(min(900, screen.width() - 56), min(724, screen.height() - 84))
        self.png, self.roi, self.result_png = png, None, None
        self.preview = False
        self.saved, self.separate = saved, separate
        body = QVBoxLayout(self)
        body.setContentsMargins(24, 20, 24, 20)
        body.setSpacing(12)
        self.heading = label("", "pageTitle")
        body.addWidget(self.heading)
        self.picture = Picture(self._mark, physical_cut=True)
        self.picture.setAccessibleName(ui("只保留选框内的像素", "Keep only the pixels inside the selection"))
        body.addWidget(self.picture, 1)
        self.note = label("", "lead")
        body.addWidget(self.note)
        controls = QHBoxLayout()
        controls.addWidget(button(ui("取消", "Cancel"), self.reject, "quiet"))
        controls.addStretch()
        self.again = button(ui("重新框选", "Redraw"), self._draw, "ghost")
        controls.addWidget(self.again)
        self.next = button("", self._advance, "ink")
        controls.addWidget(self.next)
        body.addLayout(controls)
        self._draw()

    def _draw(self):
        self.preview = False
        self.roi = self.result_png = None
        self.heading.setText(ui("框选要保留的题图", "Select the question image"))
        self.note.setText(ui("把答案留在框外，保留坐标、单位和图例。只保留完整落在框内的像素。",
                             "Leave answers outside. Keep axes, units and legend. Only whole pixels inside are kept."))
        self.picture.display(self.png, [], True, evidence=True)
        self.picture.setMinimumHeight(140)
        self.again.hide()
        self.next.setText(ui("查看裁片", "Preview crop"))
        self.next.setEnabled(False)

    def reject(self):
        self.roi = self.result_png = None
        self.next.setEnabled(False)
        super().reject()

    def _mark(self, boxes):
        if self.preview:
            return
        self.roi = boxes[-1] if boxes else None
        self.picture.boxes = boxes[-1:]
        self.picture.update()
        self.next.setEnabled(bool(self.roi))

    def _advance(self):
        if not self.roi:
            return
        if self.preview:
            self.accept()
            return
        try:
            pixels = cut_pixels(self.png, self.roi)
        except Problem as exc:
            self.note.setText(problem_text(str(exc)))
            return
        self.result_png = pixels
        self.preview = True
        self.picture.display(pixels, [], False)
        self.picture.setMinimumHeight(140)
        size = QImage.fromData(QByteArray(png_bytes(pixels)), "PNG").size()
        self.heading.setText(ui("核对题图", "Check the image") + f"   {size.width()} × {size.height()}")
        if self.saved:
            self.note.setText(ui("仅裁片随卡保存，旧图注会清空，需重新勾选。原图在本机保留，已有的分享授权不变。",
                                 "Only the crop travels with the card. The caption clears. Review and reselect. "
                                 "The original stays on this device. Existing sharing permissions stay in effect."))
        else:
            self.note.setText(ui("请确认裁片中看不到答案。原文件保持不变。",
                                 "Check that the answer is hidden. The source file stays unchanged."))
        self.again.show()
        self.next.setText(ui("另存并使用", "Save a copy") if self.separate else
                          ui("保存到草稿", "Save to draft") if self.saved else ui("只用裁片", "Use crop"))


def import_picture(page):
    src, _ = QFileDialog.getOpenFileName(
        page, ui("选择原图 · PNG 或 JPEG，最多 4 MiB 和 800 万像素",
                 "Select a PNG or JPEG · Up to 4 MiB and 8 megapixels"), "", "PNG / JPEG (*.png *.jpg *.jpeg)")
    if not src:
        return
    try:
        source = Path(src)
        if src.replace("\\", "/").startswith("//") or source.is_symlink() or not source.is_file():
            raise OSError
        with source.open("rb") as stream:
            png = normalize_image(base64.b64encode(stream.read(MAX_BYTES + 1)).decode("ascii"))
        dialog = CutDialog(page, png, separate=True)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        name = source.with_name(ui("题图.png", "Question.png"))
        dest, _ = QFileDialog.getSaveFileName(page, ui("另存题图", "Save a separate question image"), str(name), "PNG (*.png)")
        if not dest:
            return
        path = Path(dest)
        if dest.replace("\\", "/").startswith("//") or path.suffix.lower() != ".png" or path.is_symlink():
            raise OSError
        data = png_bytes(dialog.result_png)
        with path.open("xb") as out:
            out.write(data)
        page.set_file(path)
    except ImageError as exc:
        page.fail(problem_text(str(exc)))
    except FileExistsError:
        page.fail(ui("文件已存在，请换一个新文件名。", "Choose a new name to keep the existing file."))
    except OSError:
        page.fail(ui("请选择可读取的本机图片和可写入的新文件。", "Choose a local image and a writable new file."))
