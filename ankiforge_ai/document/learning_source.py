"""Bounded, local learning material snapshots. File paths never leave the chooser."""
from __future__ import annotations

import base64
import hashlib
import os
import re
from pathlib import Path

from ..agent.images import ImageError, MAX_BYTES, normalize_image
from ..intelligence.chunking import chunk_document
from ..intelligence.chunking.token_budget import iter_text_to_budget
from ..intelligence.planning import build_local_knowledge_plan
from .errors import DocumentImportError
from .importers.markdown import MarkdownImporter
from .importers.text import decode_text, make_document
from .limits import MAX_SOURCE_FILE_BYTES
from .models import BlockKind, DocumentBlock, DocumentSection
from .source_labels import get_safe_source_label

MAX_CHARS = 300_000
MAX_SECTIONS = 300
MAX_IMAGE_BYTES = 2 * 1024 * 1024
MAX_IMAGES_BYTES = 12 * 1024 * 1024
EXTENSIONS = (".txt", ".md", ".markdown", ".docx", ".pptx", ".pdf", ".png", ".jpg", ".jpeg")
_CHAPTER = re.compile(
    r"^(?:第[一二三四五六七八九十百零〇两\d]+[章节篇部讲]|chapter\s+\d+\b|"
    r"目录$|参考文献$|references$|table of contents$)", re.I
)
_SUGGESTIONS = {"目录": "目录", "table of contents": "目录", "contents": "目录",
                "参考文献": "参考文献", "references": "参考文献", "bibliography": "参考文献"}


class SourceError(ValueError):
    """A learner-facing message, without local paths or parser input."""


def parse_pages(value, count):
    """One-based page selection. Return document order and never expand invalid ranges."""
    message = f"请在 1 到 {count} 页内选择，例如 1、3-5。"
    if type(count) is not int or count < 1:
        raise SourceError("没有可选择的页面。")
    if isinstance(value, (tuple, list)):
        if not value or len(value) > MAX_SECTIONS or any(
                type(n) is not int or not 1 <= n <= count for n in value):
            raise SourceError(message)
        return sorted(set(value))
    if not isinstance(value, str) or len(value) > 2048:
        raise SourceError(message)
    chosen = set()
    for part in re.split("[,，、]", value):
        match = re.fullmatch(r"\s*(\d{1,7})(?:\s*[-–—]\s*(\d{1,7}))?\s*", part)
        if not match:
            raise SourceError(message)
        first = int(match[1])
        last = int(match[2] or first)
        if not 1 <= first <= last <= count:
            raise SourceError(message)
        if last - first >= MAX_SECTIONS:
            raise SourceError("请按章节分开选择，每次最多 300 页。")
        chosen.update(range(first, last + 1))
        if len(chosen) > MAX_SECTIONS:
            raise SourceError("请按章节分开选择，每次最多 300 页。")
    return sorted(chosen)


def _label(value):
    return " ".join(value.split())[:120]


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _png_size(image):
    return len(image) // 4 * 3 - (len(image) - len(image.rstrip("=")))


def _outline(item, heading, blocks):
    """Plan within each bounded excerpt. Never borrow a point from a nearby page."""
    text = item["text"]
    content = tuple(b for b in blocks if b.kind != BlockKind.HEADING)
    if not content or len(content) > 32:
        content = (DocumentBlock("excerpt", BlockKind.PARAGRAPH, text),)
    section = DocumentSection(section_id=item["id"], heading=heading, blocks=content)
    doc = make_document("section.txt", "text", text, [section])
    limit = 5500 if any(b.kind == BlockKind.TABLE for b in content) else 2000
    chunks = chunk_document(doc, target_chars=1400, max_chars=limit)
    plan = build_local_knowledge_plan(doc, chunks, max_points=3)
    return [dict(title=point.title[:80], type=point.point_type, priority=point.priority.value)
            for point in plan.points if point.title[:80] in text]


