"""Constrained Image Occlusion notes for the tested Anki stock renderer."""
from __future__ import annotations

import hashlib
import json
import re

from ..anki_writer.field_content import render_plain_text_anki_html
from .images import ImageError, png_bytes

MARKER = "<!--ankiforge-occlusion-->"
CSS_SHA = "18637cbc7996bb06e803239f99cd56befa7707035fa05f63ca44f62aba83e9ad"
_STOCK_VERSIONS = ("26.09.3", "26.9.3", "26.11")
_STOCK_HASHES = {
    ("72d6ff8d903534869eb0865ebe496dcf6da16701e81317580682aa6eb9538e1b",
     "0291a87c1c9f59c926fc691897c640c7d5cc7e1cf8857ee3f1bd31f4c85eb1ea"),
    ("138cd275b0ca317524dbcca281d7ea1c506be1c59e04abfb87387ed665947463",
     "0821d557a8154cf4c5f30f4e030682b638dd5d38df2d8516eaf3d3aaa6d6cc65"),
}


class OcclusionError(ValueError):
    """A safe user-facing error that does not include source data."""


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _stock(col, model):
    from anki import buildinfo
    from anki.notetypes_pb2 import StockNotetype
    if (buildinfo.version not in _STOCK_VERSIONS or model.get("type") != 1
            or model.get("originalStockKind") != 6 or len(model["tmpls"]) != 1):
        return None
    stock = json.loads(col._backend.get_stock_notetype_legacy(StockNotetype.KIND_IMAGE_OCCLUSION))
    template = model["tmpls"][0]
    if (template.get("did") or template.get("ord") != 0
            or model["css"] != stock["css"] or _sha(model["css"]) != CSS_SHA
            or tuple(_sha(template[k]) for k in ("qfmt", "afmt")) not in _STOCK_HASHES
            or any(template.get(k) != stock["tmpls"][0].get(k)
                   for k in ("qfmt", "afmt", "bqfmt", "bafmt"))
            or [f["name"] for f in model["flds"]] != [f["name"] for f in stock["flds"]]
            or [f["ord"] for f in model["flds"]] != list(range(5))):
        return None
    return stock


def is_stock(col, model):
    if not model or model.get("originalStockKind") != 6:
        return False
    try:
        return _stock(col, model) is not None
    except (ImportError, AttributeError, KeyError, IndexError, TypeError, ValueError):
        return False


def validate(rects):
    """Coordinates are integer thousandths of the oriented image, top-left origin."""
    if not isinstance(rects, list) or not 1 <= len(rects) <= 6:
        raise OcclusionError("请在图片上指定 1 至 6 个矩形，每个矩形生成一张卡。")
    result = []
    for raw in rects:
        if (not isinstance(raw, dict) or set(raw) != {"x", "y", "w", "h"}
                or not all(type(n) is int and 0 <= n <= 1000 for n in raw.values())):
            raise OcclusionError("矩形须含 x、y、w、h 四个整数，单位为图片宽高的千分之一。")
        x, y, w, h = (raw[k] for k in "xywh")
        if not w or not h or x + w > 1000 or y + h > 1000:
            raise OcclusionError("遮挡框尺寸须大于零，且不能超出图片。")
        for r in result:
            if (x < r["x"] + r["w"] and r["x"] < x + w
                    and y < r["y"] + r["h"] and r["y"] < y + h):
                raise OcclusionError("遮挡框不能相互重叠，请重新框选。")
        result.append(dict(x=x, y=y, w=w, h=h))
    return result


def _coordinates(rect):
    return [f"{rect[key]/1000:.3f}".rstrip("0").rstrip(".") for key in "xywh"]


def _masks(rects):
    parts = []
    for i, rect in enumerate(rects, 1):
        x, y, w, h = _coordinates(rect)
        parts.append("{{c%d::image-occlusion:rect:left=%s:top=%s:width=%s:height=%s}}" % (i, x, y, w, h))
    return "<br>".join(parts)


def shapes(rects, ordinal, answer):
    """Only numeric coordinates and fixed names may enter the native WebView."""
    result = []
    for i, rect in enumerate(validate(rects)):
        cls = "cloze-inactive" if i != ordinal else ("cloze-highlight" if answer else "cloze")
        x, y, w, h = _coordinates(rect)
        result.append(f'<div class="{cls}" data-ordinal="{i + 1}" data-shape="rect" '
                      f'data-left="{x}" data-top="{y}" data-width="{w}" data-height="{h}" ></div>')
    return "<br>".join(result)


