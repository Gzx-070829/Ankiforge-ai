"""Associate only referenced raster media with their IR slide or heading."""
from collections import defaultdict
from pathlib import PurePosixPath
import re

from ..agent.images import ImageError, png_bytes
from .importers.office_open_xml import (
    DocxImporter, PptxImporter, OFFICE_RELATIONSHIPS_NAMESPACE as REL,
    PACKAGE_RELATIONSHIPS_NAMESPACE as PACKAGE,
)
from .learning_source import MAX_SECTIONS, MAX_IMAGES_BYTES, SourceError, _normalized, _png_size, parse_pages
from .models import BlockKind
from .xml_safety import local_name, parse_xml_bounded


def _targets(archive, member):
    """Allow standard ../media/ slide targets within ppt/media only, never files."""
    part = PurePosixPath(member)
    rels = str(part.parent / "_rels" / (part.name + ".rels"))
    if not archive.contains(rels):
        return {}
    root = parse_xml_bounded(archive.read(rels), archive.limits)
    result = {}
    for node in root.findall(f"{{{PACKAGE}}}Relationship"):
        if node.get("Type") != f"{REL}/image" or node.get("TargetMode", "Internal") != "Internal":
            continue
        prefix = "word" if member == "word/document.xml" else "ppt"
        target = node.get("Target", "")
        name = PurePosixPath(target).name
        if not name or target not in {f"/{prefix}/media/{name}",
                                       ("media/" if prefix == "word" else "../media/") + name}:
            continue
        if name.lower().endswith((".png", ".jpg", ".jpeg")):
            key = f"{prefix}/media/{name}"
            if archive.contains(key):
                result[node.get("Id")] = key
    return result


def _box(shape):
    transform = next((n for n in shape.iter() if local_name(n.tag) == "xfrm"), None)
    if transform is None or transform.get("rot", "0") != "0":
        return None
    values = {local_name(n.tag): n.attrib for n in transform}
    try:
        x, y = (int(values["off"][key]) for key in ("x", "y"))
        w, h = (int(values["ext"][key]) for key in ("cx", "cy"))
    except (KeyError, ValueError):
        return None
    return (x, y, x + w, y + h) if w > 0 and h > 0 else None


def _visible_image(payload):
    """Do not retain RGB values concealed by a transparent pixel."""
    image = _normalized(payload)
    data = png_bytes(image)
    if data[25] != 6:  # IHDR truecolour with alpha
        return image
    from PyQt6.QtCore import QBuffer, QIODevice
    from PyQt6.QtGui import QImage, QPainter
    raw = QImage.fromData(data, "PNG")
    if raw.isNull():
        raise ImageError("图片无法读取。")
    canvas = QImage(raw.size(), QImage.Format.Format_RGB32)
    canvas.fill(0xFFFFFFFF)
    painter = QPainter(canvas)
    painter.drawImage(0, 0, raw)
    painter.end()
    output = QBuffer()
    output.open(QIODevice.OpenModeFlag.WriteOnly)
    if not canvas.save(output, "PNG"):
        raise ImageError("图片无法保存。")
    return _normalized(bytes(output.data()))


def _prepare_slide(root, size, gaps):
    """Drop non-public slide elements before paragraph and table extraction.

    A slide is a stack of shapes. An embedded bitmap is unsafe to export if
    it has a mask, falls off the slide, or can be covered by another object.
    """
    if root.get("show", "1").lower() in ("false", "0", "off"):
        gaps.add("隐藏幻灯片")
        root.clear()
        return False
    if any(n.get("hidden", "").lower() in ("1", "true", "on") for n in root.iter()):
        gaps.add("隐藏对象")
        root.clear()
        return False
    if not any(local_name(n.tag) == "blip" for n in root.iter()):
        return False
    kinds = {local_name(n.tag) for n in root.iter()}
    if kinds & {"grpSp", "custGeom", "tile", "AlternateContent", "timing", "bg",
                "audioFile", "videoFile", "media", "oleObj", "object"}:
        gaps.add("组合、动画或背景图片")
        return False
    tree = next((n for n in root.iter() if local_name(n.tag) == "spTree"), ())
    shapes = [n for n in tree if local_name(n.tag) not in ("nvGrpSpPr", "grpSpPr", "extLst")]
    if len(shapes) > 256:
        gaps.add("复杂图层")
        return False
    pictures = [s for s in shapes if local_name(s.tag) == "pic"]
    if sum(local_name(n.tag) == "blip" for n in root.iter()) != len(pictures):
        gaps.add("非独立图层中的图片")
        return False
    bounds = {shape: _box(shape) for shape in shapes}
    for picture in pictures:
        for node in picture.iter():
            tag = local_name(node.tag)
            if ((tag == "prstGeom" and node.get("prst") != "rect") or
                    (tag == "blip" and any(local_name(child.tag) != "extLst" for child in node)) or
                    (tag == "fillRect" and any(v != "0" for v in node.attrib.values()))):
                gaps.add("蒙版或图片效果")
                return False
        box = bounds[picture]
        if not size and not box:
            # Positionless OOXML exports have no layering information. Retain
            # only a standalone foreground picture with no effects or transforms.
            if (len(pictures) > 1 or picture is not shapes[-1] or "xfrm" in kinds
                    or "ph" in kinds or "prstGeom" in kinds):
                gaps.add("无法核对的图片位置")
                return False
            continue
        if not box or not size or min(box[:2]) < 0 or box[2] > size[0] or box[3] > size[1]:
            gaps.add("超出页面或位置不明的图片")
            return False
        for other in shapes[shapes.index(picture) + 1:]:
            above = bounds[other]
            if not above or (box[0] < above[2] and box[2] > above[0]
                             and box[1] < above[3] and box[3] > above[1]):
                gaps.add("叠加标注或遮挡的图片")
                return False
    return True