class _Source:
    def __init__(self, title, version, fmt):
        self.title = _label(title)
        self.version = version
        self.format = fmt
        self.sections = []
        self.warnings = []
        self.pages = None
        self._seen = {}
        self._chars = self._bytes = 0

    def add(self, heading, locator, text, image=None, *, gap="", line=None, blocks=(),
            page=None, review=""):
        """Split within a chapter/page only. Its image belongs to the first part."""
        self._chars += len(text)
        if self._chars > MAX_CHARS:
            raise SourceError("材料超过 30 万字，请按章节分开导入。")
        if image:
            self._bytes += _png_size(image)
            if self._bytes > MAX_IMAGES_BYTES:
                raise SourceError("材料中的图片合计超过 12 MiB，请按页或章节分开导入。")
        parts = list(iter_text_to_budget(text, target_chars=4200, max_chars=5000))
        for index, piece in enumerate(parts, 1):
            if len(self.sections) >= MAX_SECTIONS:
                raise SourceError("材料超过 300 节，请分开导入。")
            title = _label(heading)
            pos = locator
            if line is not None:
                end = line + piece.rstrip("\n").count("\n")
                pos = f"第 {line} 行" if line == end else f"第 {line}–{end} 行"
                line += piece.count("\n")
            if len(parts) > 1:
                pos += f" · {index}/{len(parts)}"
            identity = _digest("\x00".join((title, piece, image or "")).encode())[:16]
            count = self._seen.get(identity, 0) + 1
            self._seen[identity] = count
            reason = _SUGGESTIONS.get(title.casefold().strip(" ：:"), "")
            if count > 1:
                reason = "与前文重复"
            if gap:
                reason = gap
            item = dict(id=f"s{identity}" + (f"-{count}" if count > 1 else ""),
                        title=title or pos, locator=pos, text=piece,
                        selected=not reason, reason=reason)
            if page is not None:
                item.update(page=page, review=review)
            elif review:
                item["review"] = review
            if index == 1 and image:
                item["image"] = image
            if piece.strip() and not reason:
                points = _outline(item, title, blocks if len(parts) == 1 else ())
                if points:
                    item["outline"] = points
            self.sections.append(item)

    def finish(self):
        if not any(p["text"].strip() or p.get("image") for p in self.sections):
            if self.sections and self.sections[0].get("review"):
                first = self.sections[0]
                raise SourceError(f"{first['locator']} · {first['review']}。请改选有内容的页面。")
            raise SourceError("未能提取可用内容。请粘贴正文，或将相关页面导出成图片。")
        result = dict(title=self.title, format=self.format, version=self.version,
                      sections=self.sections, warnings=self.warnings)
        if self.pages is not None:
            result["pages"] = self.pages
        return result


def _text_source(text, title, version, *, markdown=False):
    if not text.strip() or "\0" in text:
        raise SourceError("请提供非空的文字材料。")
    lines = text.splitlines()
    has_markup = markdown or any(line.startswith(("#", "```", "~~~")) for line in lines)
    # A line-preserving parse view allows the IR to identify chapters in plain notes.
    view = text if has_markup else "\n".join(
        "# " + line if len(line) <= 120 and _CHAPTER.match(line.strip()) else line
        for line in lines
    )
    ir = MarkdownImporter().parse_text(view)
    sections = [s for s in ir.sections if s.blocks]
    first = next((s.heading for s in sections if s.heading), "")
    frontmatter = ir.title if ir.title != "notes" else ""
    result = _Source(title or frontmatter or first or "学习材料", version,
                     "markdown" if has_markup else "text")
    if re.search(r"!\[|<img\b", text, re.I):
        result.warnings.append("只保存图片引用文字，未打开链接或附件。请单独导入需要核对的图片。")
    for idx, section in enumerate(sections):
        if (len(section.blocks) == 1 and section.blocks[0].kind == BlockKind.HEADING
                and idx + 1 < len(sections) and section.heading in sections[idx + 1].heading_path[:-1]):
            continue
        start = section.location.line_start
        end = section.blocks[-1].location.line_end
        raw = "\n".join(lines[start - 1:end])
        result.add(section.heading or "", "", raw, line=start, blocks=section.blocks)
    snapshot = result.finish()
    if title:
        snapshot["_explicit_title"] = True
    return snapshot


def from_text(text: str, title: str = "") -> dict:
    """Snapshot pasted Unicode text. No filesystem or Qt dependency."""
    if not isinstance(text, str) or not isinstance(title, str):
        raise SourceError("请提供文字材料和标题。")
    if len(text) > MAX_CHARS:
        raise SourceError("材料超过 30 万字，请按章节分开导入。")
    try:
        title.encode()
        return _text_source(text, title, _digest(text.encode()))
    except SourceError:
        raise
    except (DocumentImportError, ValueError, TypeError):
        raise SourceError("文字编码异常或结构过于复杂，请分段粘贴。") from None


