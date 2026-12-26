"""Bounded local PNG/JPEG transport. The host Qt codecs own all pixel conversion."""
from __future__ import annotations

import base64
import struct
import zlib

MAX_BYTES = 4 * 1024 * 1024
MAX_PIXELS = 8_000_000
MAX_EDGE = 8192
_PNG = b"\x89PNG\r\n\x1a\n"
_PIXEL_CHUNKS = {b"IHDR", b"IDAT", b"IEND"}


class ImageError(ValueError):
    """Safe to return to clients without disclosing file names or image data."""


def _decode(value: str) -> bytes:
    if not isinstance(value, str) or not value:
        raise ImageError("请提供 PNG 或 JPEG 图片数据。")
    if len(value) > ((MAX_BYTES + 2) // 3) * 4:
        raise ImageError("单张图片不能超过 4 MiB，请在本机预裁或缩小副本。")
    try:
        data = base64.b64decode(value, validate=True)
    except ValueError:
        raise ImageError("图片编码不完整，请重新选择原图。") from None
    if len(data) > MAX_BYTES:
        raise ImageError("单张图片不能超过 4 MiB，请在本机预裁或缩小副本。")
    return data


def _dimensions(width, height):
    if not (0 < width <= MAX_EDGE and 0 < height <= MAX_EDGE and width * height <= MAX_PIXELS):
        raise ImageError("请在本机预裁或缩小副本（例如 3000 × 2000），每边最多 8192 像素，总计最多 800 万像素。")


def _chunks(data):
    """Check the PNG envelope and CRCs. Do not interpret pixel filters or palettes."""
    error = ImageError("PNG 数据不完整或校验失败，请重新导出静态图片。")
    if not data.startswith(_PNG):
        raise error
    pos = len(_PNG)
    saw_pixels = False
    while pos + 12 <= len(data):
        size, kind = struct.unpack_from(">I4s", data, pos)
        end = pos + size + 12
        if end > len(data) or zlib.crc32(data[pos + 4:end - 4]) != struct.unpack_from(">I", data, end - 4)[0]:
            raise error
        if pos == len(_PNG):
            if kind != b"IHDR" or size != 13:
                raise error
            _dimensions(*struct.unpack_from(">II", data, pos + 8))
        elif kind == b"IHDR":
            raise error
        if kind == b"acTL":
            raise ImageError("暂不接受动画 PNG，请选择需要学习的一帧导出为静态图。")
        saw_pixels |= kind == b"IDAT"
        yield kind, data[pos:end]
        pos = end
        if kind == b"IEND":
            if size or pos != len(data) or not saw_pixels:
                raise error
            return
    raise error


def png_bytes(value: str) -> bytes:
    """Verify our metadata-free storage contract without re-encoding legacy media."""
    data = _decode(value)
    error = ImageError("已保存的 PNG 不符合预期，请重新选择原图。")
    compressed = bytearray()
    for kind, chunk in _chunks(data):
        if kind not in _PIXEL_CHUNKS:
            raise error
        if kind == b"IDAT":
            compressed.extend(chunk[8:-4])
    width, height, depth, color, method, filtering, interlace = struct.unpack_from(">IIBBBBB", data, 16)
    if depth != 8 or color not in (2, 6) or method or filtering or interlace:
        raise error
    stride = 1 + width * (3 if color == 2 else 4)
    inflater = zlib.decompressobj()
    try:
        rows = inflater.decompress(compressed, stride * height + 1)
    except zlib.error:
        raise error from None
    if (not inflater.eof or inflater.unused_data or len(rows) != stride * height
            or any(flag > 4 for flag in rows[::stride])):
        raise error
    return data


def normalize_image(value: str) -> str:
    """Return losslessly PNG-encoded 8-bit sRGB pixels at the oriented source size."""
    data = _decode(value)
    if data.startswith(_PNG):
        fmt = b"png"
        # Drop arbitrary textual metadata before Qt processes compressed comments.
        data = _PNG + b"".join(chunk for k, chunk in _chunks(data)
                               if k not in (b"tEXt", b"zTXt", b"iTXt"))
    elif data.startswith(b"\xff\xd8\xff") and data.endswith(b"\xff\xd9"):
        fmt = b"jpeg"
    else:
        raise ImageError("仅支持完整的 PNG 或 JPEG 静态图片。请在本机将 HEIC、WebP 等导出为 PNG 或 JPEG，不能只改扩展名。")

    try:
        from PyQt6.QtCore import QBuffer, QIODevice
        from PyQt6.QtGui import QColorSpace, QImage, QImageReader
    except ImportError:
        raise ImageError("当前环境缺少 Qt 6 图像组件，请在 Anki 桌面端处理图片。") from None

    source = QBuffer()
    source.setData(data)
    source.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(source, fmt)
    reader.setAutoDetectImageFormat(False)
    reader.setAutoTransform(True)
    size = reader.size()
    if not size.isValid():
        raise ImageError("无法读取图片尺寸，请用图片编辑器重新导出 PNG 或 JPEG。")
    _dimensions(size.width(), size.height())
    image = reader.read()
    if image.isNull() or sorted((image.width(), image.height())) != sorted((size.width(), size.height())):
        raise ImageError("图片解码失败或尺寸异常，请重新导出原图。")
    srgb = QColorSpace(QColorSpace.NamedColorSpace.SRgb)
    if image.colorSpace().isValid() and image.colorSpace() != srgb:
        image = image.convertedToColorSpace(srgb)
        if image.isNull():
            raise ImageError("图片色彩配置转换失败，请先导出为 sRGB 图片。")
    mode = QImage.Format.Format_RGBA8888 if image.hasAlphaChannel() else QImage.Format.Format_RGB888
    image = image.convertToFormat(mode)
    output = QBuffer()
    output.open(QIODevice.OpenModeFlag.WriteOnly)
    if image.isNull() or not image.save(output, "PNG"):
        raise ImageError("无法转换为 PNG，请检查原图。")
    if output.size() > MAX_BYTES + 65536:
        raise ImageError("无损转为 PNG 后超过 4 MiB。请裁出重点区域，保留标注和细线。")
    clean = _PNG + b"".join(chunk for k, chunk in _chunks(bytes(output.data())) if k in _PIXEL_CHUNKS)
    if len(clean) > MAX_BYTES:
        raise ImageError("无损转为 PNG 后超过 4 MiB。请裁出重点区域，保留标注和细线。")
    return base64.b64encode(clean).decode("ascii")