def passive(text):
    """Allow only the writer's escaped text, line breaks and passive text wrappers."""
    if not isinstance(text, str) or len(text) > 65536 or MARKER in text or re.search(
            r"\{\{[cC]\d|\[(?:sound:|latex\]|\$)", text, re.I):
        raise OcclusionError("遮挡标题、说明或来源含挖空、媒体指令或不支持的标记，请使用普通文字。")
    stack = []
    for match in re.finditer(r"<[^<>]*>|[<>]", text):
        tag = match[0]
        if tag == "<br>":
            continue
        # Schema 3 folds the precise citation inside the source disclosure.
        # Admit only the writer's literal tag, without new attributes/classes
        # on any other element. The normal matching end tag is still required.
        if tag == '<details class="af-location">' and "details" in stack:
            stack.append("details")
            continue
        start = re.fullmatch(
            r'<(div|small|span|b|strong|details|summary)(?: class="af-(?:back|caption|extra|source)")?'
            r'(?: style="([a-zA-Z0-9.:; %\-]+)")?>', tag)
        if start:
            for prop in (start[2] or "").split(";"):
                if prop and prop.partition(":")[0] not in {
                    "max-width", "margin", "line-height", "overflow-wrap", "overflow-x",
                    "text-align", "margin-top", "font-size", "opacity",
                }:
                    raise OcclusionError("遮挡说明含未支持的样式。")
            stack.append(start[1])
        elif not stack or tag != f"</{stack.pop()}>":
            raise OcclusionError("遮挡说明含未支持的 HTML，请改用普通文字。")
    if stack:
        raise OcclusionError("遮挡说明标记不完整。")
    return text


def fields(model, card, image_html, back_html):
    rects = validate(card.get("occlusions"))
    png = card.get("png")
    try:
        digest = hashlib.sha256(png_bytes(png)).hexdigest()
    except ImageError as exc:
        raise OcclusionError(str(exc)) from None
    url = f"data:image/png;base64,{png}"
    name = f"ankiforge-{digest}.png"
    if not isinstance(image_html, str):
        raise OcclusionError("遮挡任务需要一张经过核验的图片。")
    image = image_html.removeprefix("<br>").replace(' style="max-width:100%;height:auto"', "")
    if image not in (f'<img src="{url}">', f'<img src="{name}">'):
        raise OcclusionError("遮挡图片与已核验的图片数据不一致，请重新选图。")
    header = card.get("front")
    if not isinstance(header, str) or not header.strip():
        raise OcclusionError("请提供遮挡题目的文字提示。")
    data = (_masks(rects), image, passive(render_plain_text_anki_html(header)), passive(back_html), "")
    return {field["name"]: value for field, value in zip(model["flds"], data)}


def _expected(stock, note, rects, index, answer):
    """Rebuild the exact native HTML, including all scripts, for comparison only."""
    occlusion, image, header, extra, _ = [f["name"] for f in stock["flds"]]
    template = stock["tmpls"][0]["afmt" if answer else "qfmt"]
    for name, text in ((header, note.fields[2]), (extra, note.fields[3])):
        section = "{{#%s}}<div>{{%s}}</div>{{/%s}}" % (name, name, name)
        template = template.replace(section, "<div>" + text + "</div>" if text else "")
    body = (template.replace("{{cloze:" + occlusion + "}}", shapes(rects, index, answer))
            .replace("{{" + image + "}}", note.fields[1]))
    return "<style>" + stock["css"] + "</style>" + body


def render(col, model, note, card):
    if not is_stock(col, model) or note.mid != model["id"]:
        raise OcclusionError("图片遮挡仅支持 Anki 26.9.3、26.11 未修改的中英文原生模板。")
    stock = _stock(col, model)
    rects = validate(card.get("occlusions"))
    expected = fields(model, card, note.fields[1], note.fields[3])
    if (list(expected.values()) != list(note.fields)
            or sorted(note.cloze_numbers_in_fields()) != list(range(1, len(rects) + 1))):
        raise OcclusionError("遮挡字段或实际生成的编号已变化，请重新预览。")
    result = []
    for index in range(len(rects)):
        native = note.ephemeral_card(index)
        if (native.question() != _expected(stock, note, rects, index, False)
                or native.answer() != _expected(stock, note, rects, index, True)):
            raise OcclusionError("遮挡渲染与原生模板不符，已停止预览。")
        # Never forward native scripts. The UI paints only the typed rectangle data.
        question = "<div>" + note.fields[2] + "</div>" + MARKER
        answer = question + ("<div>" + note.fields[3] + "</div>" if note.fields[3] else "")
        result.append(dict(ord=index, direction="occlusion", question=question, answer=answer,
                           png=card["png"], occlusions=rects, occlusion_css=stock["css"]))
    return result