def _normalized(payload):
    if len(payload) > MAX_BYTES:
        raise SourceError("单张原图超过 4 MiB，请先裁出重点区域。")
    png = normalize_image(base64.b64encode(payload).decode("ascii"))
    if _png_size(png) > MAX_IMAGE_BYTES:
        raise SourceError("转为 PNG 后超过 2 MiB，请先裁出重点区域。")
    return png


def _load(path, *, inspect_only=False, pages=None, expected_version=None):
    raw = os.fspath(path)
    if not isinstance(raw, str) or raw.replace("\\", "/").startswith("//") or "://" in raw:
        raise SourceError("请先将文件保存到本机，再选择导入。")
    file = Path(raw)
    ext = file.suffix.casefold()
    if ext not in EXTENSIONS or ":" in raw[len(file.drive):] or (
            hasattr(os.path, "isreserved") and os.path.isreserved(raw)):
        raise SourceError("请选择本机的 TXT、Markdown、DOCX、PPTX、PDF、PNG 或 JPEG 文件。")
    if not file.is_file() or file.is_symlink():
        raise SourceError("文件不可用，请重新选择本机原文件。")
    if file.stat().st_size > MAX_SOURCE_FILE_BYTES:
        raise SourceError("单个文件不能超过 10 MiB，请分开导入。")
    with file.open("rb") as stream:
        data = stream.read(MAX_SOURCE_FILE_BYTES + 1)
    if not data or len(data) > MAX_SOURCE_FILE_BYTES:
        raise SourceError("请选择非空且不超过 10 MiB 的文件。")
    title = get_safe_source_label(file.stem)
    version = _digest(data)
    if expected_version is not None and version != expected_version:
        raise SourceError("原文件版本已变化，请重新选择文件并核对页码。")
    if inspect_only:
        count = 0
        if ext == ".pdf":
            from .learning_pdf import page_count
            count = page_count(data)
        elif ext == ".pptx":
            from .importers.office_open_xml import PptxImporter
            count = PptxImporter().slide_count(file.name, snapshot=data)
        return dict(title=title, version=version, format=ext[1:], count=count)
    if pages is not None and ext not in (".pptx", ".pdf"):
        raise SourceError("只有 PDF 和 PPTX 支持按页导入。")
    if ext in {".txt", ".md", ".markdown"}:
        text, _ = decode_text(data)
        if len(text) > MAX_CHARS:
            raise SourceError("材料超过 30 万字，请按章节分开导入。")
        result = _text_source(text, "", version, markdown=ext != ".txt")
        if result["title"] == "学习材料":
            result["title"] = title
        return result
    if ext in {".png", ".jpg", ".jpeg"}:
        result = _Source(title, version, "image")
        result.add("", "图片 1", "", _normalized(data))
        result.warnings.append("已保留图片，未做 OCR。请让支持看图的 Agent 核对图中内容。")
    elif ext == ".pdf":
        from .learning_pdf import read_pages
        result = _Source(title, version, "pdf")
        read_pages(data, result, pages=pages)
    else:
        from .learning_office import read_office
        result = _Source(title, version, ext[1:])
        read_office(file.name, data, result, pages=pages)
    return result.finish()


def inspect_pages(path: str | Path) -> dict:
    """Read a local fingerprint and page directory, without extracting content."""
    return _checked_load(path, inspect_only=True)


def from_file(path: str | Path, *, pages=None, expected_version=None) -> dict:
    """Only for a file explicitly selected by the learner in the local UI."""
    return _checked_load(path, pages=pages, expected_version=expected_version)


def _checked_load(path, **options):
    try:
        return _load(path, **options)
    except (SourceError, ImageError):
        raise
    except DocumentImportError as exc:
        if exc.code == "office_macros_not_allowed":
            raise SourceError("不接受含宏文件，请另存为无宏文件。") from None
        if exc.code == "binary_file":
            raise SourceError("无法读取文字，请另存为 UTF-8 编码。") from None
        raise SourceError("文件结构异常、过大或不安全。请另存为新文件后重试。") from None
    except OSError:
        raise SourceError("无法读取文件，请检查权限并重新选择本机文件。") from None
    except (ValueError, TypeError, RuntimeError, OverflowError):
        raise SourceError("无法解析文件，请检查格式或改用文字和图片。") from None