class _Visuals:
    def __init__(self):
        self.pictures = defaultdict(list)
        self.gaps = defaultdict(set)
        self._targets = {}
        self._cache = {}
        self._bytes = self._count = 0
        self.size = None

    def slide_size(self, size):
        if size:
            self.size = int(size.get("cx", 0)), int(size.get("cy", 0))

    def __call__(self, archive, member, root, number):
        if member == "word/document.xml" and number > MAX_SECTIONS:
            raise SourceError("材料超过 300 节，请分开导入。")
        # The original embedded raster can reveal pixels outside the visible crop.
        cropped = any(local_name(n.tag) == "srcRect" and any(v != "0" for v in n.attrib.values())
                      for n in root.iter())
        allow = True
        if member.startswith("ppt/"):
            allow = _prepare_slide(root, self.size, self.gaps[number])
        elif any(local_name(n.tag) in ("vanish", "webHidden", "del") or
                 n.get("hidden", "").lower() in ("1", "true", "on") for n in root.iter()):
            self.gaps[number].add("隐藏对象")
            allow = False
        for node in root.iter():
            kind = local_name(node.tag)
            if kind in ("chart", "relIds", "oMath", "oMathPara", "oleObj", "object"):
                self.gaps[number].add("公式" if kind.startswith("oMath") else "图表或对象")
            if kind in ("audioFile", "videoFile", "media", "audio", "video", "wavAudioFile"):
                self.gaps[number].add("音视频")
            if kind != "blip":
                continue
            if cropped:
                self.gaps[number].add("含裁剪的图片组")
                continue
            if not allow:
                continue
            if member not in self._targets:
                self._targets[member] = _targets(archive, member)
            key = self._targets[member].get(node.get(f"{{{REL}}}embed"))
            if not key:
                self.gaps[number].add("外链或不支持的图片")
                continue
            if key not in self._cache:
                try:
                    self._cache[key] = _visible_image(archive.read(key))
                except (SourceError, ImageError):
                    self._cache[key] = None
            image = self._cache[key]
            if not image:
                self.gaps[number].add("无法解码或过大的图片")
                continue
            self._count += 1
            self._bytes += _png_size(image)
            if self._bytes > MAX_IMAGES_BYTES or self._count > MAX_SECTIONS:
                raise SourceError("图片过多或合计超过 12 MiB，请分开导入。")
            self.pictures[number].append(image)


def read_office(name, data, source, *, pages=None):
    visuals = _Visuals()
    slides = source.format == "pptx"
    importer = PptxImporter() if slides else DocxImporter()
    options = {}
    if slides:
        count = importer.slide_count(name, snapshot=data)
        chosen = range(1, count + 1) if pages is None else parse_pages(pages, count)
        if len(chosen) > MAX_SECTIONS:
            raise SourceError("每次最多处理 300 张幻灯片，请选择较小的页码范围。")
        source.pages = list(chosen)
        options["pages"] = set(chosen)
    doc = importer.import_document(name, snapshot=data, visuals=visuals, **options)
    source.warnings.append("已提取正文和表格文字。公式、图表、裁剪、批注和版式可能缺失，请对照原件或导入 PDF。")
    if visuals.pictures:
        source.warnings.append("已保留可读取的嵌入图片，未做 OCR。未叠加课件中的文字与标注。")
    groups = defaultdict(list)
    if slides:
        for section in doc.sections:
            groups[section.location.slide].extend(section.blocks)
    else:
        number = 0
        for block in doc.sections[0].blocks:
            if block.kind == BlockKind.HEADING:
                number += 1
            groups[number].append(block)
    ids = sorted(groups.keys() | visuals.pictures.keys() | visuals.gaps.keys())
    for order, number in enumerate(ids, 1):
        pos = f"幻灯片 {number}" if slides else f"正文第 {order} 节"
        blocks = groups[number]
        heading = blocks[0].text if blocks and blocks[0].kind == BlockKind.HEADING else ""
        text = "\n\n".join(b.text for b in blocks)
        pictures = visuals.pictures[number]
        review = ""
        page = number if slides else None
        if visuals.gaps[number]:
            gaps = "、".join(sorted(visuals.gaps[number]))
            review = f"{gaps}未导入，请核对原件或补充可见页面截图"
            source.warnings.append(f"{pos} · {review}。")
        if re.search(r"[=∑Σ∫√∞±≈≤≥×÷²³]|[A-Za-z]\[[^]\n]{1,16}\]", text):
            review += ("；" if review else "") + "请核对公式上下标和运算符"
        if pictures and slides:
            review += ("；" if review else "") + "仅保留独立图片，请对照课件核对标注"
        if not text.strip() and not pictures:
            gap = review or "没有可读文字或图片，请核对原件"
            source.add(heading, pos, "", gap=gap, page=page, review=gap)
            source.warnings.append(f"{pos} 没有可读文字或图片。")
            continue
        source.add(heading, pos, text, pictures[0] if pictures else None, blocks=blocks,
                   page=page, review=review, gap=review if visuals.gaps[number] else "")
        for n, image in enumerate(pictures[1:], 2):
            source.add(heading, f"{pos} · 图 {n}", "", image, page=page, review=review)
