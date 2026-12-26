"""Local page snapshots using only the Qt PDF reader already in the desktop host."""
from contextlib import contextmanager
import math
import re

from ..agent.images import ImageError
from .learning_source import SourceError, _normalized, parse_pages

MAX_PAGES = 200


@contextmanager
def _document(data):
    if not data.startswith(b"%PDF-"):
        raise SourceError("文件没有有效的 PDF 文件头，请检查格式。")
    try:
        from PyQt6.QtCore import QBuffer, QIODevice
        from PyQt6.QtGui import QGuiApplication
        from PyQt6.QtPdf import QPdfDocument
    except ImportError:
        raise SourceError("当前 Anki 缺少 Qt PDF 组件。请复制可选文字，或导入相关页面的 PNG 图片。") from None
    if not isinstance(QGuiApplication.instance(), QGuiApplication):
        raise SourceError("请在 Anki 桌面端导入 PDF，或改用文字和图片。")

    # A random-access memory device is loaded synchronously on the calling thread.
    # No viewer, links, actions, attached files, password prompt or external tool.
    buffer = QBuffer()
    buffer.setData(data)
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    pdf = QPdfDocument(None)
    try:
        pdf.load(buffer)
        if pdf.status() != QPdfDocument.Status.Ready or not pdf.pageCount():
            if pdf.error() in (QPdfDocument.Error.IncorrectPassword, QPdfDocument.Error.UnsupportedSecurityScheme):
                raise SourceError("不支持受保护的 PDF，请选择有权使用的未加密副本。")
            raise SourceError("无法打开 PDF，请检查是否损坏，或另存后再试。")
        yield pdf
    finally:
        pdf.close()
        buffer.close()


def page_count(data):
    with _document(data) as pdf:
        return pdf.pageCount()


def _review(selection, text, width):
    """Hints about layout, never an assertion that the text layer is complete."""
    if not text:
        return ["没有可提取文字，可能是扫描页，请查看页图"]
    issues = []
    if "\ufffd" in text or len(text) < 18:
        issues.append("文字很少或含乱码，请查看页图")
    if re.search(r"[=∑Σ∫√∞±≈≤≥×÷²³]|[A-Za-z]\[[^]\n]{1,16}\]", text):
        issues.append("可能有公式，请核对上下标、关系符和单位")
    # Qt reports a list of text bounds. Look for separate runs on both
    # halves of the page rather than relying on the extraction order.
    left = right = 0
    for polygon in selection.bounds():
        rect = polygon.boundingRect()
        if rect.width() < width * .06:
            continue
        if rect.right() <= width * .51:
            left += 1
        elif rect.left() >= width * .49:
            right += 1
    if min(left, right) >= 2 or len(re.findall(r"\S[ \t]{4,}\S", text)) >= 2:
        issues.append("疑似分栏或表格，请对照页图核对阅读顺序")
    return issues


def _render(pdf, page, width, height):
    from PyQt6.QtCore import QBuffer, QIODevice, QSize
    from PyQt6.QtGui import QImage, QPainter

    # Flatten transparency onto white so evidence also works in dark mode.
    for longest in (1560, 1200, 900):
        scale = longest / max(width, height)
        pixels = QSize(max(1, round(width * scale)), max(1, round(height * scale)))
        rendered = pdf.render(page, pixels)
        if rendered.isNull():
            return None, "页图无法渲染，请另存为图片"
        canvas = QImage(pixels, QImage.Format.Format_RGB32)
        canvas.fill(0xFFFFFFFF)
        painter = QPainter(canvas)
        painter.drawImage(0, 0, rendered)
        painter.end()
        output = QBuffer()
        output.open(QIODevice.OpenModeFlag.WriteOnly)
        if not canvas.save(output, "PNG"):
            return None, "无法保存页图，请另存为图片"
        try:
            png = _normalized(bytes(output.data()))
        except (SourceError, ImageError):
            continue
        return png, f"页图已缩至长边 {longest} 像素，请核对细节" if longest < 1560 else ""
    return None, "页图过大，请另行导入需要学习的区域"


def read_pages(data, source, *, pages=None):
    with _document(data) as pdf:
        count = pdf.pageCount()
        chosen = range(1, count + 1) if pages is None else parse_pages(pages, count)
        if len(chosen) > MAX_PAGES:
            raise SourceError("每次最多处理 200 页 PDF，请选择较小的页码范围。")
        source.pages = list(chosen)
        source.warnings.append("保留所选页图，未做 OCR。请对照页图核对公式、图表和分栏顺序。")
        for number in chosen:
            page = number - 1
            pos = f"第 {number} 页"
            size = pdf.pagePointSize(page)
            width, height = size.width(), size.height()
            if any(not math.isfinite(v) or v <= 0 for v in (width, height)):
                text, png, issues = "", None, ["尺寸异常，请单独导出图片"]
            else:
                selection = pdf.getAllText(page)
                text = selection.text().replace("\r\n", "\n").replace("\r", "\n")
                text = text.replace("\x00", "\ufffd").strip()
                issues = _review(selection, text, width)
                png, warning = _render(pdf, page, width, height)
                if warning:
                    issues.append(warning)
            review = "；".join(issues)
            if review:
                source.warnings.append(f"{pos} · {review}。")
            source.add("", pos, text, png, page=number, review=review, gap=issues[-1] if not png else "")
